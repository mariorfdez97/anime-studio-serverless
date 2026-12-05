"""Own worker: approved workflow inventory, model cache, local ComfyUI, video results."""
import base64
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import studio
from serverless.cached_models import mount_models, spec_for

LOCK=threading.Lock()
MAX_INLINE=4_000_000

def check_input(data):
    if not isinstance(data,dict):raise ValueError('input debe ser un objeto')
    profile=data.get('profile','nube48')
    if profile!=os.environ.get('STUDIO_PROFILE','nube48'):raise ValueError('El perfil no coincide con el worker desplegado')
    stage=data.get('stage');manifest=studio.read(ROOT/'suite.json')
    if os.environ.get('STUDIO_STORAGE')=='cached' and stage!=spec_for()['stage']:
        raise ValueError('Este endpoint solo admite la etapa '+spec_for()['stage'])
    if not any(s['id']==stage and s['profile']==profile for s in manifest['stages']):raise ValueError('Etapa desconocida')
    graph=data.get('workflow')
    if not isinstance(graph,dict) or not 1<=len(graph)<=100:raise ValueError('workflow API vacío o demasiado grande')
    if os.environ.get('STUDIO_STORAGE')=='cached':
        from serverless.cached_models import required_rows
        required_rows(graph,spec_for())
        allowed={'UNETLoader','LoraLoaderModelOnly','CLIPLoader','VAELoader','LoadImage','VAEEncode',
                 'CLIPTextEncode','ConditioningZeroOut','ReferenceLatent','EmptyFlux2LatentImage',
                 'KSampler','VAEDecode','SaveImage','ModelSamplingAuraFlow','TextEncodeQwenImageEditPlus',
                 'FluxKontextMultiReferenceLatentMethod','EmptySD3LatentImage'}
        if any(n.get('class_type') not in allowed for n in graph.values()):
            raise ValueError('Solo nodos de imagen aprobados en esta prueba')
        for node in graph.values():
            values=node.get('inputs',{})
            if any(type(values.get(f,1)) is not int or not 1<=values.get(f,1)<=1024 for f in ('width','height')):
                raise ValueError('Prueba cached: dimensiones de hasta 1024 píxeles')
            if values.get('width',1)*values.get('height',1)>786432:
                raise ValueError('Prueba cached: máximo 1024x768 píxeles')
            if node.get('class_type')=='KSampler':
                limit=8 if os.environ.get('STUDIO_MODEL','klein')=='klein' else 28
                if type(values.get('steps')) is not int or not 1<=values['steps']<=limit:
                    raise ValueError('Demasiados pasos para esta prueba')
    info=studio.read(ROOT/'serverless/schema.json')
    for key,node in graph.items():
        if not isinstance(key,str) or not key.isdigit():raise ValueError('ID de nodo inválido')
        if node.get('class_type') not in info:raise ValueError('Nodo fuera del inventario de la suite')
        values=node.get('inputs',{})
        for field in ('width','height'):
            if field in values and (type(values[field]) is not int or not 16<=values[field]<=1536):raise ValueError('Resolución fuera del límite de prueba')
        for field,upper in [('steps',40),('length',181),('batch_size',1)]:
            if field in values and (type(values[field]) is not int or not 1<=values[field]<=upper):raise ValueError(field+' fuera del límite de prueba')
    errors=studio.validate(graph,info)
    if errors:raise ValueError('\n'.join(errors))
    needed=set()
    for node in graph.values():
        field='image' if node['class_type']=='LoadImage' else 'file' if node['class_type']=='LoadVideo' else None
        if field:needed.add(Path(node['inputs'][field]).name)
    encoded=data.get('assets',{})
    if not isinstance(encoded,dict) or set(encoded)!=needed:raise ValueError('Enviar exactamente las referencias requeridas por el workflow')
    if any(not isinstance(v,str) for v in encoded.values()) or sum(map(len,encoded.values()))>8_000_000:raise ValueError('Referencias demasiado grandes')
    decoded={}
    for name,value in encoded.items():
        if not re.fullmatch(r'[A-Za-z0-9_.-]+\.(png|jpg|jpeg|mp4)',name) or '..' in name:raise ValueError('Nombre de referencia inválido')
        decoded[name]=base64.b64decode(value,validate=True)
    return profile,stage,graph,decoded

