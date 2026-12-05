"""Install pinned ComfyUI into a NEW directory using the current Python environment."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
COMFY='989d93d0d968e704c589ce0146bb18c77f6b50cc'
GGUF='6ea2651e7df66d7585f6ffee804b20e92fb38b8a'

def run(*args): subprocess.run(list(map(str,args)),check=True)
def clone(url,target,commit):
    if target.exists(): raise FileExistsError(f'Refusing to overwrite an existing installation: {target}')
    run('git','clone','--filter=blob:none',url,target)
    run('git','-C',target,'checkout','--detach',commit)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--comfy',required=True);p.add_argument('--images-only',action='store_true');a=p.parse_args()
    target=Path(a.comfy).resolve()
    import torch
    if torch.version.cuda is None or tuple(map(int,torch.version.cuda.split('.')[:2]))<(13,0):
        raise RuntimeError('Use the supplied CUDA 13 image / PyTorch CUDA 13 environment for quantized H3 acceleration.')
    clone('https://github.com/Comfy-Org/ComfyUI.git',target,COMFY)
    # Keep the tested PyTorch CUDA build while satisfying ComfyUI requirements.
    constraint=target/'studio-constraints.txt'
    import importlib.metadata
    versions=[]
    for name in ('torch','torchvision','torchaudio'):
        try: versions.append(f'{name}=={importlib.metadata.version(name)}')
        except importlib.metadata.PackageNotFoundError: pass
    constraint.write_text('\n'.join(versions),encoding='utf-8')
    run(sys.executable,'-m','pip','install','-r',target/'requirements.txt','-c',constraint)
    if a.images_only:
        print('Pinned ComfyUI installed for Klein / Qwen. No video nodes or model weights downloaded.')
        return
    gguf=target/'custom_nodes/ComfyUI-GGUF'
    clone('https://github.com/city96/ComfyUI-GGUF.git',gguf,GGUF)
    run(sys.executable,'-m','pip','install','-r',gguf/'requirements.txt','requests')
    shutil.copy2(ROOT/'vendor/gguf-ops.py',gguf/'ops.py')
    shutil.copytree(ROOT/'vendor/RebelsAnimate2',target/'custom_nodes/RebelsAnimate2')
    print('Pinned installation complete. No model weights downloaded. See LEEME.txt.')

if __name__=='__main__': main()
