"""Check that both distributions remove Coasters but retain its world migration."""
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_pack
import serverpack

ROOT = Path(__file__).resolve().parents[1] / 'pack'
REMAP = 'overrides/config/remapids/remaps/createcoasters.json'


class CoastersRemovalTests(unittest.TestCase):
    def test_removal_and_block_migration(self):
        meta, refs, client, _ = build_pack.load_inputs(ROOT)
        server_overrides = build_pack.load_server_overrides(ROOT)
        for side in ('client', 'server'):
            self.assertNotIn(1298151, refs[side])  # Create Coasters
            for pid in (1493230, 646668, 1601871):  # Remap IDs, Big Cannons, Coasters Simulated
                self.assertIn(pid, refs[side])

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'client.zip'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('manifest.json', json.dumps({'version': meta['version']}))
                archive.writestr('modlist.html', '<ul></ul>')
                for name, blob in client.items():
                    archive.writestr(name, blob)
            server = serverpack.blobs(path, build_pack.policy(client, server_overrides), refs, meta['version'],
                                      server_overrides=server_overrides)

        for files in (client, server):
            self.assertFalse(any(n.startswith('overrides/config/openloader/packs/shimae_coasters/')
                                 for n in files))
            self.assertCountEqual(json.loads(files[REMAP])['remaps'], [
                {'source': f'createcoasters:{block}', 'target': 'minecraft:air', 'types': ['block']}
                for block in ('boost_block', 'speed_block', 'lock_block', 'hands_up_block')
            ])
