"""Publish verified client/server bytes once, with durable per-file claims.

Default: offline dry-run. An ambiguous API response never triggers an automatic retry.
"""
import argparse
import hashlib
import http.client
import json
import os
import re
import ssl
import subprocess
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

import curseforge_api
import pack_validation
import serverpack

REPOSITORY = 'aiagate/shimae-server-modpack'


def fingerprint(project, version, client_sha, server_sha):
    return dict(project_id=project, version=version, client_sha256=client_sha,
                server_sha256=server_sha)


def check_record(record, identity, kind, parent=None):
    pack_validation.need(isinstance(record, dict) and record.get('schema_version') == 1 and
                 all(record.get(k) == v for k, v in identity.items()) and
                 record.get('kind') == kind and pack_validation.positive(record.get('file_id')),
                 'publication result does not match the verified bytes/project/version')
    if kind == 'server':
        pack_validation.need(record.get('parent_file_id') == parent, 'server result has a different parent')
    return record['file_id']


class GitHubJournal:
    """Immutable Release assets: claim BEFORE POST, result AFTER accepted ID.

    A claim without a result blocks every later run, including a fresh dispatch.
    No clobber/delete. Artifacts are supplementary evidence, not the durable lock.
    """
    def __init__(self, tag, identity):
        self.tag, self.identity = tag, identity

    def command(self, args, *, output=False):
        try:
            return subprocess.check_output(['gh', *args], stderr=subprocess.PIPE)
        except subprocess.CalledProcessError:
            raise pack_validation.Invalid('GitHub journal operation failed; no automatic retry') from None

    def name(self, kind, phase):
        return f'curseforge-{kind}-{self.identity[kind + "_sha256"]}-{phase}.json'

    def read(self, kind, phase):
        assets = pack_validation.parse_json(self.command(['release', 'view', self.tag, '--repo',
            REPOSITORY, '--json', 'assets']))['assets']
        matches = [a for a in assets if a['name'] == self.name(kind, phase)]
        pack_validation.need(len(matches) <= 1, 'duplicate journal asset')
        if not matches:
            return None
        asset = matches[0]
        pack_validation.need(0 < asset['size'] <= 65536,
                     'invalid journal asset state/size')
        match = re.fullmatch(r'https://api.github.com/repos/' + REPOSITORY +
                            r'/releases/assets/([1-9][0-9]*)', asset['apiUrl'])
        if match is None:
            raise pack_validation.Invalid('journal asset belongs to another repository')
        raw = self.command(['api', f'repos/{REPOSITORY}/releases/assets/{match[1]}',
                            '-H', 'Accept: application/octet-stream'])
        pack_validation.need(len(raw) == asset['size'] and len(raw) <= 65536 and
                     asset.get('digest') == 'sha256:' + hashlib.sha256(raw).hexdigest(),
                     'journal bytes/digest mismatch')
        return pack_validation.parse_json(raw)

    def write(self, kind, phase, record):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / self.name(kind, phase)
            path.write_text(json.dumps(record, indent=2)+'\n')
            # Creation is exclusive at GitHub too. Never use --clobber.
            self.command(['release', 'upload', self.tag, str(path), '--repo', REPOSITORY])
        pack_validation.need(self.read(kind, phase) == record, 'journal write not verified')

    def claim(self, kind):
        pack_validation.need(self.read(kind, 'claim') is None,
                     'previous submission claim exists without a result; inspect dashboard/receipt, never resend blindly')
        record = dict(schema_version=1, **self.identity, kind=kind, status='submission_unconfirmed')
        self.write(kind, 'claim', record)

    def result(self, kind, file_id, parent=None):
        record: dict[str, Any] = dict(schema_version=1, **self.identity, kind=kind,
                      status='accepted_pending_moderation', file_id=file_id)
        if kind == 'server':
            record['parent_file_id'] = parent
        self.write(kind, 'result', record)


