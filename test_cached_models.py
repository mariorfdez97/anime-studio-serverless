import base64
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from serverless.cached_models import cached_file, mount_models, required_rows, spec_for
from serverless.handler import Engine, check_input, process_job
from serverless.prepare_characters import prepare
import studio

ROOT = Path(__file__).parent


class CachedModelsTests(unittest.TestCase):
    def test_examples_are_valid_and_all_dependencies_are_provisioned(self):
        info = studio.read(ROOT / 'serverless/schema.json')
        for model in ('klein', 'qwen'):
            spec = spec_for(model)
            graph = studio.read(ROOT / ('examples/' + model + '.api.json'))
            self.assertEqual(studio.validate(graph, info), [])
            rows = required_rows(graph, spec)
            self.assertEqual({r['filename'] for r in rows}, {r['filename'] for r in spec['files']})
            self.assertEqual(sum(r['source'] == 'cache' for r in rows), 1)
            with tempfile.TemporaryDirectory() as folder:
                face = Path(folder) / 'face.png'
                face.write_bytes(b'private-face')
                with patch.dict(os.environ, {'STUDIO_STORAGE': 'cached', 'STUDIO_MODEL': model, 'STUDIO_PROFILE': 'nube48'}):
                    payload = prepare(model, face)
                    check_input(payload['input'])
                    self.assertEqual(payload['policy']['executionTimeout'], 900000)

    def test_exact_pinned_snapshot_and_missing_cache_fail_closed(self):
        row = spec_for('klein')['files'][0]
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder) / ('models--' + row['repo'].replace('/', '--'))
            wrong = repo / 'snapshots' / ('f' * 40) / row['path']
            wrong.parent.mkdir(parents=True)
            wrong.write_bytes(b'wrong-revision')
            with self.assertRaisesRegex(FileNotFoundError, 'No se descargará'):
                cached_file(row, folder)
            correct = repo / 'snapshots' / row['revision'] / row['path']
            correct.parent.mkdir(parents=True)
            correct.write_bytes(b'model')
            self.assertEqual(cached_file(row, folder), correct)

    def test_missing_or_truncated_cache_never_starts_comfy_or_downloads(self):
        graph = studio.read(ROOT / 'examples/klein.api.json')
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, {'STUDIO_STORAGE': 'cached', 'STUDIO_MODEL': 'klein', 'STUDIO_HF_CACHE': folder}):
                with patch('studio.download', side_effect=AssertionError('paid download')), patch.object(Engine, 'start') as start:
                    with self.assertRaises(FileNotFoundError):
                        Engine().prepare(graph, 'nube48')
                    start.assert_not_called()
            row = spec_for('klein')['files'][0]
            path = Path(folder) / ('models--' + row['repo'].replace('/', '--')) / 'snapshots' / row['revision'] / row['path']
            path.parent.mkdir(parents=True)
            path.write_bytes(b'truncated')
            with self.assertRaisesRegex(RuntimeError, 'tamaño incorrecto'):
                mount_models(graph, spec_for('klein'), folder, folder, Path(folder) / 'links')

    def test_reject_cross_model_and_video_before_any_execution(self):
        graph = studio.read(ROOT / 'examples/klein.api.json')
        with tempfile.TemporaryDirectory() as folder:
            face = Path(folder) / 'face.png'
            face.write_bytes(b'face')
            payload = prepare('klein', face)['input']
            with patch.dict(os.environ, {'STUDIO_STORAGE': 'cached', 'STUDIO_MODEL': 'klein', 'STUDIO_PROFILE': 'nube48'}):
                bad = copy.deepcopy(payload)
                bad['workflow']['1']['inputs']['unet_name'] = 'another.safetensors'
                with self.assertRaisesRegex(ValueError, 'fuera'):
                    check_input(bad)
                bad = copy.deepcopy(payload)
                bad['stage'] = '07_actuacion_h3'
                with self.assertRaisesRegex(ValueError, 'solo admite'):
                    check_input(bad)
                bad = copy.deepcopy(payload)
                bad['workflow']['99'] = {'class_type': 'SaveVideo', 'inputs': {}}
                with self.assertRaisesRegex(ValueError, 'Solo nodos'):
                    check_input(bad)
                bad = copy.deepcopy(payload)
                bad['workflow']['12']['inputs']['steps'] = 40
                with self.assertRaisesRegex(ValueError, 'Demasiados pasos'):
                    check_input(bad)
                bad = copy.deepcopy(payload)
                bad['workflow']['11']['inputs']['width'] = 1536
                with self.assertRaisesRegex(ValueError, '1024'):
                    check_input(bad)

    def test_delivery_inline_uses_no_persistent_storage(self):
        class FakeEngine:
            def prepare(self, graph, profile): pass
            def run(self, stage, profile, graph, assets, outputs):
                outputs.mkdir()
                dest = outputs / 'result.png'
                dest.write_bytes(b'image-output')
                return [dest]
        with tempfile.TemporaryDirectory() as folder:
            face = Path(folder) / 'face.png'
            face.write_bytes(b'face')
            with patch.dict(os.environ, {'STUDIO_STORAGE': 'cached', 'STUDIO_MODEL': 'klein', 'STUDIO_PROFILE': 'nube48', 'S3_BUCKET': ''}):
                result = process_job(prepare('klein', face), FakeEngine())
                self.assertEqual(base64.b64decode(result['artifacts'][0]['base64']), b'image-output')

    @unittest.skipIf(os.name == 'nt', 'Linux container symlink integration runs in GitHub CI')
    def test_read_only_cache_links_and_warm_reuse(self):
        row = dict(spec_for('klein')['files'][0], size=5)
        spec = {'files': [row]}
        graph = {'1': {'inputs': {'unet_name': row['filename']}}}
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            source = base / ('models--' + row['repo'].replace('/', '--')) / 'snapshots' / row['revision'] / row['path']
            source.parent.mkdir(parents=True)
            source.write_bytes(b'model')
            source.chmod(0o444)
            for _ in range(2):
                links = mount_models(graph, spec, base, base / 'baked', base / 'links')
                self.assertEqual((links / row['folder'] / row['filename']).read_bytes(), b'model')
            self.assertEqual(source.read_bytes(), b'model')


if __name__ == '__main__':
    unittest.main()
