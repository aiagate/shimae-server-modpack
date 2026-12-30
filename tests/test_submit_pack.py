"""Submission state tests use fake journals and fake POSTs; no API calls."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import curseforge_api
import pack_validation
import submit_pack as p


class Journal:
    def __init__(self): self.rows={}
    def read(self,k,phase): return self.rows.get((k,phase))
    def claim(self,k):
        pack_validation.need((k,'claim') not in self.rows,'unconfirmed previous claim')
        self.rows[k,'claim']=True
    def result(self,k,fid,parent=None):
        row: dict[str, Any] = dict(schema_version=1,**IDENTITY,kind=k,file_id=fid)
        if k=='server': row['parent_file_id']=parent
        self.rows[k,'result']=row

IDENTITY=p.fingerprint(1733082,'synthetic-next','a'*64,'b'*64)
CONFIG=dict(project_id=1733082,display_name='Synthetic',release_type='alpha',
    game_version_names=['1.21.1','NeoForge','Client'])

class PublicationTests(unittest.TestCase):
    def call(self,j,u,**extra):
        return p.publish(Path('client.zip'),Path('server.zip'),CONFIG,'synthetic-next',
            'test',IDENTITY,j,token='synthetic-token',uploader=u,**extra)
    def test_parent_link_and_rerun_never_posts_again(self):
        journal=Journal(); upload=Mock(side_effect=[101,102])
        result=self.call(journal,upload)
        child=upload.call_args_list[1].args[2]
        self.assertEqual(child['parentFileID'],101)
        self.assertIs(child['isServerPack'],True)
        self.assertNotIn('isServerPack',upload.call_args_list[0].args[2])
        self.assertNotIn('gameVersionNames',child)
        self.assertNotIn('gameVersions',child)
        self.assertEqual(result['server_file_id'],102)
        self.call(journal,upload)
        self.assertEqual(upload.call_count,2)
    def test_child_timeout_preserves_parent_and_blocks_fresh_dispatch(self):
        journal=Journal(); upload=Mock(side_effect=[101,curseforge_api.SubmissionError('timeout','request')])
        with self.assertRaises(curseforge_api.SubmissionError): self.call(journal,upload)
        row = journal.read('client', 'result')
        assert row is not None
        self.assertEqual(row['file_id'], 101)
        with self.assertRaises(pack_validation.Invalid): self.call(journal,upload)
        self.assertEqual(upload.call_count,2)
    def test_client_timeout_blocks_every_retry(self):
        journal=Journal(); upload=Mock(side_effect=curseforge_api.SubmissionError('timeout','response_body'))
        for _ in range(2):
            with self.assertRaises((pack_validation.Invalid,curseforge_api.SubmissionError)): self.call(journal,upload)
        upload.assert_called_once()
    def test_server_only_requires_matching_parent(self):
        upload=Mock(); journal=Journal()
        with self.assertRaises(pack_validation.Invalid): self.call(journal,upload,mode='server_only')
        upload.assert_not_called(); self.assertEqual(journal.rows,{})
        journal.result('client',101)
        upload.return_value=102
        self.call(journal,upload,mode='server_only')
        upload.assert_called_once(); self.assertEqual(upload.call_args.args[2]['parentFileID'],101)
        self.assertIs(upload.call_args.args[2]['isServerPack'],True)
    def test_child_metadata_rejection_never_falls_back_to_another_post(self):
        journal=Journal()
        upload=Mock(side_effect=[101,curseforge_api.SubmissionError('rejected','response_body')])
        with self.assertRaises(curseforge_api.SubmissionError): self.call(journal,upload)
        self.assertIs(upload.call_args_list[1].args[2]['isServerPack'],True)
        with self.assertRaises(pack_validation.Invalid): self.call(journal,upload)
        self.assertEqual(upload.call_count,2)
        row = journal.read('client', 'result')
        assert row is not None
        self.assertEqual(row['file_id'], 101)
    def test_explicit_existing_parent_is_verified_before_server_only(self):
        journal=Journal(); upload=Mock(return_value=102); verifier=Mock()
        self.call(journal,upload,mode='server_only',existing_client_file_id=101,verifier=verifier)
        verifier.assert_called_once_with(101,1733082,Path('client.zip'))
        upload.assert_called_once()
    def test_wrong_existing_parent_bytes_cannot_post(self):
        upload=Mock(); verifier=Mock(side_effect=pack_validation.Invalid('wrong bytes'))
        with self.assertRaises(pack_validation.Invalid):
            self.call(Journal(),upload,existing_client_file_id=101,verifier=verifier)
        upload.assert_not_called()
    def test_result_parent_mismatch_fails(self):
        journal=Journal(); journal.result('client',101); journal.result('server',102,999)
        upload=Mock()
        with self.assertRaises(pack_validation.Invalid): self.call(journal,upload)
        upload.assert_not_called()
    def test_accepted_id_survives_journal_write_failure(self):
        journal=Journal(); journal.result=Mock(side_effect=pack_validation.Invalid('journal failed'))
        with tempfile.TemporaryDirectory() as tmp:
            receipt=Path(tmp)/'receipt.json'
            with self.assertRaises(pack_validation.Invalid): self.call(journal,Mock(return_value=101),receipt=receipt)
            record=json.loads(receipt.read_text())
            self.assertEqual(record['client_file_id'],101)
            self.assertEqual(record['status'],'accepted_pending_journal')
    def test_unwritable_receipt_stops_before_any_claim_or_post(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal=Mock();upload=Mock()
            with self.assertRaises(OSError):self.call(journal,upload,receipt=Path(tmp))
            journal.read.assert_not_called();upload.assert_not_called()
    def test_both_uploads_publish_automatically_after_moderation(self):
        upload = Mock(side_effect=[101, 102])
        self.call(Journal(), upload)
        self.assertEqual(upload.call_count, 2)
        for call in upload.call_args_list:
            self.assertIs(call.args[2]['isMarkedForManualRelease'], False)

    def test_dry_run_uses_selected_publication_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'client.json').write_text('{}')
            (root/'server.json').write_text(json.dumps({'sha256': 'b'*64}))
            receipt = root/'plan.json'
            args = ['submit_pack.py', '--client', 'client.zip', '--server', 'server.zip',
                    '--client-receipt', str(root/'client.json'), '--server-receipt', str(root/'server.json'),
                    '--receipt', str(receipt), '--mode', 'server_only', '--existing-client-file-id', '101']
            server_overrides = {'server-overrides/config/server.toml': b'enabled = true\n'}
            with patch.object(sys, 'argv', args), \
                 patch('build_pack.load_inputs', return_value=({'version': 'test'}, {}, {}, 'source')), \
                 patch('build_pack.load_server_overrides', return_value=server_overrides), \
                 patch('build_pack.runtime_config', return_value=CONFIG), \
                 patch('build_pack.verify_client', return_value='a'*64), \
                 patch('serverpack.verify_prepared') as verify_server, \
                 patch.object(Path, 'read_text', return_value='## test\n- fix'):
                self.assertEqual(p.main(), 0)
                plan = json.loads(receipt.read_bytes())
                self.assertEqual(plan['mode'], 'server_only')
                self.assertEqual(plan['server_metadata']['parentFileID'], 101)
                for key in ('client_metadata', 'server_metadata'):
                    self.assertIs(plan[key]['isMarkedForManualRelease'], False)
            self.assertEqual(verify_server.call_args.kwargs['server_overrides'], server_overrides)
            self.assertEqual(set(verify_server.call_args.args[3]['override_sha256']['server']), set(server_overrides))

class ReleaseNotesTests(unittest.TestCase):
    def test_repository_0_2_0_notes_exclude_older_releases(self):
        changelog = Path(__file__).resolve().parents[1] / 'CHANGELOG.md'
        history = changelog.read_text(encoding='utf-8')
        notes = p.release_notes(history, '0.2.0')
        self.assertIn('`toms_storage-server.toml`', notes)
        self.assertIn('`basicHopperCooldown = 2`', notes)
        self.assertNotIn('## 0.2.0', notes)
        self.assertNotIn('## 0.1.9', notes)
        self.assertNotIn('server-overrides/config/', notes)

    def test_exact_version_preserves_subheadings_and_excludes_other_releases(self):
        history = ('# Changelog\n## 未リリース\n次回\n## 0.1.10\n別の版\n'
                   '## 0.1.1\n\n- 修正\n\n### 移行\n手順\n\n## 0.1.0\n初版')
        self.assertEqual(p.release_notes(history, '0.1.1'), '- 修正\n\n### 移行\n手順')
        self.assertEqual(p.release_notes(history, '0.1.0'), '初版')

    def test_missing_duplicate_or_empty_section_is_rejected(self):
        for history in ('## 0.1.10\nother', '## 0.1.1\na\n## 0.1.1\nb', '## 0.1.1\n\n## 0.1.0\nold'):
            with self.subTest(history=history), self.assertRaises(ValueError):
                p.release_notes(history, '0.1.1')

    def test_github_creation_uses_selected_notes(self):
        missing = p.subprocess.CalledProcessError(1, 'gh')
        with patch.dict('os.environ', {'GITHUB_SHA': 'abc'}), \
             patch('subprocess.check_output', side_effect=[missing, b'{}', b'{"assets":[]}']), \
             patch('subprocess.run', return_value=Mock(returncode=1, stderr=b'HTTP 404')) as run:
            p.publish_github(Path('client.zip'), Path('server.zip'), '0.1.1', 'a', 'b', '- 修正')
        create = run.call_args_list[1]
        self.assertEqual(create.args[0][-2:], ['--notes-file', '-'])
        self.assertEqual(create.kwargs['input'], '- 修正'.encode())


class AuthenticationPreflightTests(unittest.TestCase):
    def test_failed_get_blocks_github_mutation_and_post_and_keeps_sanitized_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=root/'server.json'; source.write_text(json.dumps({'sha256':'b'*64}))
            (root/'client.json').write_text('{}')
            receipt=root/'receipt.json'
            (root/'client.json').write_text('{}')
            args=['submit_pack.py','--client-receipt',str(root/'client.json'),'--client',str(root/'client.zip'),'--server',str(root/'server.zip'),
                '--server-receipt',str(source),'--receipt',str(receipt),'--submit']
            config=dict(CONFIG)
            with patch.object(sys,'argv',args), patch.dict('os.environ',{
                    'GITHUB_REF':'refs/heads/main','CURSEFORGE_SUBMISSION_ENABLED':'true',
                    'CURSEFORGE_API_TOKEN':'synthetic-token'}), \
                 patch('build_pack.load_inputs',return_value=({'version':'synthetic-next'}, {}, {}, 'source')), patch('build_pack.runtime_config',return_value=config), \
                 patch('build_pack.load_server_overrides', return_value={}), \
                 patch('build_pack.verify_client',return_value='a'*64), \
                 patch('build_pack.policy',return_value={}), \
                 patch('serverpack.verify_prepared'), \
                 patch.object(Path, 'read_text', return_value='## synthetic-next\n- fix\n## old\n- old'), \
                 patch('curseforge_preflight.audit',return_value={'status':'unconfirmed','http_status':400,'category':'http_non_success'}), \
                 patch.object(p,'publish_github') as github, patch.object(p,'publish') as publisher:
                self.assertEqual(p.main(),1)
            github.assert_not_called(); publisher.assert_not_called()
            self.assertEqual(json.loads(receipt.read_text())['status'],'authentication_preflight_failed')

class RepositoryValidationTests(unittest.TestCase):
    def test_changed_client_fails_before_github_or_post(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'client.json').write_text('{}')
            args=['submit_pack.py','--client',str(root/'client.zip'),'--client-receipt',str(root/'client.json'),
                '--server',str(root/'server.zip'),'--server-receipt',str(root/'server.json'),
                '--receipt',str(root/'receipt.json'),'--submit']
            with patch.object(sys,'argv',args),patch('build_pack.load_inputs',return_value=({'version':'0.0.2'},{},{},'source')), \
                 patch('build_pack.load_server_overrides', return_value={}), \
                 patch('build_pack.verify_client',side_effect=pack_validation.Invalid('changed source bytes')), \
                 patch.object(p,'publish_github') as github,patch.object(p,'publish') as publisher:
                self.assertEqual(p.main(),1)
            github.assert_not_called();publisher.assert_not_called()
            self.assertFalse((root/'receipt.json').exists())

class VersionVariantPublicationTests(unittest.TestCase):
    def test_documented_string_metadata_passes_audit_with_multiple_type_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=root/'server.json'; source.write_text(json.dumps({'sha256':'b'*64}))
            (root/'client.json').write_text('{}')
            args=['submit_pack.py','--client-receipt',str(root/'client.json'),'--client',str(root/'client.zip'),'--server',str(root/'server.zip'),
                '--server-receipt',str(source),'--receipt',str(root/'receipt.json'),
                '--submit']
            report={'status':'read_complete','category':'all_metadata_names_present_with_variants','missing_names':[]}
            with patch.object(sys,'argv',args), patch.dict('os.environ',{
                    'GITHUB_REF':'refs/heads/main','CURSEFORGE_SUBMISSION_ENABLED':'true',
                    'CURSEFORGE_API_TOKEN':'synthetic-token'}), \
                 patch('build_pack.load_inputs',return_value=({'version':'synthetic-next'}, {}, {}, 'source')), patch('build_pack.runtime_config',return_value=dict(CONFIG)), \
                 patch('build_pack.load_server_overrides', return_value={}), \
                 patch('build_pack.verify_client',return_value='a'*64), \
                 patch('build_pack.policy',return_value={}), \
                 patch('serverpack.verify_prepared'), \
                 patch.object(Path, 'read_text', return_value='## synthetic-next\n- fix\n## old\n- old'), \
                 patch('curseforge_preflight.audit',return_value=report), \
                 patch.object(p,'publish_github') as github, \
                 patch.object(p,'publish',return_value={'status':'synthetic-no-network'}) as publisher:
                self.assertEqual(p.main(),0)
            github.assert_called_once(); publisher.assert_called_once()
            self.assertEqual(github.call_args.args[-1], '- fix')
            self.assertEqual(publisher.call_args.args[4], '- fix')

if __name__=='__main__': unittest.main()
