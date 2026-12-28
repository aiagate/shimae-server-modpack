import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from struct import pack
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import dependency_lint as lint
import network_lint as net


def jar(**entries):
    result = io.BytesIO()
    with ZipFile(result, 'w') as z:
        for name, content in entries.items():
            z.writestr(name, content)
    return result.getvalue()


def mod(mod_id, version, extra='', /, **entries: str | bytes):
    return jar(**{'META-INF/neoforge.mods.toml': f'[[mods]]\nmodId="{mod_id}"\nversion="{version}"\n{extra}', **entries})


def java_class(body, *, owner=b'Example', descriptor=b'()V'):
    """Build a Java 6 class with one static method and implicit stack maps."""
    entries = []

    def constant(tag, payload):
        entries.append(bytes([tag]) + payload)
        return pack('>H', len(entries))

    def utf8(value):
        return constant(1, pack('>H', len(value)) + value)

    def class_ref(name):
        return constant(7, utf8(name))

    def invoke(owner, name, descriptor, *, opcode=b'\xb6'):
        owner_index = class_ref(owner)
        name_type = constant(12, utf8(name) + utf8(descriptor))
        return opcode + constant(10, owner_index + name_type)

    this, superclass = class_ref(owner), class_ref(b'java/lang/Object')
    method, desc, code_name = utf8(b'handler'), utf8(descriptor), utf8(b'Code')
    instructions = body(invoke)
    code = pack('>HHI', 8, 4, len(instructions)) + instructions + pack('>HH', 0, 0)
    return (pack('>IHHH', 0xCAFEBABE, 0, 50, len(entries) + 1) + b''.join(entries)
            + pack('>H', 0x21) + this + superclass + pack('>HHH', 0, 0, 1)
            + pack('>H', 9) + method + desc + pack('>H', 1) + code_name
            + pack('>I', len(code)) + code + pack('>H', 0))


EVENT_HANDLER = b'(L' + net.EVENT + b';)V'
REGISTRATION_DESCRIPTOR = (
    b'(Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload$Type;'
    b'Lnet/minecraft/network/codec/StreamCodec;'
    b'Lnet/neoforged/neoforge/network/handling/IPayloadHandler;)' + net.REGISTRAR_TYPE
)


def registration_class(style, *, registration=b'playToClient'):
    def body(invoke):
        # A null value suffices to supply test operands. Nothing executes the method.
        factory = b'\x2a\x01' + invoke(net.EVENT, b'registrar', b'(Ljava/lang/String;)' + net.REGISTRAR_TYPE)
        optional = invoke(net.REGISTRAR, b'optional', b'()' + net.REGISTRAR_TYPE) if style != 'required' else b''
        versioned = (b'\x01' + invoke(net.REGISTRAR, b'versioned', b'(Ljava/lang/String;)' + net.REGISTRAR_TYPE)
                     if style == 'fluent' else b'')
        register = b'\x01\x01\x01' + invoke(net.REGISTRAR, registration, REGISTRATION_DESCRIPTOR) + b'\x57'
        receiver = {
            'fluent': factory + versioned + optional,
            'local': factory + optional + b'\x4c\x2b',
            'required': factory + b'\x4c\x2b',
            'discarded': factory + b'\x59' + optional + b'\x57',
            'other-receiver': factory + optional + b'\x57' + factory,
            'both-branches': factory + b'\x03\x99\x00\x09' + optional + b'\xa7\x00\x06' + optional,
            'one-branch': factory + b'\x03\x99\x00\x06' + optional,
            'mixed': factory + b'\x59' + optional + register,
        }[style]
        return receiver + register + b'\xb1'

    return java_class(body, descriptor=EVENT_HANDLER)


