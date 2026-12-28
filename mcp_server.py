"""Local stdio MCP server for user-directed Aura Studio 5 control.

The server opens a short BLE session per tool call. Disconnect the desktop
controller first if it owns the speaker's control connection.
"""
import asyncio
import math
from dataclasses import asdict
from typing import Literal
from mcp.server.fastmcp import FastMCP
from transport import AuraSession
from presets import RECOMMENDED
import bridge
import scenes
from control import apply_scene
from volume import ComputerVolume

mcp = FastMCP('Aura Studio Companion')
lock = asyncio.Lock()
MODES = {'ocean':16, 'aurora':17, 'blossom':18, 'sunrise':19, 'fireplace':20, 'solid':21}

DESKTOP_NOT_CONNECTED='请先在桌面应用连接音响'

async def bridge_or_none(action,payload=None):
    """Desktop result, or None when no desktop session can serve it.

    A desktop app that is open but not connected must not block the
    direct BLE path: nothing was executed, so falling back is safe.
    """
    try:
        return await asyncio.to_thread(bridge.call,action,payload)
    except RuntimeError as exc:
        if str(exc)==DESKTOP_NOT_CONNECTED:
            return None
        raise

async def with_speaker(operation):
    async with lock:
        speaker=AuraSession()
        try:
            await speaker.connect()
            return await operation(speaker)
        finally:
            await speaker.close()

@mcp.tool()
async def speaker_status() -> dict:
    """Read lighting, seven-band EQ and auto-standby from the connected speaker."""
    shared=await bridge_or_none('remote_status')
    if shared is not None: return shared
    async def run(speaker):
        warnings=[]; equalizer=[]; standby=None
        try:
            bands=await speaker.read_equalizer()
            equalizer=[{'frequency_hz':v[0],'gain_db':v[1]} for v in bands]
        except Exception as exc:
            warnings.append('均衡器读取失败：'+str(exc))
        try:
            standby,_=await speaker.read_standby()
        except Exception as exc:
            warnings.append('自动待机读取失败：'+str(exc))
        return {'model':'Aura Studio 5','lighting':asdict(speaker.light),
                'equalizer':equalizer,'auto_standby_seconds':standby,
                'warnings':warnings}
    return await with_speaker(run)

@mcp.tool()
async def set_lighting(enabled: bool | None = None, mode: Literal['ocean','aurora','blossom','sunrise','fireplace','solid'] | None = None,
                       brightness: int | None = None, color_hex: str | None = None,
                       dynamics: Literal[1,2,3] | None = None, area: Literal[1,2,3] | None = None) -> dict:
    """Set requested lighting fields. Brightness 0-100; RGB color is #RRGGBB; dynamics are low/medium/high; area is all/core/projection. Omit fields to keep them."""
    if all(v is None for v in (enabled,mode,brightness,color_hex,dynamics,area)):
        raise ValueError('Provide at least one lighting field.')
    scene={}
    if enabled is not None: scene['enabled']=enabled
    if mode is not None: scene['mode']=mode
    if brightness is not None: scene['brightness']=brightness
    if color_hex is not None: scene['color']=color_hex
    if dynamics is not None: scene['dynamics']=dynamics
    if area is not None: scene['area']=area
    scene=scenes.validate(scene)
    rgb=tuple(bytes.fromhex(scene['color'][1:])) if 'color' in scene else None
    shared=await bridge_or_none('scene',scene)
    if shared is not None: return shared
    async def run(speaker):
        target=MODES[mode] if mode is not None else speaker.light.pattern
        if target not in speaker.light.pattern_brightness:
            raise ValueError('The speaker did not report this lighting mode.')
        color=speaker.light.colors.get(target,())
        if rgb is not None and (len(color)!=4 or color[0]!=0xc0):
            raise ValueError('The speaker did not report custom RGB support for this mode.')
        if mode is not None and target!=speaker.light.pattern: await speaker.set_pattern(target)
        if rgb is not None: await speaker.set_color(target,(0xc0,*rgb))
        if brightness is not None: await speaker.set_brightness(brightness)
        if dynamics is not None: await speaker.set_dynamics(dynamics)
        if area is not None: await speaker.set_element(area)
        if enabled is not None: await speaker.set_switch(enabled)
        return {'confirmed':True,'lighting':asdict(speaker.light)}
    return await with_speaker(run)

@mcp.tool()
async def computer_volume_status() -> dict:
    """Read the Windows computer-output volume for the Aura Studio 5 endpoint. This is not speaker hardware volume and does not affect phone Bluetooth playback."""
    state=await asyncio.to_thread(ComputerVolume().read)
    return {'device_name':state.device_name,'percent':state.percent,'muted':state.muted,
            'scope':'windows_computer_output'}

@mcp.tool()
async def set_computer_volume(percent: int | None = None, muted: bool | None = None) -> dict:
    """Set Windows computer-output volume (0-100) and/or mute for the Aura Studio 5 endpoint, with read-back. Does not affect phone Bluetooth playback."""
    if percent is None and muted is None:
        raise ValueError('Provide percent, muted, or both.')
    if percent is not None and (type(percent) is not int or not 0 <= percent <= 100):
        raise ValueError('percent must be an integer 0-100')
    if muted is not None and type(muted) is not bool:
        raise ValueError('muted must be a boolean')
    def run():
        controller=ComputerVolume()
        state=controller.read()
        if percent is not None:
            state=controller.set_percent(percent)
        if muted is not None:
            state=controller.set_muted(muted)
        return state
    state=await asyncio.to_thread(run)
    return {'confirmed':True,'device_name':state.device_name,'percent':state.percent,
            'muted':state.muted,'scope':'windows_computer_output'}