def submit_file(path, project_id, metadata, token, connection_factory=http.client.HTTPSConnection):
    curseforge_api.token_check(token)
    boundary = 'cf-' + uuid.uuid4().hex
    filename = path.name
    pack_validation.need(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*\.zip', filename), 'unsafe upload filename')
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="metadata"\r\n'
        'Content-Type: application/json\r\n\r\n' + json.dumps(metadata) +
        f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        'Content-Type: application/zip\r\n\r\n').encode()
    tail = f'\r\n--{boundary}--\r\n'.encode()
    def body():
        yield head
        with path.open('rb') as handle:
            while chunk := handle.read(1024*1024):
                yield chunk
        yield tail
    connection, phase, status = None, 'connection_setup', None
    try:
        connection = connection_factory(curseforge_api.HOST, timeout=600)
        phase = 'request'
        connection.request('POST', f'/api/projects/{project_id}/upload-file', body(),
            {'X-Api-Token': token, 'Content-Type': f'multipart/form-data; boundary={boundary}',
             'Content-Length': str(len(head) + path.stat().st_size + len(tail))})
        phase = 'response_headers'
        response = connection.getresponse()
        status = response.status
        if type(status) is not int or not 200 <= status < 300:
            raise curseforge_api.SubmissionError('http_non_success', phase, status,
                                          curseforge_api.read_error_summary(response, (token,)))
        phase = 'response_body'
        raw = response.read(65537)
        if len(raw) > 65536:
            raise curseforge_api.SubmissionError('response_too_large', phase, status)
        try:
            result = pack_validation.parse_json(raw)
        except (ValueError, UnicodeError):
            raise curseforge_api.SubmissionError('invalid_json_response', phase, status) from None
        if not isinstance(result, dict) or not pack_validation.positive(result.get('id')):
            raise curseforge_api.SubmissionError('missing_valid_file_id', phase, status)
        return result['id']
    except curseforge_api.SubmissionError:
        raise
    except ssl.SSLError:
        raise curseforge_api.SubmissionError('tls_error', phase, status) from None
    except TimeoutError:
        raise curseforge_api.SubmissionError('timeout', phase, status) from None
    except OSError:
        raise curseforge_api.SubmissionError('connection_error', phase, status) from None
    except http.client.HTTPException:
        raise curseforge_api.SubmissionError('http_protocol_error', phase, status) from None
    finally:
        if connection is not None:
            try:
                connection.close()
            except (OSError, http.client.HTTPException):
                pass


def server_metadata(config,version,changelog,parent,manual=False):
    # Child files inherit game versions. Avoid optional name resolution on the
    # parent route. isServerPack is an undocumented hint used by other uploaders;
    # only the read-only publication verifier can confirm actual classification.
    return {'changelog':changelog,'changelogType':'markdown',
        'displayName':f'Shimae Server Modpack {version} - Server Pack',
        'releaseType':config['release_type'],'parentFileID':parent,'isServerPack':True,
        'isMarkedForManualRelease':manual}


def publish(client, server, config, version, changelog, identity, journal,
            *, mode='client_server', manual=False, token='', uploader=submit_file, receipt=None,
            existing_client_file_id=None, verifier=None):
    def save():
        if receipt:
            receipt.write_text(json.dumps(result, indent=2)+'\n')
    result = dict(schema_version=1, **identity, mode=mode, status='validated',
                  client_file_id=None, server_file_id=None)
    save()  # A bad local receipt path stops before any network mutation.
    parent = None
    for kind, path in (('client', client), ('server', server)):
        existing = journal.read(kind, 'result')
        if kind == 'client' and existing_client_file_id:
            if existing:
                pack_validation.need(existing['file_id'] == existing_client_file_id, 'recorded client ID differs')
            else:
                (verifier or verify_existing_client)(existing_client_file_id, config['project_id'], client)
                journal.result('client', existing_client_file_id)
                existing = dict(schema_version=1, **identity, kind='client', file_id=existing_client_file_id)
        if existing:
            file_id = check_record(existing, identity, kind, parent)
        else:
            if kind == 'client' and mode == 'server_only':
                raise pack_validation.Invalid('server_only needs a matching recorded client file ID')
            # Token validity/format is checked before taking an irreversible claim.
            curseforge_api.token_check(token)
            journal.claim(kind)
            result['status'] = 'submission_unconfirmed'
            result['pending_kind'] = kind
            save()
            if kind == 'client':
                metadata = curseforge_api.metadata(config, changelog, manual=manual)
            else:
                metadata = server_metadata(config,version,changelog,parent,manual)
            file_id = uploader(path, config['project_id'], metadata, token)
            # Keep accepted ID locally even if durable result upload fails.
            result[kind + '_file_id'] = file_id
            result['status'] = 'accepted_pending_journal'
            save()
            journal.result(kind, file_id, parent)
        result[kind + '_file_id'] = file_id
        result['pending_kind'] = None
        save()
        if kind == 'client':
            parent = file_id
    result['status'] = 'recorded_existing_or_accepted_pending_moderation'
    save()
    return result


