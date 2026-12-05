"""Prepare private browser requests for the 48 GB cached-model workers; no API call."""
import argparse
import base64
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def prepare(model, face):
    spec = json.loads((ROOT / 'serverless/character-models.json').read_text(encoding='utf-8'))[model]
    graph = json.loads((ROOT / ('examples/' + model + '.api.json')).read_text(encoding='utf-8'))
    return {'input': {'stage': spec['stage'], 'profile': 'nube48', 'workflow': graph,
                      'assets': {'rostro_aprobado.png': base64.b64encode(Path(face).read_bytes()).decode('ascii')}},
            'policy': {'executionTimeout': 900_000, 'ttl': 7_200_000}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--face', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for model in ('klein', 'qwen'):
        dest = args.output / ('prueba-' + model + '.json')
        dest.write_text(json.dumps(prepare(model, args.face)), encoding='utf-8')
        print('PRIVATE, NOT SUBMITTED:', dest.resolve())


if __name__ == '__main__':
    main()
