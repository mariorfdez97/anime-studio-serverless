"""Build-time ONLY downloads. Public auxiliary weights, pinned and SHA256 checked."""
import argparse
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', choices=['klein', 'qwen'], required=True)
    parser.add_argument('--destination', default='/opt/studio-models')
    args = parser.parse_args()
    spec = json.loads((ROOT / 'serverless/character-models.json').read_text())[args.model]
    for row in spec['files']:
        if row['source'] != 'baked':
            continue
        dest = Path(args.destination) / row['folder'] / row['filename']
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = 'https://huggingface.co/' + row['repo'] + '/resolve/' + row['revision'] + '/' + row['path']
        digest = hashlib.sha256()
        part = dest.with_suffix('.part')
        try:
            with urllib.request.urlopen(url, timeout=180) as source, part.open('wb') as target:
                while chunk := source.read(8 * 1024 * 1024):
                    digest.update(chunk)
                    target.write(chunk)
            if part.stat().st_size != row['size'] or digest.hexdigest() != row['sha256']:
                raise RuntimeError('Peso incompleto o SHA256 incorrecto: ' + row['filename'])
            part.replace(dest)
        finally:
            part.unlink(missing_ok=True)
        print('BUILD_VERIFIED', row['filename'], flush=True)


if __name__ == '__main__':
    main()