class Engine:
    def __init__(self):self.process=None;self.packs=set();self.server='http://127.0.0.1:8188'
    def prepare(self,graph,profile):
        if os.environ.get('STUDIO_STORAGE')=='cached':
            cache_models=mount_models(graph)
            self.start(profile,cache_models,sorted({r['folder'] for r in spec_for()['files']}))
            return
        cache=Path(os.environ.get('STUDIO_CACHE','/runpod-volume/anime-studio'))
        if not Path('/runpod-volume').is_dir() and not os.environ.get('STUDIO_ALLOW_EPHEMERAL'):
            raise RuntimeError('Monta almacenamiento persistente en /runpod-volume; no descargar 50+ GB en cada arranque.')
        catalog=studio.read(ROOT/'modelos.json');names={r['filename']:r['pack'] for r in catalog}
        packs=set()
        for node in graph.values():
            for field in ('unet_name','clip_name','vae_name','lora_name','model_name','name'):
                value=node['inputs'].get(field)
                if isinstance(value,str) and value in names:packs.add(names[value])
        packs={'h3' if p=='h3_24' else p for p in packs}
        missing=packs-self.packs
        if missing:
            # One worker / serialized requests. Verify downloads once per process, cache across cold starts.
            studio.download(cache,','.join(sorted(missing)),profile);self.packs.update(missing)
        self.start(profile,cache/'models',sorted({r['folder'] for r in catalog}))

    def start(self,profile,model_root,folders):
        if self.process is None or self.process.poll() is not None:
            comfy=Path(os.environ.get('COMFY_ROOT','/opt/ComfyUI'))
            config=Path(tempfile.gettempdir())/'anime-model-paths.yaml'
            # JSON is a valid YAML document. Avoid shell/YAML interpolation.
            config.write_text(json.dumps({'anime_studio':{'base_path':str(model_root),'is_default':True,**{f:f for f in folders}}}),encoding='utf-8')
            cmd=[sys.executable,str(comfy/'main.py'),'--listen','127.0.0.1','--port','8188','--reserve-vram','2','--extra-model-paths-config',str(config)]
            if profile=='nube24':cmd.append('--lowvram')
            self.process=subprocess.Popen(cmd,cwd=comfy)
            deadline=time.monotonic()+180
            while time.monotonic()<deadline:
                if self.process.poll() is not None:raise RuntimeError('ComfyUI terminó durante el arranque; revisar logs')
                try:
                    with urllib.request.urlopen(self.server+'/system_stats',timeout=2):return
                except OSError:time.sleep(1)
            raise TimeoutError('ComfyUI no respondió durante el arranque')
    def run(self,stage,profile,graph,assets,outputs):
        try:return studio.execute(self.server,stage,profile,graph,asset_dir=assets,output_dir=outputs)
        except Exception:
            # Do not let an uncertain ComfyUI job continue into the next request.
            if self.process is not None:
                self.process.terminate()
                try:self.process.wait(timeout=10)
                except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
                self.process=None
            raise

ENGINE=Engine()

def process_job(job,engine=None):
    profile,stage,graph,assets=check_input(job.get('input'))
    engine=engine or ENGINE
    with LOCK,tempfile.TemporaryDirectory(prefix='anime-job-') as temp:
        temp=Path(temp);inputs=temp/'assets';inputs.mkdir()
        for name,raw in assets.items():(inputs/name).write_bytes(raw)
        engine.prepare(graph,profile)
        files=[Path(p) for p in engine.run(stage,profile,graph,inputs,temp/'renders')]
        total=sum(p.stat().st_size for p in files)
        artifacts=[];bucket=os.environ.get('S3_BUCKET')
        if bucket:
            import boto3
            client=boto3.client('s3',endpoint_url=os.environ.get('S3_ENDPOINT_URL') or None)
            for path in files:
                key='anime-studio/'+uuid.uuid4().hex+'/'+path.name
                client.upload_file(str(path),bucket,key,ExtraArgs={'ContentType':mimetypes.guess_type(path.name)[0] or 'application/octet-stream'})
                artifacts.append({'filename':path.name,'url':client.generate_presigned_url('get_object',Params={'Bucket':bucket,'Key':key},ExpiresIn=3600)})
        elif total<=MAX_INLINE:
            artifacts=[{'filename':p.name,'base64':base64.b64encode(p.read_bytes()).decode('ascii')} for p in files]
        else:
            if os.environ.get('STUDIO_STORAGE')=='cached':
                raise RuntimeError('Resultado mayor de 4 MB sin almacenamiento de salidas. No se conserva tras apagar el worker; configura S3 para resultados mayores.')
            # Preserve a paid result instead of losing it when the inline response is too large.
            dest=Path(os.environ.get('STUDIO_CACHE','/runpod-volume/anime-studio'))/'resultados'/uuid.uuid4().hex;dest.mkdir(parents=True)
            for p in files:shutil.copyfile(p,dest/p.name)
            return {'error':'Resultado mayor de 4 MB: configura S3_BUCKET para entrega por URL. Se conserva en '+str(dest)}
        return {'stage':stage,'profile':profile,'artifacts':artifacts}

def handler(job):return process_job(job)

if __name__=='__main__':
    import runpod
    runpod.serverless.start({'handler':handler,'concurrency_modifier':lambda current:1})
