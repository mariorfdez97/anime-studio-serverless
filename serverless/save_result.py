"""Decode an exported RunPod result JSON locally; no network or credentials."""
import argparse
import base64
import json
from pathlib import Path
import re


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('response', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = json.loads(args.response.read_text(encoding='utf-8-sig'))
    output = result.get('output', result)
    if 'error' in output:
        raise ValueError(output['error'])
    artifacts = output.get('artifacts', [])
    if not artifacts:
        raise ValueError('Respuesta sin imágenes; comprobar que terminó COMPLETED')
    args.output.mkdir(parents=True, exist_ok=True)
    for item in artifacts:
        name = item['filename']
        if not re.fullmatch(r'[A-Za-z0-9_.-]+\.(png|jpg|webp)', name) or '..' in name:
            raise ValueError('Nombre de salida no admitido')
        data = base64.b64decode(item['base64'], validate=True)
        dest = args.output / name
        if dest.exists():
            raise FileExistsError('No se sobrescribe una imagen existente: ' + str(dest))
        dest.write_bytes(data)
        print(dest.resolve())


if __name__ == '__main__':
    main()
