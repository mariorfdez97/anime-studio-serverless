"""Apply an explicitly registered, tested character LoRA to matching checkpoints only."""
import copy
import json
from pathlib import Path

CHARACTER_STAGES={'01_ficha','01B_quadview','02_expresion','05_composicion','05B_fotograma',
                  '06_video_referencias','07_actuacion_h3','07B_actuacion_wan','08_blockout','09_fotogramas'}

def apply_character_loras(graph,stage,path):
    graph=copy.deepcopy(graph);path=Path(path)
    if stage not in CHARACTER_STAGES or not path.exists(): return graph
    entries=json.loads(path.read_text(encoding='utf-8')).get('adapters',[])
    # Identify negative-conditioning ancestors so the trigger never enters negative prompts.
    negative=set()
    def visit(ref):
        if not isinstance(ref,list) or len(ref)!=2 or ref[0] not in graph or ref[0] in negative: return
        negative.add(ref[0])
        for v in graph[ref[0]]['inputs'].values(): visit(v)
    for node in graph.values():
        if 'negative' in node['inputs']: visit(node['inputs']['negative'])
    triggers=[]
    for entry in entries:
        if not entry.get('enabled'): continue
        if entry.get('validated') is not True: raise ValueError('La LoRA debe estar validada antes de activarla.')
        if stage not in entry.get('stages',[]): continue
        matched=False
        for key,node in list(graph.items()):
            if node['class_type'] not in ('UNETLoader','RebelsGGUFUnetLoaderMeta','UnetLoaderGGUF'): continue
            if node['inputs'].get('unet_name') not in entry.get('base_models',[]): continue
            matched=True
            strength=float(entry.get('strength',0.7))
            if not 0<=strength<=2: raise ValueError('Fuerza LoRA fuera del intervalo 0–2')
            new=str(max(map(int,graph))+1)
            # Insert AFTER the base loader, before existing speed/style adapters.
            for other in graph.values():
                for field,value in other['inputs'].items():
                    if value==[key,0]: other['inputs'][field]=[new,0]
            graph[new]={'class_type':'LoraLoaderModelOnly','inputs':{
                'model':[key,0],'lora_name':entry['file'],'strength_model':strength}}
            trigger=entry.get('trigger','').strip()
            if trigger and trigger not in triggers: triggers.append(trigger)
        if not matched: raise ValueError('La LoRA activada para esta etapa no está validada con su checkpoint exacto: '+entry['file'])
    if triggers:
        prefix=', '.join(triggers)+'. '
        for key,node in graph.items():
            if key in negative: continue
            field='prompt' if node['class_type'] in ('TextEncodeQwenImageEditPlus','MiniMaxH3ReferenceToVideo') else 'text' if node['class_type']=='CLIPTextEncode' else None
            if field and node['inputs'].get(field): node['inputs'][field]=prefix+node['inputs'][field]
    return graph
