"""Repair the stale access-transformer declaration in the installed DashPanels 2.1 JAR."""
import argparse
import hashlib
import io
import os
import tempfile
import zipfile
from pathlib import Path

ORIGINAL = '2598d248c4820d58c5fb7e19ddf2106960d758b6ff7c419aa4bc57e176b2540b'
REPAIRED = 'de2dc3356f956a4662efd194f735196c37fce23db337baa43e940ec5b0dfea9b'
FANCY = 'META-INF/jarjar/fancytabsections-6.0-NEOFORGE-1.21.1.jar'
WD = 'META-INF/jarjar/wdUtils-1.2-NEOFORGE-1.21.1.jar'
METADATA = 'META-INF/neoforge.mods.toml'
STALE = b'[[accessTransformers]]\nfile="META-INF/accesstransformer.cfg"\n'


def rewrite(blob, entries):
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(blob)) as source, zipfile.ZipFile(output, 'w') as dest:
        for info in source.infolist():
            content = source.read(info)
            if info.filename == entries[0]:
                if len(entries) > 1:
                    content = rewrite(content, entries[1:])
                else:
                    if content.count(STALE) != 1:
                        raise ValueError('Unexpected wdUtils metadata')
                    content = content.replace(STALE, b'')
            dest.writestr(info, content, compress_type=zipfile.ZIP_STORED)
    return output.getvalue()


def repair(path):
    blob = path.read_bytes()
    digest = hashlib.sha256(blob).hexdigest()
    if digest == REPAIRED:
        return 'Already repaired'
    if digest != ORIGINAL:
        raise ValueError('Expected the official DashPanels 2.1 NeoForge JAR (file 8592505)')
    updated = rewrite(blob, [FANCY, WD, METADATA])
    if hashlib.sha256(updated).hexdigest() != REPAIRED:
        raise ValueError('Unexpected repair output')
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        staged = Path(temp.name)
    try:
        staged.write_bytes(updated)
        staged.chmod(path.stat().st_mode)
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)
    return 'Repaired DashPanels 2.1'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('jar', type=Path)
    try:
        print(repair(parser.parse_args().jar))
    except (OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')
