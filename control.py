"""Apply a validated scene to capabilities reported by the connected speaker."""
from dataclasses import asdict
from scenes import MODES, validate

async def apply_scene(speaker, scene):
    scene=validate(scene); warnings=[]
    if speaker is None or getattr(speaker,'light',None) is None:
        raise RuntimeError('音响未连接')
    target=MODES.get(scene.get('mode'),speaker.light.pattern)
    if target not in speaker.light.pattern_brightness:
        warnings.append('设备未报告该灯效，保留当前灯效'); target=speaker.light.pattern
    applied=[]
    try:
        if target != speaker.light.pattern:
            await speaker.set_pattern(target); applied.append('灯效')
        if 'color' in scene:
            color=speaker.light.colors.get(target,())
            if len(color)==4 and color[0]==0xc0:
                rgb=bytes.fromhex(scene['color'][1:]); desired=(0xc0,*rgb)
                if tuple(color)!=desired:
                    await speaker.set_color(target,desired); applied.append('颜色')
            else: warnings.append('当前灯效未报告自定义颜色支持，保留设备颜色')
        if 'brightness' in scene and scene['brightness']!=speaker.light.brightness:
            await speaker.set_brightness(scene['brightness']); applied.append('亮度')
        if 'dynamics' in scene and scene['dynamics']!=speaker.light.dynamics:
            await speaker.set_dynamics(scene['dynamics']); applied.append('动态强度')
        if 'area' in scene and scene['area']!=speaker.light.element:
            await speaker.set_element(scene['area']); applied.append('灯光区域')
        if 'enabled' in scene and scene['enabled']!=speaker.light.enabled:
            await speaker.set_switch(scene['enabled']); applied.append('灯光开关')
    except Exception as exc:
        if applied:
            raise RuntimeError(
                '场景只应用了一部分（已完成：'+'、'.join(applied)+'）：'+str(exc)) from exc
        raise
    return {'confirmed':True,'lighting':asdict(speaker.light),'warnings':warnings}