def verify_existing_client(file_id, project_id, client):
    pack_validation.need(pack_validation.positive(file_id), 'existing client ID must be positive')
    def get(host, path, limit):
        conn = http.client.HTTPSConnection(host, timeout=120)
        try:
            conn.request('GET', path, headers={'User-Agent': 'Shimae-publication-parent-verifier'})
            response = conn.getresponse()
            pack_validation.need(response.status == 200, 'existing client is not publicly verifiable; no retry')
            raw = response.read(limit+1)
            pack_validation.need(len(raw) <= limit, 'existing client verification size limit')
            return raw
        finally:
            conn.close()
    row = pack_validation.parse_json(get('www.curseforge.com',
        f'/api/v1/mods/{project_id}/files/{file_id}', 1024*1024))
    row = row.get('data', row)
    name = row['fileName']
    pack_validation.need(row['id'] == file_id and row['projectId'] == project_id and row['status'] == 4 and
                 row['fileLength'] == client.stat().st_size and isinstance(name,str) and
                 '/' not in name and '\\' not in name and not any(ord(c)<32 for c in name),
                 'existing client file identity/status/size differs')
    raw = get('mediafilez.forgecdn.net',
        f'/files/{file_id//1000}/{file_id%1000}/{quote(name,safe="")}', pack_validation.MAX_ZIP)
    pack_validation.need(hashlib.sha256(raw).hexdigest() == serverpack.sha(client),
                 'existing CurseForge client bytes differ from verified client ZIP')


def release_notes(changelog, version):
    sections = re.split(r'^##[ \t]+([^\n]*)', changelog, flags=re.MULTILINE)
    matches = [body.strip() for title, body in zip(sections[1::2], sections[2::2])
               if title.strip() == version]
    if len(matches) != 1 or not matches[0]:
        raise ValueError(f'CHANGELOG.md must contain one non-empty "## {version}" section')
    return matches[0]


