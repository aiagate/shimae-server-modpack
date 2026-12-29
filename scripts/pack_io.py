"""Shared fixed-reference and bounded ZIP input checks."""
import re

from pack_validation import MAX_ZIP, check_private_path, need, positive

KINDS = ('client', 'server')
UNWANTED = re.compile(r'(?i)(?:/benchmarks?/|/chunky/(?:tasks/|[^/]+\.(?:csv|properties)$)|sodium-fingerprint\.json$|'
                      r'bonsaitrees4|/tfc(?:-|\.)|/tfcoffsetsmoker|\.bak(?:\.|$))')


def check_server_override_path(name):
    parts = name.split('/')
    need(name.startswith('server-overrides/config/') and all(parts) and
         '\\' not in name and ':' not in name and
         all(ord(c) >= 32 and ord(c) != 127 for c in name) and not UNWANTED.search(name),
         'invalid server override path')
    check_private_path(parts)


def check_server_override_overlap(overrides, server_overrides):
    shared_paths = {name.removeprefix('overrides/') for name in overrides if name.startswith('overrides/')}
    server_paths = {name.removeprefix('server-overrides/') for name in server_overrides}
    need(shared_paths.isdisjoint(server_paths), 'overlapping shared and server override paths')


def reference_map(files):
    need(isinstance(files, list) and files, 'reference lock must contain files')
    result = {}
    for item in files:
        need(isinstance(item, dict) and set(item) == {'projectID', 'fileID', 'required'}
             and positive(item.get('projectID')) and positive(item.get('fileID'))
             and type(item.get('required')) is bool,
             'invalid locked MOD reference')
        need(item['projectID'] not in result, 'duplicate locked MOD reference')
        result[item['projectID']] = item
    return result


def read_blob(path):
    need(path.is_file() and not path.is_symlink() and path.suffix == '.zip', 'use a regular manifest ZIP')
    with path.open('rb') as handle:
        return handle.read(MAX_ZIP + 1)
