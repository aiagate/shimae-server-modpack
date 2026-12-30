"""Check installer inputs without executing MODs or Minecraft."""
import hashlib
import json
import sys
import tempfile
import tomllib
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import build_pack
import pack_validation
import serverpack as s


class ServerSetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.client=Path(self.tmp.name)/'client.zip'
        self.server=Path(self.tmp.name)/'server.zip'
        self.manifest=b'{ "version": "synthetic-next", "files": [{"projectID":1,"fileID":10,"required":true},{"projectID":2,"fileID":20,"required":true}] }'
        self.config=b'enabled = true\n'
        with zipfile.ZipFile(self.client,'w') as z:
            z.writestr('manifest.json',self.manifest); z.writestr('modlist.html',b'<html>test</html>')
            z.writestr('overrides/config/example.toml',self.config)
            z.writestr('overrides/config/iris.properties',b'client=true')
        self.policy={'override_sha256':{'client':{
            'overrides/config/example.toml':hashlib.sha256(self.config).hexdigest(),
            'overrides/config/iris.properties':hashlib.sha256(b'client=true').hexdigest()}}}
        self.refs={'client':{1:{'projectID':1,'fileID':10,'required':True},2:{'projectID':2,'fileID':20,'required':True}},
                   'server':{1:{'projectID':1,'fileID':10,'required':True}}}
    def build(self, server_overrides=None):
        files=s.blobs(self.client,self.policy,self.refs,'synthetic-next',server_overrides=server_overrides)
        s.write_zip(self.server,files)
        return files,dict(schema_version=1,version='synthetic-next',client_sha256=s.sha(self.client),
            sha256=s.sha(self.server),size_bytes=self.server.stat().st_size,filename=self.server.name,
            format='manifest-installer-input')
    def test_unchanged_manifest_configs_no_jars_and_explicit_consent(self):
        files,receipt=self.build()
        self.assertEqual(files['manifest.json'],self.manifest)
        self.assertEqual(files['modlist.html'], b'<html>test</html>')
        self.assertEqual(files['overrides/config/example.toml'],self.config)
        self.assertNotIn('overrides/config/iris.properties',files)
        self.assertFalse(any(n.endswith('.jar') for n in files))
        compose=files['compose.yaml'].decode()
        self.assertIn('      TYPE: AUTO_CURSEFORGE\n', compose)
        self.assertIn('      CF_SLUG: shimae-server-modpack\n', compose)
        for entry in ('CF_EXCLUDE_MODS', 'CF_FORCE_INCLUDE_MODS', 'CF_EXCLUDE_INCLUDE_FILE',
                      'CF_MODPACK_ZIP', './:/pack:ro', './downloads:/downloads:ro'):
            with self.subTest(entry=entry):
                self.assertNotIn(entry, compose)
        self.assertIn('${EULA:?',compose)
        self.assertNotIn('EULA: true',compose)
        self.assertIn('server-data:/data',compose)
        self.assertIn('      - "${MC_PORT:-25565}:25565"\n', compose)
        self.assertIn('      - "${MC_PORT:-25565}:25565/udp"\n', compose)
        self.assertEqual(json.loads(files['SERVER-REFERENCES.json']), {
            'schema_version': 1,
            'version': 'synthetic-next',
            'files': [self.refs['server'][1]],
            'excluded_project_ids': [2],
        })
        s.verify_prepared(self.server,receipt,self.client,self.policy,'synthetic-next',self.refs)
    def test_release_config_overrides_and_upgrade_notes(self):
        root = Path(__file__).resolve().parents[1] / 'pack'
        meta, refs, overrides, _ = build_pack.load_inputs(root)
        server_overrides = build_pack.load_server_overrides(root)
        self.assertEqual(meta['version'], '0.2.0')
        clutter_no_more = {'projectID': 1339454, 'fileID': 9397567, 'required': True}
        for side in ('client', 'server'):
            with self.subTest(side=side):
                self.assertNotIn(670986, refs[side])
                self.assertEqual(refs[side][1339454], clutter_no_more)
        art = {'projectID': 1603954, 'fileID': 10578606, 'required': True}
        self.assertEqual(refs['client'][1603954], art)
        self.assertEqual(refs['server'][1603954], art)
        distant_horizons = {'projectID': 508933, 'fileID': 10567583, 'required': True}
        self.assertEqual(refs['client'][508933], distant_horizons)
        self.assertEqual(refs['server'][508933], distant_horizons)
        polymorph = {'projectID': 388800, 'fileID': 6794589, 'required': True}
        self.assertEqual(refs['client'][388800], polymorph)
        self.assertEqual(refs['server'][388800], polymorph)
        self.assertEqual(refs['server'][887484], {'projectID': 887484, 'fileID': 7976140, 'required': True})
        streams = 'overrides/config/streamsreflowing.properties'
        gateways = 'overrides/config/immersive_gateways.json'
        toms_storage = 'overrides/config/toms_storage-server.toml'
        expected_streams = b'''alignReadPoints=true
offloadRegionBuilds=true
helpPrepareRegions=true
fastTerrainEstimate=true
fastChunkLoading=true
terrainFit=2
bankFeatures=1
allWaterFlora=0
underwaterFlora=1
serverStreamParticles=false
'''
        expected_server_paths = {'servercore/config.yml', 'servercore/optimizations.yml',
                                 'c2me.toml', 'DistantHorizons.toml', 'krypton_fnp.yaml'}
        prefix = 'server-overrides/config/'
        self.assertEqual(set(server_overrides), {prefix + path for path in expected_server_paths})
        with zipfile.ZipFile(self.client, 'w') as client:
            client.writestr('manifest.json', json.dumps({
                'version': meta['version'], 'files': list(refs['client'].values()),
            }))
            client.writestr('modlist.html', '<html>test</html>')
            for name, content in overrides.items():
                client.writestr(name, content)

        policy = build_pack.policy(overrides, server_overrides)
        s.write_zip(self.server, s.blobs(self.client, policy, refs, meta['version'],
                                        server_overrides=server_overrides))
        for path in (self.client, self.server):
            with self.subTest(pack=path.name), zipfile.ZipFile(path) as archive:
                self.assertEqual(archive.read(streams), expected_streams)
                self.assertEqual(archive.read(gateways), overrides[gateways])
                hopper_config = archive.read(toms_storage)
                self.assertEqual(hopper_config, overrides[toms_storage])
                pack_validation.checked_override(hopper_config, toms_storage)
                self.assertEqual(tomllib.loads(hopper_config.decode()), {'basicHopperCooldown': 2})
                portal_config = pack_validation.parse_json(archive.read(gateways))
                self.assertIs(portal_config.pop('generatePortalsAutomatically'), False)
                self.assertEqual(len(portal_config.pop('colors')), 69)
                self.assertEqual(portal_config, {
                    'minDistance': 1024, 'maxDistance': 8096, 'onlyPlayersCanTeleport': True,
                    'version': 0, 'name': 'immersive_gateways',
                })
                for config in expected_server_paths:
                    matches = [n for n in archive.namelist() if n == config or n.endswith('/' + config)]
                    self.assertEqual(matches, [prefix + config] if path == self.server else [])

        with zipfile.ZipFile(self.server) as server:
            for name, expected in server_overrides.items():
                actual = server.read(name)
                self.assertEqual(actual, expected)
                pack_validation.checked_override(actual, name)
            self.assertEqual(tomllib.loads(server.read(prefix + 'c2me.toml').decode()), {
                'version': 3, 'globalExecutorParallelism': 3, 'threadPoolPriorityPreset': 'LOW',
                'noTickViewDistance': {'maxConcurrentChunkLoads': 10, 'chunkSendingSpeedMultiplierPercentage': 100},
            })
            self.assertEqual(tomllib.loads(server.read(prefix + 'DistantHorizons.toml').decode()), {
                '_version': 6,
                'common': {
                    'worldGenerator': {
                        'generatorPlan': 'DISABLED', 'chunkGeneratorMode': 'PRE_EXISTING_ONLY',
                        'limitIfServerUnhealthy': True, 'pauseIfMovingQuickly': True,
                    },
                    'multiThreading': {'numberOfThreads': 1, 'threadRunTimeRatio': '0.25', 'threadPriority': 1},
                },
                'server': {
                    'synchronizeOnLoad': True,
                    'maxGenerationRequestDistance': 128, 'maxSyncOnLoadRequestDistance': 128,
                    'generationRequestRateLimit': 2, 'syncOnLoadRateLimit': 10,
                    'playerBandwidthLimit': 250, 'enableRealTimeUpdates': False,
                },
            })
            self.assertEqual(server.read(prefix + 'krypton_fnp.yaml'), b'compress:\n  compressionLevel: 2\n')
            self.assertEqual(server.read(prefix + 'servercore/optimizations.yml'), b'''reduce-sync-loads: true
cache-ticking-chunks: true
fast-biome-lookups: true
''')
            self.assertEqual(server.read(prefix + 'servercore/config.yml'), b'''features:
  prevent-moving-into-unloaded-chunks: true

activation-range:
  enabled: true
  use-vertical-range: true

dynamic:
  enabled: true
  target-mspt: 35
  default-values:
    CHUNK_TICK_DISTANCE: 6
    MOBCAP_PERCENTAGE: 100
  dynamic-settings:
    - {setting: CHUNK_TICK_DISTANCE, max: 6, min: 3, increment: 1, interval: 15}
    - {setting: MOBCAP_PERCENTAGE, max: 100, min: 50, increment: 10, interval: 15}
    - {setting: SIMULATION_DISTANCE, max: 6, min: 4, increment: 1, interval: 15}
    - {setting: VIEW_DISTANCE, max: 8, min: 5, increment: 1, interval: 150}
''')
            readme = server.read('README-SERVER.md').decode()
            manifest = json.loads(server.read('manifest.json'))
            server_refs = json.loads(server.read('SERVER-REFERENCES.json'))
        self.assertEqual(manifest['version'], meta['version'])
        self.assertEqual(server_refs['version'], meta['version'])
        self.assertIn(f"# Shimae Server Modpack {meta['version']} server setup", readme)
        self.assertEqual(manifest['files'], list(refs['client'].values()))
        self.assertEqual(server_refs['files'], list(refs['server'].values()))
        self.assertEqual(server_refs['excluded_project_ids'], sorted(refs['client'].keys() - refs['server'].keys()))
        for detail in ('CF_SLUG: shimae-server-modpack', 'docker compose up -d', 'CF_FILE_ID',
                       './downloads:/downloads:ro', 'CF_FORCE_INCLUDE_MODS: "248787"',
                       '## Server-only performance configs', './server-overrides/config:/config:ro',
                       'SYNC_SKIP_NEWER_IN_DESTINATION: "false"', 'C2ME chunk load event error',
                       'generatorPlan = "DISABLED"', 'synchronizeOnLoad = true', 'C2ME 0.4.0-alpha.0.124',
                       'useDensityFunctionCompiler = false', '[vanillaWorldGenOptimizations]',
                       '`c2me_opts_dfc` `ClassCastException`'):
            with self.subTest(detail=detail):
                self.assertIn(detail, readme)
        self.assertIn('## Upgrading to 0.1.6', readme)
        upgrade = readme.split('## Upgrading to 0.1.6', 1)[1].split('\n## ', 1)[0]
        for detail in ('224 client references and 200 server references', 'client-only references',
                       'Waystones2Waypoints2 (w2w2) 2.1.0', '887484 / 7976140', 'w2w2:waystone_activated',
                       'Polymorph', '1.1.0+1.21.1 (388800 / 6794589)', 'crafting recipes',
                       '0.1.5', 'update steps above'):
            with self.subTest(detail=detail):
                self.assertIn(detail, upgrade)
        self.assertIn('## Upgrading to 0.1.5', readme)
        upgrade = readme.split('## Upgrading to 0.1.5', 1)[1].split('\n## ', 1)[0]
        for detail in ('223 client references and 198 server references',
                       'ServerCore', 'Krypton FNP', 'create_rns', '${MC_PORT:-25565}:25565/udp',
                       streams, 'config/c2me.toml', 'world seed', 'offloadRegionBuilds=false'):
            with self.subTest(detail=detail):
                self.assertIn(detail, upgrade)
        self.assertIn('## Earlier upgrades', readme)

    def test_server_override_policy_requires_exact_match(self):
        name = 'server-overrides/config/server.toml'
        self.policy['override_sha256']['server'] = {name: build_pack.digest(self.config)}
        for overrides in (None, {}, {name: b'enabled = false\n'},
                          {name: self.config, 'server-overrides/config/extra.toml': self.config}):
            with self.subTest(overrides=overrides), self.assertRaisesRegex(pack_validation.Invalid, 'reviewed policy'):
                s.blobs(self.client, self.policy, self.refs, 'synthetic-next', server_overrides=overrides)
        del self.policy['override_sha256']['server']
        with self.assertRaisesRegex(pack_validation.Invalid, 'reviewed policy'):
            s.blobs(self.client, self.policy, self.refs, 'synthetic-next', server_overrides={name: self.config})

    def test_server_override_validation_applies_even_with_matching_policy(self):
        cases = (
            ('server-overrides/config/iris.properties', self.config, 'overlapping'),
            ('overrides/config/server.toml', self.config, 'invalid server override path'),
            ('server-overrides/config/../elsewhere.toml', self.config, 'private/runtime/binary'),
            ('server-overrides/config/secret.jar', self.config, 'private/runtime/binary'),
            ('server-overrides/config/benchmark/leaked.toml', self.config, 'invalid server override path'),
            ('server-overrides/config/server.toml', b'password = "test-only"\n', 'possible credential'),
        )
        for name, blob, error in cases:
            with self.subTest(name=name), self.assertRaisesRegex(pack_validation.Invalid, error):
                self.policy['override_sha256']['server'] = {name: build_pack.digest(blob)}
                s.blobs(self.client, self.policy, self.refs, 'synthetic-next', server_overrides={name: blob})

    def test_missing_or_tampered_server_zip_override_rejected_with_fresh_receipt(self):
        name = 'server-overrides/config/server.toml'
        overrides = {name: self.config}
        self.policy['override_sha256']['server'] = {name: build_pack.digest(self.config)}
        files, receipt = self.build(overrides)
        s.verify_prepared(self.server, receipt, self.client, self.policy, 'synthetic-next', self.refs,
                          server_overrides=overrides)
        for content, error in ((None, 'unexpected server setup entries'),
                               (b'enabled = false\n', 'server setup bytes differ')):
            with self.subTest(content=content):
                self.server.unlink()
                changed = files.copy()
                if content is None:
                    del changed[name]
                else:
                    changed[name] = content
                s.write_zip(self.server, changed)
                receipt.update(sha256=s.sha(self.server), size_bytes=self.server.stat().st_size)
                with self.assertRaisesRegex(pack_validation.Invalid, error):
                    s.verify_prepared(self.server, receipt, self.client, self.policy, 'synthetic-next', self.refs,
                                      server_overrides=overrides)

    def test_added_private_or_jar_entry_rejected_even_with_new_receipt_hash(self):
        _,receipt=self.build()
        with zipfile.ZipFile(self.server,'a') as z: z.writestr('secrets.env',b'not-real')
        receipt.update(sha256=s.sha(self.server),size_bytes=self.server.stat().st_size)
        with self.assertRaises(pack_validation.Invalid): s.verify_prepared(self.server,receipt,self.client,self.policy,'synthetic-next',self.refs)
    def test_changed_reviewed_config_rejected(self):
        self.policy['override_sha256']['client']['overrides/config/example.toml']='a'*64
        with self.assertRaises(pack_validation.Invalid): self.build()
    def test_deterministic_bytes(self):
        files,_=self.build(); other=Path(self.tmp.name)/'again.zip'; s.write_zip(other,files)
        self.assertEqual(s.sha(self.server),s.sha(other))

if __name__=='__main__': unittest.main()