def publish_github(client, server, version, client_sha, server_sha, notes):
    tag = 'v' + version
    try:
        raw = subprocess.check_output(['gh', 'release', 'view', tag, '--repo', REPOSITORY,
                                       '--json', 'assets'], stderr=subprocess.PIPE)
    except subprocess.CalledProcessError:
        # Distinguish missing release from transport/auth errors, before creating a tag.
        try:
            subprocess.check_output(['gh', 'api', f'repos/{REPOSITORY}'], stderr=subprocess.PIPE)
            response = subprocess.run(['gh', 'api', f'repos/{REPOSITORY}/releases/tags/{tag}'],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            pack_validation.need(response.returncode != 0 and b'HTTP 404' in response.stderr,
                         'GitHub release lookup failed; no creation attempted')
            subprocess.run(['gh', 'release', 'create', tag, '--repo', REPOSITORY, '--target',
                os.environ['GITHUB_SHA'], '--title', f'Shimae Server Modpack {version}', '--notes-file', '-'],
                input=notes.encode('utf-8'), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            raw = subprocess.check_output(['gh', 'release', 'view', tag, '--repo', REPOSITORY,
                                           '--json', 'assets'], stderr=subprocess.PIPE)
        except (subprocess.CalledProcessError, KeyError):
            raise pack_validation.Invalid('GitHub release creation not confirmed; inspect before retry') from None
    assets = pack_validation.parse_json(raw)['assets']
    for path, expected in ((client, client_sha), (server, server_sha)):
        existing = [a for a in assets if a['name'] == path.name]
        if existing:
            pack_validation.need(len(existing) == 1 and existing[0]['size'] == path.stat().st_size and
                         existing[0].get('digest') == 'sha256:' + expected,
                         'same-name GitHub asset differs; never overwrite')
        else:
            try:
                subprocess.run(['gh', 'release', 'upload', tag, str(path), '--repo', REPOSITORY],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            except subprocess.CalledProcessError:
                raise pack_validation.Invalid('GitHub asset upload not confirmed; inspect before retry') from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client-receipt', type=Path, required=True)
    parser.add_argument('--client', type=Path, required=True)
    parser.add_argument('--server', type=Path, required=True)
    parser.add_argument('--server-receipt', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    parser.add_argument('--submit', action='store_true')
    parser.add_argument('--mode', choices=('client_server', 'server_only'), default='client_server')
    parser.add_argument('--manual-release', action='store_true')
    parser.add_argument('--existing-client-file-id', type=int)
    args = parser.parse_args()
    try:
        import build_pack
        inputs = build_pack.load_inputs()
        meta, refs, overrides, source_sha = inputs
        client_sha = build_pack.verify_client(args.client,
            pack_validation.parse_json(args.client_receipt.read_bytes()), inputs)
        policy = build_pack.policy(overrides)
        configs = {'client': build_pack.runtime_config(meta, client_sha)}
        lock = {'version': meta['version']}
        server = pack_validation.parse_json(args.server_receipt.read_bytes())
        serverpack.verify_prepared(args.server, server, args.client,
            policy, lock['version'], refs)
        identity = fingerprint(configs['client']['project_id'], lock['version'], client_sha, server['sha256'])
        try:
            notes = release_notes(Path('CHANGELOG.md').read_text(encoding='utf-8'), lock['version'])
        except ValueError as error:
            print(f'STOP: {error}')
            return 1
        if not args.submit:
            dry = dict(schema_version=1, **identity, status='dry_run_no_network', mode=args.mode,
                       client_metadata=curseforge_api.metadata(configs['client'], notes, manual=args.manual_release),
                       server_metadata=server_metadata(configs['client'], lock['version'], notes,
                           args.existing_client_file_id or 'recorded-or-returned-client-file-id', args.manual_release))
            with args.receipt.open('x') as handle:
                json.dump(dry, handle, indent=2); handle.write('\n')
            print('DRY RUN: both ZIPs verified; no network mutation or upload.')
            return 0
        pack_validation.need(os.environ.get('GITHUB_REF') == 'refs/heads/main', 'submission is main-only')
        pack_validation.need(os.environ.get('CURSEFORGE_SUBMISSION_ENABLED') == 'true', 'submission is disabled')
        pack_validation.need(not args.receipt.exists(), 'use a new receipt path')
        curseforge_api.token_check(os.environ.get('CURSEFORGE_API_TOKEN', ''))
        import curseforge_preflight
        audit = curseforge_preflight.audit(os.environ.get('CURSEFORGE_API_TOKEN', ''))
        if (audit['status'] != 'read_complete' or audit.get('missing_names') != [] or
                audit.get('category') not in ('all_metadata_names_exist', 'all_metadata_names_present_with_variants')):
            with args.receipt.open('x') as handle:
                json.dump(dict(schema_version=1, **identity, status='authentication_preflight_failed',
                    audit=audit), handle, indent=2)
            raise pack_validation.Invalid('read-only Upload API audit failed; no publication attempted')
        publish_github(args.client, args.server, lock['version'], client_sha, server['sha256'], notes)
        result = publish(args.client, args.server, configs['client'], lock['version'],
            notes, identity,
            GitHubJournal('v'+lock['version'], identity), mode=args.mode,
            existing_client_file_id=args.existing_client_file_id,
            manual=args.manual_release, token=os.environ.get('CURSEFORGE_API_TOKEN', ''), receipt=args.receipt)
        print(json.dumps(result, indent=2))
    except curseforge_api.SubmissionError as error:
        if args.receipt.exists():
            record = pack_validation.parse_json(args.receipt.read_bytes())
            record['error'] = error.diagnostics
            args.receipt.write_text(json.dumps(record, indent=2)+'\n')
        print('STOP:', error)
        return 1
    except (pack_validation.Invalid, OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile):
        print('STOP: publication not confirmed; preserve receipts and check dashboard before retry.')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