class NetworkLintTest(unittest.TestCase):
    def test_classifies_registration_receiver(self):
        for style, expected in (
            ('fluent', net.Network.OPTIONAL), ('local', net.Network.OPTIONAL),
            ('both-branches', net.Network.OPTIONAL), ('one-branch', net.Network.REQUIRED),
            ('required', net.Network.REQUIRED), ('discarded', net.Network.REQUIRED),
            ('other-receiver', net.Network.REQUIRED), ('mixed', net.Network.REQUIRED),
        ):
            with self.subTest(style=style):
                self.assertEqual(net.class_network(registration_class(style)).status, expected)

    def test_all_neoforge_registration_methods(self):
        for registration in sorted(net.REGISTRATIONS):
            with self.subTest(registration=registration):
                self.assertEqual(net.class_network(registration_class('fluent', registration=registration)).status,
                                 net.Network.OPTIONAL)

    def test_no_network_and_unproven_usage(self):
        no_calls = java_class(lambda _: b'\xb1')
        self.assertEqual(net.class_network(no_calls).status, net.Network.NONE)
        event_only = java_class(lambda _: b'\xb1', descriptor=EVENT_HANDLER)
        self.assertEqual(net.class_network(event_only).status, net.Network.AMBIGUOUS)
        unknown_registrar = java_class(
            lambda invoke: b'\x2a\x01\x01\x01'
            + invoke(net.REGISTRAR, b'playToClient', REGISTRATION_DESCRIPTOR) + b'\x57\xb1',
            descriptor=b'(' + net.REGISTRAR_TYPE + b')V',
        )
        self.assertEqual(net.class_network(unknown_registrar).status, net.Network.AMBIGUOUS)
        for wrapper in net.WRAPPERS:
            with self.subTest(wrapper=wrapper):
                wrapped = java_class(
                    lambda invoke: invoke(wrapper, b'register', b'()V', opcode=b'\xb8') + b'\xb1',
                )
                self.assertEqual(net.class_network(wrapped).status, net.Network.AMBIGUOUS)

    def test_typed_forwarding_resolves_only_to_analyzed_handler(self):
        caller = java_class(
            lambda invoke: b'\x2a' + invoke(b'Example', b'handler', EVENT_HANDLER, opcode=b'\xb8') + b'\xb1',
            owner=b'Caller', descriptor=EVENT_HANDLER,
        )
        self.assertEqual(net.inspect_network(io.BytesIO(jar(**{'Caller.class': caller}))), net.Network.AMBIGUOUS)
        archive = jar(**{'Caller.class': caller, 'Example.class': registration_class('fluent')})
        self.assertEqual(net.inspect_network(io.BytesIO(archive)), net.Network.OPTIONAL)

    def test_network_priority_across_nested_jars(self):
        optional = jar(**{'Example.class': registration_class('fluent')})
        ambiguous = jar(**{'Example.class': java_class(lambda _: b'\xb1', descriptor=EVENT_HANDLER)})
        required = jar(**{'Example.class': registration_class('required')})
        entries = {'META-INF/jarjar/optional.jar': optional}
        for extra, expected in (({}, net.Network.OPTIONAL),
                                ({'ambiguous.jar': ambiguous}, net.Network.AMBIGUOUS),
                                ({'ambiguous.jar': ambiguous, 'required.jar': required}, net.Network.REQUIRED)):
            with self.subTest(expected=expected):
                archive = jar(**entries, **extra)
                self.assertEqual(net.inspect_network(io.BytesIO(archive)), expected)

    def test_nested_depth_and_class_entry_size_are_bounded(self):
        archive = jar()
        for _ in range(8):
            archive = jar(**{'nested.jar': archive})
        self.assertEqual(net.inspect_network(io.BytesIO(archive)), net.Network.NONE)
        with self.assertRaisesRegex(ValueError, 'Nested JAR depth'):
            net.inspect_network(io.BytesIO(jar(**{'nested.jar': archive})))
        with self.assertRaisesRegex(ValueError, 'Oversized archive entry'):
            net.inspect_network(io.BytesIO(jar(**{'Example.class': b' ' * (2 * 1024**2 + 1)})))

    def test_refresh_adds_network_to_supplied_jar_and_preserves_existing_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '1-2.jar').write_bytes(mod('example', '1', **{'Example.class': registration_class('fluent')}))
            (root / '3-4.zip').write_bytes(jar(**{'shaders/test.fsh': ''}))
            existing = {'5-6': {'kind': 'mod', 'mods': [{'id': 'existing'}]}}
            records = lint.refresh_lock(['1-2', '3-4', '5-6'], existing, root)
        self.assertEqual(records['1-2']['network'], 'optional')
        self.assertNotIn('network', records['3-4'])
        self.assertEqual(records['5-6'], existing['5-6'])

    def run_network_lint(self, fields, *, both=False, reviewed=None):
        pin = '1-2'
        refs = {'client': [pin, '3-4'], 'server': [pin] if both else []}
        records = {pin: {'sha256': 'a' * 64, 'kind': 'mod', 'mods': lint.inspect_jar(io.BytesIO(mod('example', '1'))),
                         **fields},
                   '3-4': {'sha256': 'b' * 64, 'kind': 'shader', 'mods': []}}
        meta = {'minecraft_version': '1.21.1', 'loader_id': 'neoforge-21.1.266'}
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(lint, 'compare', return_value=[]), redirect_stdout(stdout), redirect_stderr(stderr):
            result = lint.run_lint(meta, refs, records, 'unused', Path('.'), reviewed)
        return result, stdout.getvalue(), stderr.getvalue()

    def test_missing_client_metadata_fails_with_refresh_instruction(self):
        result, _, error = self.run_network_lint({})
        self.assertEqual(result, 1)
        self.assertIn('1-2: missing network metadata. Run --refresh', error)
        self.assertEqual(self.run_network_lint({}, both=True)[0], 0)

    def test_required_channel_fails_only_if_client_only(self):
        fields = {'network': 'required'}
        result, _, error = self.run_network_lint(fields, reviewed={'1-2': {'sha256': 'a' * 64, 'reason': 'Reviewed'}})
        self.assertEqual(result, 1)
        self.assertIn('Include this pin in pack/server.refs.json', error)
        self.assertEqual(self.run_network_lint(fields, both=True)[0], 0)

    def test_none_and_optional_client_only_pass(self):
        for network in ('none', 'optional'):
            with self.subTest(network=network):
                result, output, error = self.run_network_lint({'network': network})
                self.assertEqual((result, error), (0, ''))
                self.assertIn(f'1 {network}', output)

    def test_ambiguous_review_must_match_pin_hash_and_have_reason(self):
        fields = {'network': 'ambiguous'}
        review = {'sha256': 'a' * 64, 'reason': 'Login verified'}
        result, output, error = self.run_network_lint(fields, reviewed={'1-2': review})
        self.assertEqual((result, error), (0, ''))
        self.assertIn('[client-only] 0 none, 0 optional, 1 reviewed-ambiguous', output)
        for reviewed in ({}, {'1-3': review}, {'1-2': {**review, 'sha256': 'b' * 64}},
                         {'1-2': {**review, 'reason': ' '}}, {'1-2': {'sha256': 'a' * 64}}):
            with self.subTest(reviewed=reviewed):
                result, _, error = self.run_network_lint(fields, reviewed=reviewed)
                self.assertEqual(result, 1)
                self.assertIn('ci/reviewed-client-network.json', error)


