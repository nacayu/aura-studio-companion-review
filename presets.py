"""Local equalizer presets. Built-ins are suggestions, not manufacturer presets."""
import json
import math
import os
from pathlib import Path
import tempfile

RECOMMENDED = {
    '均衡': (0, 0, 0, 0, 0, 0, 0),
    '流行': (2, 1.5, 0, -0.5, 0.5, 1.5, 2),
    '摇滚': (3, 2, -1, 0, 1.5, 2.5, 2),
    '人声': (-2, -1, 0, 2, 3, 1, -0.5),
    '轻音乐': (-1, 0, 0.5, 1, 0.5, -0.5, -1),
    '低频增强': (4, 3, 1, 0, 0, 0, 0),
}

def default_path():
    root = Path(os.environ.get('LOCALAPPDATA') or (Path.home() / '.local' / 'share'))
    return root / 'AuraStudioCompanion' / 'equalizer-presets.json'

def validate(name, gains):
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 40:
        raise ValueError('配置名称应为 1 至 40 个字符')
    if not isinstance(gains, (list, tuple)) or len(gains) != 7:
        raise ValueError('配置必须包含七个频段')
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not -6 <= v <= 6 for v in gains):
        raise ValueError('配置增益应为 -6 至 +6 dB')
    return name.strip(), [float(v) for v in gains]

def load(path=None):
    path = Path(path or default_path())
    if not path.exists(): return []
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if data.get('version') != 1 or not isinstance(data.get('presets'), list):
            raise ValueError('格式不受支持')
        result=[]; seen=set()
        for item in data['presets']:
            name,gains=validate(item['name'], item['gains'])
            if name.casefold() in seen: raise ValueError('配置名称重复')
            seen.add(name.casefold()); result.append({'name':name,'gains':gains})
        return result
    except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
        raise ValueError('无法读取本地 EQ 配置；原文件未修改') from exc

def save_new(name, gains, path=None):
    path = Path(path or default_path())
    name,gains=validate(name,gains)
    items=load(path)
    if any(item['name'].casefold()==name.casefold() for item in items):
        raise ValueError('已有同名配置，请换一个名称')
    if len(items) >= 100: raise ValueError('本地配置已达 100 个')
    items.append({'name':name,'gains':gains})
    _write(path,items)
    return items

def delete(name, path=None):
    path=Path(path or default_path())
    items=load(path)
    remaining=[item for item in items if item['name']!=name]
    if len(remaining)==len(items): raise ValueError('找不到该配置')
    _write(path,remaining)
    return remaining

def _write(path, items):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp_name=None
    try:
        with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=path.parent,delete=False) as temp:
            temp_name=temp.name
            json.dump({'version':1,'presets':items},temp,ensure_ascii=False,indent=2)
            temp.write('\n')
        os.replace(temp_name,path)
        temp_name=None
    finally:
        if temp_name:
            try: os.unlink(temp_name)
            except OSError: pass
