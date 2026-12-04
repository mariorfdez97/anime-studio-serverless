"""Local project preparation and submission to a user-selected ComfyUI server."""
import argparse
import copy
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

ROOT=Path(__file__).parent

def read(path): return json.loads(Path(path).read_text(encoding='utf-8'))
def write(path,data):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
def sha(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as handle:
        while chunk:=handle.read(8*1024*1024): digest.update(chunk)
    return digest.hexdigest()
def reference(value): return isinstance(value,list) and len(value)==2 and isinstance(value[0],str) and isinstance(value[1],int)

def expand_schema(info,inputs):
    schema={**info['input'].get('required',{}),**info['input'].get('optional',{})}
    for key in inputs:
        if '.' not in key: continue
        root,child=key.split('.',1)
        parent=schema.get(root)
        if parent and parent[0]=='COMFY_AUTOGROW_V3':
            spec=parent[1]['template']; template=spec['input']['required']
            if not child.startswith(spec['prefix']) or not child[len(spec['prefix']):].isdigit():
                raise ValueError(f'Invalid autogrow name: {key}')
            schema[key]=next(iter(template.values()))
    return schema

def validate(graph,info):
    errors=[]; visits={}
    def visit(key):
        if visits.get(key)==1: raise ValueError(f'Cycle at {key}')
        if visits.get(key)==2: return
        visits[key]=1
        for value in graph[key]['inputs'].values():
            if reference(value) and value[0] in graph: visit(value[0])
        visits[key]=2
    for key,node in graph.items():
        kind=node['class_type']
        if kind not in info: errors.append(f'{key}: unavailable node {kind}');continue
        inputs=node['inputs']; schema=expand_schema(info[kind],inputs)
        for name in info[kind]['input'].get('required',{}):
            if name not in inputs: errors.append(f'{key}: missing {name}')
        for name,value in inputs.items():
            if name not in schema: errors.append(f'{key}: unknown input {name}');continue
            if not reference(value): continue
            source,slot=value
            if source not in graph: errors.append(f'{key}: missing source {source}');continue
            source_kind=graph[source]['class_type']
            if source_kind not in info: continue
            outputs=info[source_kind]['output']
            if not 0<=slot<len(outputs): errors.append(f'{key}: invalid output slot');continue
            wanted=schema[name][0]
            if isinstance(wanted,str) and wanted not in ('*',outputs[slot]):
                errors.append(f'{key}.{name}: {outputs[slot]} -> {wanted}')
        visit(key)
    if not any(info.get(n['class_type'],{}).get('output_node') for n in graph.values()): errors.append('No output node')
    return errors

def check():
    info=read(ROOT.parent/'anime-local/object-info.json') if (ROOT.parent/'anime-local/object-info.json').exists() else read(ROOT/'schema.json')
    report=[]
    for stage in read(ROOT/'suite.json')['stages']:
        graph=read(ROOT/stage['api']); errors=validate(graph,info)
        report.append(dict(profile=stage['profile'],stage=stage['id'],nodes=len(graph),errors=errors))
    write(ROOT/'validacion.json',dict(schema='ComfyUI v0.45.0',gpu_generation_tested=False,workflows=report))
    print(f'{len(report)} API graphs; {sum(len(x["errors"]) for x in report)} structural errors')
    for row in report:
        for error in row['errors']: print(row['stage'],error)
    return any(x['errors'] for x in report)

def install(comfy,profile):
    comfy=Path(comfy).resolve()
    if not (comfy/'main.py').is_file(): raise ValueError('ComfyUI main.py not found')
    target=comfy/'user/default/workflows/Anime Studio'/profile;target.mkdir(parents=True,exist_ok=True)
    for path in (ROOT/'workflows'/profile).glob('*.json'):
        if not path.name.endswith('.api.json'): shutil.copy2(path,target/path.name)
    dest=comfy/'input/anime_studio';dest.mkdir(parents=True,exist_ok=True)
    for path in (ROOT/'assets').iterdir():
        if path.is_file() and path.suffix.lower() in ('.png','.jpg','.mp4','.wav'): shutil.copy2(path,dest/path.name)
    print('Workflows:',target,'Inputs:',dest)

def upload(server,path):
    boundary='Studio'+uuid.uuid4().hex
    mime=mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
    fields=(f'--{boundary}\r\nContent-Disposition: form-data; name="subfolder"\r\n\r\nanime_studio\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\nfalse\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{path.name}"\r\nContent-Type: {mime}\r\n\r\n').encode()
    body=fields+path.read_bytes()+f'\r\n--{boundary}--\r\n'.encode()
    req=urllib.request.Request(server+'/upload/image',data=body,headers={'Content-Type':'multipart/form-data; boundary='+boundary})
    with urllib.request.urlopen(req,timeout=120) as response: result=json.load(response)
    return '/'.join(filter(None,[result.get('subfolder'),result['name']]))

def execute(server,stage,profile,graph=None,asset_dir=None,output_dir=None):
    server=server.rstrip('/')
    if not server.startswith(('http://127.0.0.1:','http://localhost:','https://')):
        raise ValueError('Use an SSH loopback tunnel or HTTPS for the ComfyUI URL')
    entry=next(x for x in read(ROOT/'suite.json')['stages'] if x['id']==stage and x['profile']==profile)
    graph=copy.deepcopy(graph if graph is not None else read(ROOT/entry['api']))
    from loras import apply_character_loras
    graph=apply_character_loras(graph,stage,ROOT/'personaje-loras.json')
    assets=Path(asset_dir) if asset_dir is not None else ROOT/'assets'
    renders=Path(output_dir) if output_dir is not None else ROOT/'renders'
    if urllib.parse.urlparse(server).hostname=='api.runpod.ai':
        from serverless.client import execute as execute_serverless
        return execute_serverless(server,stage,profile,graph,assets,renders)
    with urllib.request.urlopen(server+'/object_info',timeout=30) as response: info=json.load(response)
    errors=validate(graph,info)
    if errors: raise ValueError('\n'.join(errors))
    choices=info.get('LoraLoaderModelOnly',{}).get('input',{}).get('required',{}).get('lora_name',[[]])[0]
    if isinstance(choices,list):
        for node in graph.values():
            if node['class_type']=='LoraLoaderModelOnly' and node['inputs']['lora_name'] not in choices:
                raise ValueError('LoRA no disponible en el servidor: '+node['inputs']['lora_name'])
    # Check every required asset before uploading any project data.
    needed={n['inputs'].get('image',n['inputs'].get('file')) for n in graph.values() if n['class_type'] in ('LoadImage','LoadVideo')}
    for name in needed:
        if not (assets/Path(name).name).is_file(): raise FileNotFoundError(f'Approve or prepare this reference first: {name}')
    names={name:upload(server,assets/Path(name).name) for name in sorted(needed)}
    for node in graph.values():
        field='image' if node['class_type']=='LoadImage' else 'file' if node['class_type']=='LoadVideo' else None
        if field: node['inputs'][field]=names[node['inputs'][field]]
    request=urllib.request.Request(server+'/prompt',data=json.dumps({'prompt':graph,'client_id':'anime-studio'}).encode(),headers={'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(request,timeout=60) as response: job=json.load(response)
    except urllib.error.HTTPError as error: raise RuntimeError(error.read().decode()) from error
    prompt_id=job['prompt_id']; print('Job',prompt_id,flush=True)
    deadline=time.monotonic()+3600
    while time.monotonic()<deadline:
        with urllib.request.urlopen(server+'/history/'+prompt_id,timeout=60) as response: result=json.load(response)
        if prompt_id in result:
            result=result[prompt_id];write(renders/prompt_id/'history.json',result)
            if result.get('status',{}).get('status_str')!='success':
                raise RuntimeError(f'Job did not succeed. See renders/{prompt_id}/history.json')
            artifacts=[]
            for output in result.get('outputs',{}).values():
                for collection in ('images','gifs','videos','audio'):
                    for item in output.get(collection,[]):
                        if item.get('type')!='output': continue
                        dest=renders/prompt_id/Path(item['filename']).name
                        params=urllib.parse.urlencode({k:item[k] for k in ('filename','subfolder','type') if k in item})
                        with urllib.request.urlopen(server+'/view?'+params,timeout=180) as source, dest.open('wb') as target: shutil.copyfileobj(source,target)
                        artifacts.append(str(dest))
            print(json.dumps(artifacts,ensure_ascii=False),flush=True)
            return artifacts
        time.sleep(3)
    raise TimeoutError(f'Job {prompt_id} is still running; it was not cancelled. Inspect ComfyUI before retrying.')

def approve(path,role):
    allowed={'escenario':'escenario_aprobado.png','composicion':'composicion_aprobada.png','plano':'plano_aprobado.mp4','inicio':'fotograma_inicial.png','final':'fotograma_final.png'}
    target=ROOT/'assets'/allowed[role];path=Path(path).resolve()
    if path.suffix.lower()!=target.suffix: raise ValueError('The approved asset must match the target PNG/MP4 format')
    if target.exists():
        old=ROOT/'approved-history'/f'{time.time_ns()}_{target.name}';old.parent.mkdir(exist_ok=True);shutil.copy2(target,old)
    shutil.copy2(path,target)
    journal=read(ROOT/'aprobaciones.json') if (ROOT/'aprobaciones.json').exists() else []
    journal.append(dict(role=role,file=target.name,sha256=sha(target),source=str(path)));write(ROOT/'aprobaciones.json',journal)
    print(target)

def download(comfy,packs,profile):
    import requests
    selected=set(packs.split(','));rows=read(ROOT/'modelos.json')
    chosen=[r for r in rows if r['pack'] in selected and not (profile=='nube24' and r['filename']=='minimax_h3_ref2va_pruned_int8_convrot.safetensors')]
    if 'h3' in selected and profile=='nube24': chosen.extend(r for r in rows if r['pack']=='h3_24')
    print('Selected model storage:',round(sum(r.get('size',0) or 0 for r in chosen)/1e9,1),'GB',flush=True)
    for row in chosen:
        if row['status']!='resolved': raise ValueError('Unresolved model '+row['filename'])
        path=Path(comfy)/'models'/row['folder']/row['filename'];path.parent.mkdir(parents=True,exist_ok=True)
        if os.environ.get('STUDIO_STORAGE')=='global':
            download_global(row,path,requests)
            continue
        if path.exists() and path.stat().st_size==row.get('size') and (not row.get('sha256') or sha(path)==row['sha256']):
            print('Already verified:',path.name,flush=True);continue
        part=path.with_suffix(path.suffix+'.part');offset=part.stat().st_size if part.exists() else 0
        headers={'Range':f'bytes={offset}-'} if offset else {}
        if token:=os.environ.get('HF_TOKEN'): headers['Authorization']='Bearer '+token
        with requests.get(row['url'],headers=headers,stream=True,timeout=(30,180)) as response:
            if response.status_code in (401,403): raise RuntimeError('Model access denied. Accept the publisher terms yourself and set HF_TOKEN on the worker: '+row['repo'])
            response.raise_for_status();append=offset>0 and response.status_code==206
            with part.open('ab' if append else 'wb') as output:
                for chunk in response.iter_content(8*1024*1024): output.write(chunk)
        if row.get('size') and part.stat().st_size!=row['size']: raise RuntimeError('Incomplete model '+path.name)
        if row.get('sha256') and sha(part)!=row['sha256']: raise RuntimeError('SHA256 mismatch '+path.name)
        os.replace(part,path);print('Downloaded:',path.name,flush=True)


def download_global(row,path,requests):
    # Object-backed storage has no atomic rename/locks. One worker writes a
    # complete file, hashes the incoming stream, then writes a completion marker.
    marker=path.with_name(path.name+'.studio-complete.json')
    expected={'size':row.get('size'),'sha256':row.get('sha256'),'url':row['url']}
    try:
        if path.is_file() and read(marker)==expected and path.stat().st_size==row.get('size'):
            print('Verified cache marker:',path.name,flush=True);return
    except (OSError,ValueError):pass
    marker.unlink(missing_ok=True)
    headers={}
    if token:=os.environ.get('HF_TOKEN'):headers['Authorization']='Bearer '+token
    digest=hashlib.sha256();size=0
    with requests.get(row['url'],headers=headers,stream=True,timeout=(30,180)) as response:
        if response.status_code in (401,403):raise RuntimeError('Model access denied: '+row['repo'])
        response.raise_for_status()
        with path.open('wb') as output:
            for chunk in response.iter_content(8*1024*1024):
                output.write(chunk);digest.update(chunk);size+=len(chunk)
    if row.get('size') and size!=row['size']:raise RuntimeError('Incomplete model '+path.name)
    if row.get('sha256') and digest.hexdigest()!=row['sha256']:raise RuntimeError('SHA256 mismatch '+path.name)
    # Written only after the data file is closed. No rename, hard links or chmod.
    write(marker,expected);print('Downloaded to Global Volume:',path.name,flush=True)

def prepare_video(path,ffmpeg):
    for fps in (16,24):
        target=ROOT/'assets'/f'actuacion_{fps}fps.mp4'
        subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-y','-i',str(path),'-vf',f'fps={fps}',
                        '-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',str(target)],check=True)
        print(target)

def montage(plan,output,ffmpeg):
    rows=read(plan);temp=ROOT/'renders/montaje';temp.mkdir(parents=True,exist_ok=True)
    if not rows: raise ValueError('The montage plan is empty')
    probe=str(Path(ffmpeg).with_name('ffprobe'+Path(ffmpeg).suffix)) if Path(ffmpeg).parent!=Path('.') else 'ffprobe'
    clips=[]
    for i,row in enumerate(rows):
        source=Path(row['file']).resolve()
        if not source.is_file(): raise FileNotFoundError(source)
        clip=temp/f'{i:04d}.mp4'
        command=[ffmpeg,'-hide_banner','-loglevel','error','-y','-i',str(source)]
        sound=json.loads(subprocess.check_output([probe,'-v','error','-select_streams','a','-show_entries','stream=index','-of','json',str(source)]))['streams']
        if not sound: command+=['-f','lavfi','-i','anullsrc=channel_layout=stereo:sample_rate=48000']
        if 'seconds' in row: command+=['-t',str(row['seconds'])]
        command+=['-vf','scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,fps=24',
                  '-map','0:v:0','-map','0:a:0' if sound else '1:a:0','-c:v','libx264','-pix_fmt','yuv420p',
                  '-c:a','aac','-ar','48000','-ac','2','-shortest',str(clip)]
        subprocess.run(command,check=True);clips.append(clip)
    listing=temp/'clips.txt';listing.write_text(''.join(f"file '{p.name}'\n" for p in clips),encoding='utf-8')
    # A relative list avoids FFmpeg treating '#' in sandbox/user paths as a URL fragment.
    subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-y','-f','concat','-safe','1','-i',listing.name,'-c','copy',str(Path(output).resolve())],cwd=temp,check=True)
    print('Montage saved with source audio; silent clips receive a silent audio track:',output)

def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('comprobar')
    p=sub.add_parser('instalar');p.add_argument('--comfy',required=True);p.add_argument('--perfil',choices=['nube24','nube48'],default='nube48')
    p=sub.add_parser('descargar');p.add_argument('--comfy',required=True);p.add_argument('--packs',required=True);p.add_argument('--perfil',choices=['nube24','nube48'],default='nube48')
    for command in ('ejecutar','expresiones'):
        p=sub.add_parser(command);p.add_argument('--servidor',required=True);p.add_argument('--perfil',choices=['nube24','nube48'],default='nube48')
        if command=='ejecutar': p.add_argument('--etapa',required=True)
    p=sub.add_parser('aprobar');p.add_argument('archivo');p.add_argument('--tipo',choices=['escenario','composicion','plano','inicio','final'],required=True)
    p=sub.add_parser('preparar-video');p.add_argument('archivo');p.add_argument('--ffmpeg',default='ffmpeg')
    p=sub.add_parser('montar');p.add_argument('plan');p.add_argument('salida');p.add_argument('--ffmpeg',default='ffmpeg')
    args=parser.parse_args()
    if args.command=='comprobar': raise SystemExit(1 if check() else 0)
    if args.command=='instalar': install(args.comfy,args.perfil)
    if args.command=='descargar': download(args.comfy,args.packs,args.perfil)
    if args.command=='aprobar': approve(args.archivo,args.tipo)
    if args.command=='preparar-video': prepare_video(args.archivo,args.ffmpeg)
    if args.command=='montar': montage(args.plan,args.salida,args.ffmpeg)
    if args.command=='ejecutar': execute(args.servidor,args.etapa,args.perfil)
    if args.command=='expresiones':
        from build import EXPRESSIONS
        for emotion,description in EXPRESSIONS.items():
            graph=read(ROOT/'workflows'/args.perfil/'02_expresion.api.json')
            for node in graph.values():
                if node['class_type']=='TextEncodeQwenImageEditPlus' and node['inputs']['prompt']:
                    node['inputs']['prompt']='Change ONLY the facial expression: '+description+' Keep the same identity, face proportions, hair, eye color, head angle, outfit, thin linework and background.'
                if node['class_type']=='SaveImage': node['inputs']['filename_prefix']='anime_studio/expresiones/'+emotion
            execute(args.servidor,'02_expresion',args.perfil,graph)

if __name__=='__main__': main()