class DependencyLintTest(unittest.TestCase):
    def test_gamelibrary_wrapper_exposes_bundled_mod(self):
        path = 'META-INF/jarjar/library.jar'
        entries = {lint.JARJAR: json.dumps({'jars': [{'path': path}]}), path: mod('library', '1')}
        with self.assertRaisesRegex(ValueError, 'Missing'):
            lint.inspect_jar(io.BytesIO(jar(**entries)))
        entries[lint.MANIFEST] = 'Manifest-Version: 1.0\r\nFMLModType: GAMELIBRARY\r\n'
        mods = lint.inspect_jar(io.BytesIO(jar(**entries)))
        self.assertEqual([(item['id'], item['nested']) for item in mods], [('library', True)])

    def test_installed_optional_dependency_is_checked_on_both_sides(self):
        clutter = mod('clutternomore', '3.1.3+1.21.1', '''
[[dependencies.clutternomore]]
modId="domum_ornamentum"
type="optional"
versionRange="[1.21.1-1.0.197-BETA,1.21.2)"
side="BOTH"
''')
        domum = mod('domum_ornamentum', '${file.jarVersion}', **{
            'META-INF/MANIFEST.MF': b'Manifest-Version: 1.0\r\nImplementation-Version: 1.0.\r\n 231\r\n\r\n',
        })
        mods = lint.inspect_jar(io.BytesIO(clutter)) + lint.inspect_jar(io.BytesIO(domum))
        for side in ('client', 'server'):
            with self.subTest(side=side):
                checks, errors = lint.dependency_checks(side, mods)
                self.assertEqual(errors, [])
                self.assertEqual(len(checks), 1)
                check = checks[0]
                self.assertEqual((check.owner, check.target, check.version, check.version_range), (
                    'clutternomore', 'domum_ornamentum', '1.0.231', '[1.21.1-1.0.197-BETA,1.21.2)',
                ))

    @unittest.skipUnless(os.environ.get('DEP_LINT_LIBS'), 'set DEP_LINT_LIBS to run Maven integration')
    def test_maven_rejects_old_clutter_and_accepts_compatible_range(self):
        spec = '[1.21.1-1.0.197-BETA,1.21.2)'
        old = lint.Check('clutternomore', '3.1.3+1.21.1', 'domum_ornamentum', '1.0.231', spec, 'optional')
        compatible = lint.Check('test', '1', 'domum_ornamentum', '1.0.231', '[1.0.197,1.1)', 'required')
        union = lint.Check('test', '1', 'library', '3.0', '(,1.0],[3.0,)', 'required')
        boundary = lint.Check('test', '1', 'library', '3.0', '[1.0,3.0)', 'required')
        conflicts = lint.compare([old, compatible, union, boundary], os.environ.get('JAVA', 'java'),
                                 Path(os.environ['DEP_LINT_LIBS']), '1.21.1')
        self.assertEqual(conflicts, [old, boundary])

    @unittest.skipUnless(os.environ.get('DEP_LINT_LIBS'), 'set DEP_LINT_LIBS to run Maven integration')
    def test_jarjar_ranges_exclude_the_incompatible_apollib_candidate(self):
        records = json.loads(lint.LOCK.read_text())
        mods = records['686836-8855043']['mods'] + records['936015-9170709']['mods']
        eligible = lint.exclude_ineligible_bundles(
            mods, os.environ.get('JAVA', 'java'), Path(os.environ['DEP_LINT_LIBS']), '1.21.1',
        )
        self.assertEqual([mod['version'] for mod in eligible if mod['id'] == 'apollib'], ['1.2.0'])

    def test_absent_optional_mod_does_not_fail(self):
        source = mod('example', '1', '''
[[dependencies.example]]
modId="optional_mod"
type="optional"
versionRange="[1,2)"
''')
        mods = lint.inspect_jar(io.BytesIO(source))
        self.assertEqual(lint.dependency_checks('client', mods), ([], []))

    def test_missing_pin_metadata_fails_before_version_comparison(self):
        with self.assertRaisesRegex(ValueError, 'missing=.*123-456'):
            lint.run_lint({}, {'client': ['123-456']}, {}, 'unused', Path('.'))

    @unittest.skipUnless(os.environ.get('DEP_LINT_LIBS'), 'set DEP_LINT_LIBS to run Maven integration')
    def test_all_candidate_versions_outside_range_fail(self):
        owner = mod('example', '1', '''
[[dependencies.example]]
modId="library"
type="optional"
versionRange="[3,4)"
side="CLIENT"
''')
        providers = lint.inspect_jar(io.BytesIO(mod('library', '1')), nested=True)
        providers += lint.inspect_jar(io.BytesIO(mod('library', '2')), nested=True)
        pins = ['123-456', '789-123']
        records = dict(zip(pins, [
            {'sha256': 'a' * 64, 'kind': 'mod', 'mods': lint.inspect_jar(io.BytesIO(owner))},
            {'sha256': 'b' * 64, 'kind': 'mod', 'mods': providers},
        ]))
        stderr = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(stderr):
            result = lint.run_lint({'minecraft_version': '1.21.1', 'loader_id': 'neoforge-21.1.266'},
                                   {'client': pins, 'server': pins}, records, os.environ.get('JAVA', 'java'),
                                   Path(os.environ['DEP_LINT_LIBS']))
        self.assertEqual(result, 1)
        self.assertIn("[client] example 1 requires library '[3,4)' (optional); candidate versions 1, 2", stderr.getvalue())
        self.assertNotIn('[server]', stderr.getvalue())


if __name__ == '__main__':
    unittest.main()
