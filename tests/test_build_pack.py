"""Synthetic source/exports; publication and compiler are mocked here."""
import copy
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import build_pack as n
import pack_validation
import serverpack


class NativePackTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'pack';(self.root/'overrides/config').mkdir(parents=True)
        self.config=b'enabled = true\n';(self.root/'overrides/config/example.toml').write_bytes(self.config)
        self.meta={'schema_version':1,'version':'0.0.2','name':'Synthetic','author':'Tests',
            'minecraft_version':'1.21.1','loader_id':'neoforge-21.1.243','project_id':1,
            'game_version_names':['1.21.1','NeoForge','Client'],'release_type':'alpha'}
        self.refs=[{'projectID':1,'fileID':100,'required':True},{'projectID':2,'fileID':200,'required':True}]
        for kind,rows in [('client',self.refs),('server',self.refs[:1])]:
            (self.root/f'{kind}.refs.json').write_text(json.dumps({'files':rows}))
        self.migration = {'schema_version': 1, 'module_version': n.MODULE, 'go_version': n.GO_VERSION}
        self.save()
    def save(self):
        (self.root/'release.json').write_text(json.dumps(self.meta))
        (self.root/'migration.json').write_text(json.dumps(self.migration))
    def export(self,change=None,extra=None):
        inputs=n.load_inputs(self.root)
        manifest={'name':'Synthetic','author':'Tests','version':'0.0.2','manifestType':'minecraftModpack',
            'manifestVersion':1,'overrides':'overrides','minecraft':{'version':'1.21.1',
            'modLoaders':[{'id':'neoforge-21.1.243','primary':True}]},'files':copy.deepcopy(self.refs)}
        if change: change(manifest)
        raw=self.root.parent/'raw.zip'
        with zipfile.ZipFile(raw,'w') as z:
            z.writestr('manifest.json',json.dumps(manifest));z.writestr('modlist.html','<ul>test</ul>')
            z.writestr('overrides/config/example.toml',self.config)
            for name,blob in (extra or {}).items():z.writestr(name,blob)
        out=self.root.parent/'client.zip';n.canonical_zip(raw,out)
        with zipfile.ZipFile(out) as z:
            receipt=dict(schema_version=1,exporter='packwiz',module_version=n.MODULE,version='0.0.2',
                source_sha256=inputs[3],sha256=n.digest(out.read_bytes()),size_bytes=out.stat().st_size,
                filename=out.name,manifest_sha256=n.digest(z.read('manifest.json')),modlist_sha256=n.digest(z.read('modlist.html')))
        return out,receipt,inputs
    def test_exact_refs_and_settings_roundtrip(self):
        client,receipt,inputs=self.export(); self.assertEqual(n.verify_client(client,receipt,inputs),receipt['sha256'])
    def test_changed_file_id_fails_even_with_fresh_zip_receipt_hash(self):
        client,receipt,inputs=self.export(lambda m:m['files'][0].update(fileID=999))
        with self.assertRaises(pack_validation.Invalid):n.verify_client(client,receipt,inputs)
    def test_secret_or_jar_cannot_enter_generated_client(self):
        client,receipt,inputs=self.export(extra={'overrides/mods/not-a-real.jar':b'test'})
        with self.assertRaises(pack_validation.Invalid):n.verify_client(client,receipt,inputs)
    def test_armorer_is_pinned_and_copied_to_server(self):
        self.refs.insert(0, {'projectID': n.IMMERSIVE_TACZ, 'fileID': 10661356, 'required': True})
        for side in ('client', 'server'):
            (self.root/f'{side}.refs.json').write_text(json.dumps({'files': self.refs}))
        data = b'PK\x00synthetic gunpack'
        with patch.object(pack_validation, 'ARMORER_SHA256', n.digest(data)):
            client, receipt, inputs = self.export(extra={pack_validation.ARMORER_PATH: data})
            n.verify_client(client, receipt, inputs)
            meta, refs, overrides, _ = inputs
            files = serverpack.blobs(client, n.policy(overrides), refs, meta['version'])
            self.assertEqual(files[pack_validation.ARMORER_PATH], data)
            with patch.object(n, 'urlopen', return_value=io.BytesIO(b'changed')), self.assertRaises(pack_validation.Invalid):
                n.stage(self.root.parent/'stage', meta, refs, overrides)
        with self.assertRaises(pack_validation.Invalid):
            n.verify_client(client, receipt, inputs)

    def test_other_nested_archives_remain_forbidden(self):
        client, receipt, inputs = self.export(extra={'overrides/tacz/other.zip': b'PK'})
        with self.assertRaisesRegex(pack_validation.Invalid, 'binary archive'):
            n.verify_client(client, receipt, inputs)

    def test_duplicate_reference_rejected_in_future_source(self):
        self.meta['version']='0.0.3';self.save()
        (self.root/'client.refs.json').write_text(json.dumps({'files':self.refs+[self.refs[0]]}))
        with self.assertRaises(pack_validation.Invalid):n.load_inputs(self.root)
    def test_future_update_uses_repository_source_not_app_gate(self):
        self.meta['version']='0.0.3';self.save()
        (self.root/'overrides/config/example.toml').write_bytes(b'enabled = false\n')
        self.assertEqual(n.load_inputs(self.root)[0]['version'],'0.0.3')
    def test_source_symlink_rejected_before_read(self):
        (self.root/'overrides/config/link.toml').symlink_to(self.root/'release.json')
        with self.assertRaises(pack_validation.Invalid):n.load_inputs(self.root)

    def test_server_overrides_change_source_hash_without_changing_client_inputs(self):
        before = n.load_inputs(self.root)
        self.assertEqual(n.load_server_overrides(self.root), {})
        directory = self.root / 'server-overrides/config'
        directory.mkdir(parents=True)
        (directory / 'z.toml').write_bytes(self.config)
        (directory / 'a.toml').write_bytes(self.config)
        self.assertEqual(list(n.load_server_overrides(self.root)),
                         ['server-overrides/config/a.toml', 'server-overrides/config/z.toml'])
        after = n.load_inputs(self.root)
        self.assertEqual(before[:3], after[:3])
        self.assertNotEqual(before[3], after[3])
        (directory / 'a.toml').write_bytes(b'enabled = false\n')
        self.assertNotEqual(after[3], n.load_inputs(self.root)[3])

    def test_overlapping_server_override_rejected(self):
        directory = self.root / 'server-overrides/config'
        directory.mkdir(parents=True)
        (directory / 'example.toml').write_bytes(self.config)
        with self.assertRaisesRegex(pack_validation.Invalid, 'overlapping'):
            n.load_inputs(self.root)

    def test_invalid_server_override_paths_and_content_rejected(self):
        for name, data in (
            ('README.txt', self.config),
            ('config/.hidden/prefs.toml', self.config),
            ('config/Logs/prefs.toml', self.config),
            ('config/backup.ZIP', self.config),
            ('config/prefs.toml.bak', self.config),
            ('config/prefs.toml', b'# https://private.example\n'),
        ):
            with self.subTest(name=name):
                path = self.root / 'server-overrides' / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                with self.assertRaises(pack_validation.Invalid):
                    n.load_server_overrides(self.root)
                path.unlink()

    def test_server_override_root_must_be_regular_directory(self):
        path = self.root / 'server-overrides'
        path.write_bytes(self.config)
        with self.assertRaises(pack_validation.Invalid):
            n.load_server_overrides(self.root)
        path.unlink()
        path.symlink_to(self.root / 'missing')
        with self.assertRaises(pack_validation.Invalid):
            n.load_server_overrides(self.root)

    def test_server_override_nested_symlink_rejected(self):
        directory = self.root / 'server-overrides/config'
        directory.mkdir(parents=True)
        (directory / 'link').symlink_to(self.root / 'overrides/config', target_is_directory=True)
        with self.assertRaises(pack_validation.Invalid):
            n.load_server_overrides(self.root)

    def test_client_verifier_rejects_server_override_entry(self):
        name = 'server-overrides/config/server.toml'
        file = self.root / name
        file.parent.mkdir(parents=True)
        file.write_bytes(self.config)
        client, receipt, inputs = self.export(extra={name: self.config})
        with self.assertRaises(pack_validation.Invalid):
            n.verify_client(client, receipt, inputs)

    def test_repack_preserves_manifest_bytes_and_is_reproducible(self):
        client,_,_=self.export(); other=self.root.parent/'again.zip';n.canonical_zip(self.root.parent/'raw.zip',other)
        self.assertEqual(client.read_bytes(),other.read_bytes())
        with zipfile.ZipFile(client) as a,zipfile.ZipFile(self.root.parent/'raw.zip') as b:
            self.assertEqual(a.read('manifest.json'),b.read('manifest.json'))
    def test_builder_module_and_compiler_are_verified(self):
        raw=f'packwiz: go{n.GO_VERSION}\n\tmod\tgithub.com/packwiz/packwiz\t{n.MODULE}\t{n.MODULE_SUM}\n'
        with patch('subprocess.check_output',return_value=raw.encode()):n.verify_tool(Path('binary'))
        with patch('subprocess.check_output',return_value=raw.replace(n.MODULE,'other').encode()),self.assertRaises(pack_validation.Invalid):
            n.verify_tool(Path('binary'))
    def test_export_staging_has_fixed_ids_no_fabricated_download_hashes(self):
        directory = self.root / 'server-overrides/config'
        directory.mkdir(parents=True)
        (directory / 'server.toml').write_bytes(self.config)
        meta,refs,overrides,_=n.load_inputs(self.root);stage=self.root.parent/'stage';stage.mkdir()
        n.stage(stage,meta,refs,overrides)
        text=(stage/'mods/2.pw.toml').read_text()
        self.assertIn('side = "client"',text);self.assertIn('file-id = 200',text)
        self.assertNotIn('[download]',text)
        self.assertEqual((stage/'config/example.toml').read_bytes(),self.config)
        self.assertFalse((stage / 'config/server.toml').exists())
        self.assertFalse((stage / 'server-overrides').exists())

if __name__=='__main__':unittest.main()
