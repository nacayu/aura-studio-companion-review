"""Opt-in Windows output analysis. Samples never leave memory."""
import asyncio
from collections import deque
import threading
import time

def features(samples, sample_rate=16000):
    import numpy as np
    if sample_rate<=0: raise ValueError('采样率无效')
    data=np.nan_to_num(np.asarray(samples,dtype='float32'))
    if data.ndim==2: data=data.mean(axis=1)
    if data.ndim!=1: data=data.reshape(-1)
    if data.size<32: return {'level':0.0,'bass':0.0,'high':0.0}
    rms=float(np.sqrt(np.mean(data*data)))
    spectrum=np.abs(np.fft.rfft(data*np.hanning(data.size)))
    freq=np.fft.rfftfreq(data.size,1/sample_rate)
    total=float(spectrum.sum())+1e-9
    return {'level':min(1.0,rms*5), 'bass':float(spectrum[freq<250].sum()/total),
            'high':float(spectrum[(freq>=2000)&(freq<8000)].sum()/total)}

def estimate_bpm(levels, interval=.1):
    """Coarse onset autocorrelation; returns None for silence/low confidence."""
    import numpy as np
    if interval<=0 or len(levels)<80: return None
    values=np.nan_to_num(np.asarray(levels,dtype='float32'))
    onset=np.maximum(0,np.diff(values))
    if float(np.max(onset))<.025: return None
    best=None
    for lag in range(max(1,round(60/(200*interval))),round(60/(60*interval))+1):
        a=onset[:-lag]; b=onset[lag:]
        norm=float(np.linalg.norm(a)*np.linalg.norm(b))
        score=float(np.dot(a,b)/norm) if norm>1e-8 else 0
        if best is None or score>best[0]+.01: best=(score,lag)
    return round(60/(best[1]*interval)) if best and best[0]>=.35 else None

class AudioMonitor:
    def __init__(self, on_features, on_error, source='output'):
        if source not in ('output','microphone'): raise ValueError('未知声音来源')
        self.on_features=on_features; self.on_error=on_error; self.source=source; self.stop_event=threading.Event(); self.thread=None

    def start(self):
        if self.thread and self.thread.is_alive() and not self.stop_event.is_set(): return
        # Each run owns its stop event: clearing a shared event on restart
        # would revive a previous thread that had not exited yet.
        self.stop_event=threading.Event()
        self.thread=threading.Thread(target=self.run,args=(self.stop_event,),daemon=True,name='aura-audio'); self.thread.start()

    def stop(self):
        self.stop_event.set()

    def run(self, stop_event=None):
        stop_event=stop_event or self.stop_event
        try:
            import soundcard as sc
            if self.source=='output':
                speaker=sc.default_speaker()
                if speaker is None: raise RuntimeError('没有找到默认声音输出设备')
                device=sc.get_microphone(id=str(speaker.id),include_loopback=True)
                if device is None: raise RuntimeError('无法捕获当前输出设备；请切换 Windows 默认输出设备')
            else:
                device=sc.default_microphone()
                if device is None: raise RuntimeError('没有找到默认麦克风')
            levels=deque(maxlen=200); bpm=None; count=0
            with device.recorder(samplerate=16000,channels=2 if self.source=='output' else None,blocksize=1600) as recorder:
                while not stop_event.is_set():
                    data=recorder.record(numframes=1600); result=features(data); levels.append(result['level']); count+=1
                    if count%20==0: bpm=estimate_bpm(levels)
                    result['bpm']=bpm
                    if not stop_event.is_set(): self.on_features(result)
        except Exception as exc:
            if not stop_event.is_set(): self.on_error(str(exc) or type(exc).__name__)

async def current_media():
    """Metadata only, when the active Windows player chooses to expose it."""
    from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager
    manager=await GlobalSystemMediaTransportControlsSessionManager.request_async()
    session=manager.get_current_session()
    if not session: return None
    props=await session.try_get_media_properties_async()
    info=session.get_playback_info()
    return {'title':props.title or '', 'artist':props.artist or '', 'app':session.source_app_user_model_id or '',
            'status':str(info.playback_status)}

class MediaMonitor:
    def __init__(self,on_media): self.on_media=on_media; self.stop_event=threading.Event(); self.thread=None
    def start(self):
        if self.thread and self.thread.is_alive() and not self.stop_event.is_set(): return
        self.stop_event=threading.Event()
        self.thread=threading.Thread(target=self.run,args=(self.stop_event,),daemon=True,name='aura-media'); self.thread.start()
    def stop(self): self.stop_event.set()
    def run(self,stop_event=None):
        stop_event=stop_event or self.stop_event
        while not stop_event.is_set():
            try: result=asyncio.run(current_media())
            except Exception: result=None
            if not stop_event.is_set(): self.on_media(result)
            stop_event.wait(5)
