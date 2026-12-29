"""Check installer inputs without executing MODs or Minecraft."""
import hashlib
import json
import sys
import tempfile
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
    def build(self):
        files=s.blobs(self.client,self.policy,self.refs,'synthetic-next')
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
        art = {'projectID': 1603954, 'fileID': 10578606, 'required': True}
        self.assertEqual(refs['client'][1603954], art)
        self.assertEqual(refs['server'][1603954], art)
        polymorph = {'projectID': 388800, 'fileID': 6794589, 'required': True}
        self.assertEqual(refs['client'][388800], polymorph)
        self.assertEqual(refs['server'][388800], polymorph)
        self.assertEqual(refs['server'][887484], {'projectID': 887484, 'fileID': 7976140, 'required': True})
        streams = 'overrides/config/streamsreflowing.properties'
        c2me = 'overrides/config/c2me.toml'
        expected = b'offloadRegionBuilds=true\n'
        pack_validation.checked_override(overrides[streams], streams)
        with zipfile.ZipFile(self.client, 'w') as client:
            client.writestr('manifest.json', json.dumps({
                'version': meta['version'], 'files': list(refs['client'].values()),
            }))
            client.writestr('modlist.html', '<html>test</html>')
            for name, content in overrides.items():
                client.writestr(name, content)

        s.write_zip(self.server, s.blobs(self.client, build_pack.policy(overrides), refs, meta['version']))
        for path in (self.client, self.server):
            with self.subTest(pack=path.name), zipfile.ZipFile(path) as archive:
                self.assertNotIn(c2me, archive.namelist())
                self.assertEqual(archive.read(streams), expected)

        with zipfile.ZipFile(self.server) as server:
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
                       './downloads:/downloads:ro', 'CF_FORCE_INCLUDE_MODS: "248787"'):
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
                       streams, c2me, 'world seed', 'offloadRegionBuilds=false'):
            with self.subTest(detail=detail):
                self.assertIn(detail, upgrade)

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
