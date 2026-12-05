"""Offline-only model provisioning: host HF cache + build-time auxiliary weights.

No Hugging Face client or network downloader is imported here. Missing cache is
an actionable error, never a paid fallback download. Cache mounts are read-only.
"""
import json
import os
from pathlib import Path, PurePosixPath
import re

ROOT = Path(__file__).resolve().parents[1]
MODEL_FIELDS = ('unet_name', 'clip_name', 'vae_name', 'lora_name', 'model_name')


def spec_for(model=None):
    model = model or os.environ.get('STUDIO_MODEL', 'klein')
    specs = json.loads((ROOT / 'serverless/character-models.json').read_text(encoding='utf-8'))
    if model not in specs:
        raise ValueError('STUDIO_MODEL debe ser klein o qwen')
    return specs[model]


def required_rows(graph, spec):
    rows = {r['filename']: r for r in spec['files']}
    selected = {}
    for node in graph.values():
        for field in MODEL_FIELDS:
            name = node.get('inputs', {}).get(field)
            if name is None:
                continue
            if not isinstance(name, str) or name not in rows:
                raise ValueError('Modelo fuera de este endpoint: ' + str(name))
            selected[name] = rows[name]
    if not selected:
        raise ValueError('El workflow no referencia modelos')
    return list(selected.values())


def cached_file(row, cache_root):
    repo = Path(cache_root) / ('models--' + row['repo'].replace('/', '--'))
    revision = row['revision']
    # Pin a known snapshot; never select the newest unrelated directory.
    if not re.fullmatch(r'[0-9a-f]{40}', revision):
        raise ValueError('Revisión de caché no fijada')
    path = repo / 'snapshots' / revision / Path(*PurePosixPath(row['path']).parts)
    if not path.is_file():
        raise FileNotFoundError(
            'Falta el modelo en la caché gestionada. Configura Cached model: '
            + row['repo'] + ':' + revision + '. Archivo esperado: ' + str(path)
            + '. No se descargará dentro del worker.')
    return path


def mount_models(graph, spec=None, cache_root=None, baked_root=None, link_root=None):
    spec = spec or spec_for()
    cache_root = cache_root or os.environ.get('STUDIO_HF_CACHE', '/runpod-volume/huggingface-cache/hub')
    baked_root = Path(baked_root or os.environ.get('STUDIO_BAKED_MODELS', '/opt/studio-models'))
    link_root = Path(link_root or os.environ.get('STUDIO_MODEL_LINKS', '/tmp/anime-studio/models'))
    sources = []
    # Validate everything before changing the local ComfyUI view.
    for row in required_rows(graph, spec):
        path = (cached_file(row, cache_root) if row['source'] == 'cache'
                else baked_root / row['folder'] / row['filename'])
        if not path.is_file() or path.stat().st_size != row['size']:
            raise RuntimeError('Archivo ausente o tamaño incorrecto: ' + str(path))
        # Auxiliary files were SHA256-verified at build time. Host cached files
        # are pinned to HF content-addressed snapshots; don't scan 20 GB per job.
        if path.is_symlink() and path.resolve().parent.name == 'blobs':
            if path.resolve().name != row['sha256']:
                raise RuntimeError('El blob de caché no coincide con SHA256: ' + row['filename'])
        sources.append((row, path))
    for row, path in sources:
        target = link_root / row['folder'] / row['filename']
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink():
            if target.resolve() == path.resolve():
                continue
            target.unlink()
        elif target.exists():
            raise RuntimeError('No se sobrescribe un archivo local: ' + str(target))
        target.symlink_to(path.resolve())
        print('MODEL_LOCAL', row['source'], row['filename'], flush=True)
    return link_root
