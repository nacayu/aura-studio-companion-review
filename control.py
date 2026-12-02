"""Apply a validated scene to capabilities reported by the connected speaker."""
from dataclasses import asdict
from scenes import MODES, validate

async def apply_scene(speaker, scene):
    scene=validate(scene); warnings=[]
    target=MODES.get(scene.get('mode'),speaker.light.pattern)
    if target not in speaker.light.pattern_brightness:
        warnings.append('设备未报告该灯效，保留当前灯效'); target=speaker.light.pattern
    if target != speaker.light.pattern: await speaker.set_pattern(target)
    if 'color' in scene:
        color=speaker.light.colors.get(target,())
        if len(color)==4 and color[0]==0xc0:
            rgb=bytes.fromhex(scene['color'][1:]); desired=(0xc0,*rgb)
            if tuple(color)!=desired: await speaker.set_color(target,desired)
        else: warnings.append('当前灯效未报告自定义颜色支持，保留设备颜色')
    if 'brightness' in scene and scene['brightness']!=speaker.light.brightness: await speaker.set_brightness(scene['brightness'])
    if 'dynamics' in scene and scene['dynamics']!=speaker.light.dynamics: await speaker.set_dynamics(scene['dynamics'])
    if 'area' in scene and scene['area']!=speaker.light.element: await speaker.set_element(scene['area'])
    if 'enabled' in scene and scene['enabled']!=speaker.light.enabled: await speaker.set_switch(scene['enabled'])
    return {'confirmed':True,'lighting':asdict(speaker.light),'warnings':warnings}