@mcp.tool()
async def set_equalizer(gains_db: list[float]) -> dict:
    """Set seven EQ gains in frequency order (125 Hz through 8 kHz), each from -6 to +6 dB. This writes the speaker's custom EQ."""
    if not isinstance(gains_db,(list,tuple)) or len(gains_db)!=7 or any(
            isinstance(v,bool) or not isinstance(v,(int,float))
            or not math.isfinite(v) or not -6 <= v <= 6 for v in gains_db):
        raise ValueError('Provide exactly seven gains between -6 and +6 dB.')
    shared=await bridge_or_none('equalizer',list(gains_db))
    if shared is not None: return shared
    async def run(speaker):
        await speaker.read_equalizer()
        bands=await speaker.set_equalizer(gains_db)
        return {'confirmed':True,'bands':[{'frequency_hz':b[0],'gain_db':b[1]} for b in bands]}
    return await with_speaker(run)

@mcp.tool()
async def apply_equalizer_preset(name: Literal['balanced','pop','rock','vocal','relaxed','bass']) -> dict:
    """Apply a suggested local EQ curve; these are custom suggestions, not official manufacturer presets."""
    presets_map={'balanced':'均衡','pop':'流行','rock':'摇滚','vocal':'人声','relaxed':'轻音乐','bass':'低频增强'}
    if name not in presets_map: raise ValueError('Unknown equalizer preset')
    key=presets_map[name]
    return await set_equalizer(list(RECOMMENDED[key]))

@mcp.tool()
async def set_auto_standby(minutes: Literal[0,10,60,120,240]) -> dict:
    """Set auto-standby after 10/60/120/240 minutes; 0 means never."""
    if type(minutes) is not int or minutes not in (0,10,60,120,240): raise ValueError('Unsupported standby time')
    shared=await bridge_or_none('standby',minutes*60)
    if shared is not None: return shared
    async def run(speaker):
        setting,_=await speaker.set_standby(minutes*60)
        return {'confirmed':True,'auto_standby_seconds':setting}
    return await with_speaker(run)

@mcp.tool()
async def save_lighting_work(name: str, steps: list[dict]) -> dict:
    """Save a named lighting work locally. Each step has seconds (2-3600) and scene fields mode, color (#RRGGBB), brightness, dynamics, area, enabled. No existing name is overwritten."""
    work=scenes.validate_work({'name':name,'steps':steps}); works=scenes.load()
    if any(w['name'].casefold()==work['name'].casefold() for w in works): raise ValueError('A work with that name already exists')
    scenes.store(works+[work])
    return {'saved':True,'work':work,'note':'Use Refresh Works in the desktop app to update the list. Device capability is checked when applied.'}

@mcp.tool()
async def list_lighting_works() -> dict:
    """List saved local lighting works and built-in scene suggestions."""
    return {'works':scenes.load(),'builtins':scenes.BUILTINS}

@mcp.tool()
async def play_lighting_work(name: str) -> dict:
    """Start a locally saved lighting work in the connected desktop app. Requires app open and connected; playback is asynchronous."""
    if not isinstance(name,str): raise ValueError('Lighting work not found')
    work=next((w for w in scenes.load() if w['name'].casefold()==name.strip().casefold()),None)
    if not work: raise ValueError('Lighting work not found')
    result=await asyncio.to_thread(bridge.call,'play_work',work)
    if result is None: raise RuntimeError('Open the desktop app and connect the speaker first')
    return result

@mcp.tool()
async def show_agent_status(status: Literal['working','waiting','done','error']) -> dict:
    """Set a lighting scene for an explicitly supplied agent status. This does not automatically observe Codex tasks."""
    if not isinstance(status,str) or status not in scenes.AGENT_STATES: raise ValueError('Unknown agent status')
    scene={**scenes.BUILTINS[scenes.AGENT_STATES[status]],'enabled':True}
    shared=await bridge_or_none('scene',scene)
    if shared is not None: return {'status':status,**shared}
    async def run(speaker): return {'status':status,**await apply_scene(speaker,scene)}
    return await with_speaker(run)

@mcp.tool()
async def studio_status() -> dict:
    """Read desktop music/screen mode status and current media metadata if music mode is running."""
    result=await asyncio.to_thread(bridge.call,'studio_state')
    if result is None: raise RuntimeError('Open the desktop app first')
    return result

@mcp.tool()
async def set_automatic_mode(mode: Literal['music','screen','stop']) -> dict:
    """Start or stop desktop automatic mode at the user's explicit request. Music uses the source selected in the app (system output or microphone); screen reads primary display. Both run locally and need app open and speaker connected."""
    actions={'music':'music_start','screen':'screen_start','stop':'automatic_stop'}
    if not isinstance(mode,str) or mode not in actions: raise ValueError('Unknown automatic mode')
    result=await asyncio.to_thread(bridge.call,actions[mode])
    if result is None: raise RuntimeError('Open the desktop app first')
    return result

if __name__ == '__main__':
    mcp.run(transport='stdio')
