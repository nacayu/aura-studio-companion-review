"""Validated, portable lighting scenes and local preference storage."""
import json
import math
import os
import re
import tempfile
from pathlib import Path

MODES = {'ocean': 16, 'aurora': 17, 'blossom': 18, 'sunrise': 19, 'fireplace': 20, 'solid': 21}
BUILTINS = {
    '雨夜蓝': {'mode': 'aurora', 'color': '#466fa8', 'brightness': 38, 'dynamics': 1},
    '暖金时刻': {'mode': 'fireplace', 'color': '#efaa68', 'brightness': 42, 'dynamics': 1},
    '深海律动': {'mode': 'ocean', 'color': '#408cbd', 'brightness': 55, 'dynamics': 2},
    '极光梦境': {'mode': 'aurora', 'color': '#9271cf', 'brightness': 52, 'dynamics': 2},
    '专注时刻': {'mode': 'solid', 'color': '#f4d5a1', 'brightness': 38, 'dynamics': 1},
}
AGENT_STATES = {'working':'雨夜蓝','waiting':'极光梦境','done':'暖金时刻','error':'深海律动'}

def data_dir():
    return Path(os.environ.get('LOCALAPPDATA') or Path.home() / '.local' / 'share') / 'AuraStudioCompanion'

def validate(scene):
    if not isinstance(scene, dict): raise ValueError('场景必须是对象')
    allowed = {'mode', 'color', 'brightness', 'dynamics', 'area', 'enabled'}
    if not scene or set(scene) - allowed: raise ValueError('场景包含不支持的字段')
    out = dict(scene)
    if 'mode' in out and out['mode'] not in MODES: raise ValueError('未知灯效')
    if 'color' in out:
        if not isinstance(out['color'], str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', out['color']): raise ValueError('颜色必须是 #RRGGBB')
        out['color'] = out['color'].lower()
    for name, low, high in [('brightness',0,100), ('dynamics',1,3), ('area',1,3)]:
        if name in out and (type(out[name]) is not int or not low <= out[name] <= high): raise ValueError(f'{name} 超出范围')
    if 'enabled' in out and type(out['enabled']) is not bool: raise ValueError('灯光开关无效')
    return out

def validate_work(work):
    if not isinstance(work, dict) or set(work) != {'name','steps'}: raise ValueError('作品格式无效')
    name=work['name']
    if not isinstance(name,str) or not name.strip() or len(name.strip())>40: raise ValueError('名称需为 1 至 40 个字符')
    steps=work['steps']
    if not isinstance(steps,list) or not 1 <= len(steps) <= 24: raise ValueError('作品需要 1 至 24 个场景')
    result=[]
    for step in steps:
        if not isinstance(step,dict) or set(step)!={'seconds','scene'}: raise ValueError('场景步骤格式无效')
        seconds=step['seconds']
        if isinstance(seconds,bool) or not isinstance(seconds,(int,float)) or not math.isfinite(seconds) or not 2 <= seconds <= 3600: raise ValueError('每个场景持续时间应为 2 至 3600 秒')
        result.append({'seconds':float(seconds),'scene':validate(step['scene'])})
    return {'name':name.strip(),'steps':result}

def load(path=None):
    path=Path(path or data_dir()/'lighting-scenes.json')
    if not path.exists(): return []
    try:
        payload=json.loads(path.read_text(encoding='utf-8'))
        if payload.get('version')!=1 or not isinstance(payload.get('works'),list): raise ValueError('格式无效')
        works=[validate_work(x) for x in payload['works']]
        if len(works)>100 or len({x['name'].casefold() for x in works})!=len(works): raise ValueError('作品重复或过多')
        return works
    except (ValueError,TypeError,KeyError,OSError,AttributeError) as exc:
        raise ValueError('无法读取场景文件；原文件未修改') from exc

def store(works,path=None):
    path=Path(path or data_dir()/'lighting-scenes.json')
    # Refuse to overwrite malformed existing data.
    load(path)
    works=[validate_work(x) for x in works]
    if len(works)>100 or len({x['name'].casefold() for x in works})!=len(works): raise ValueError('作品重复或过多')
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=path.parent,delete=False) as f:
            tmp=f.name; json.dump({'version':1,'works':works},f,ensure_ascii=False,indent=2)
        os.replace(tmp,path); tmp=None
    finally:
        if tmp and os.path.exists(tmp): os.unlink(tmp)

def suggest(text):
    """Offline keyword suggestion; it is not a language model."""
    if not isinstance(text,str): raise ValueError('灵感描述应为文字')
    text=text.lower()
    if any(x in text for x in ('海','蓝','雨','ocean','blue')): key='雨夜蓝'
    elif any(x in text for x in ('极光','紫','梦','aurora','purple')): key='极光梦境'
    elif any(x in text for x in ('律动','摇滚','电子','dance','rock')): key='深海律动'
    elif any(x in text for x in ('专注','阅读','工作','focus','read')): key='专注时刻'
    else: key='暖金时刻'
    scene=dict(BUILTINS[key])
    if any(x in text for x in ('暗','夜','柔','dim','night')): scene['brightness']=min(scene['brightness'],30); scene['dynamics']=1
    if any(x in text for x in ('亮一点','明亮','bright')): scene['brightness']=min(80,scene['brightness']+15)
    return key,scene

def load_preferences(path=None):
    path=Path(path or data_dir()/'studio-preferences.json')
    if not path.exists(): return {'version':1,'songs':{}}
    try:
        data=json.loads(path.read_text(encoding='utf-8'))
        if data.get('version')!=1 or not isinstance(data.get('songs'),dict): raise ValueError('格式无效')
        if len(data['songs'])>500 or any(not isinstance(k,str) or type(v) is not int or not 0<=v<=2 for k,v in data['songs'].items()): raise ValueError('歌曲偏好无效')
        return data
    except (ValueError,TypeError,AttributeError,OSError) as exc: raise ValueError('无法读取氛围偏好；原文件未修改') from exc

def remember_song(title,artist,style,path=None):
    if not isinstance(title,str) or not isinstance(artist,str) or not title or len(title)>300 or len(artist)>300 or type(style) is not int or style not in (0,1,2): raise ValueError('歌曲信息无效')
    path=Path(path or data_dir()/'studio-preferences.json'); data=load_preferences(path)
    key=(title+'\u0000'+artist).casefold(); data['songs'][key]=style
    if len(data['songs'])>500: raise ValueError('歌曲偏好已达到 500 条')
    path.parent.mkdir(parents=True,exist_ok=True); tmp=None
    try:
        with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=path.parent,delete=False) as f:
            tmp=f.name; json.dump(data,f,ensure_ascii=False,indent=2)
        os.replace(tmp,path); tmp=None
    finally:
        if tmp and os.path.exists(tmp): os.unlink(tmp)

def clear_song_preferences(path=None):
    path=Path(path or data_dir()/'studio-preferences.json')
    load_preferences(path)
    if path.exists(): path.unlink()
