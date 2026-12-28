"""Windows computer-output volume for the Aura Studio 5 endpoint.

This controls the Windows WASAPI endpoint volume, not a speaker hardware
volume command.  It therefore affects audio played from this computer and
does not affect audio sent to the speaker directly from a phone.

The pycaw/comtypes imports are deliberately lazy: importing this module on
Linux or macOS (for example in tests) must not require Windows libraries.
"""
from dataclasses import dataclass
import math
import re
import sys


class VolumeUnavailable(RuntimeError):
    """Raised when no matching, active Windows output endpoint is found."""


@dataclass(frozen=True)
class VolumeState:
    device_name: str
    percent: int
    muted: bool


def is_aura_studio_5_name(name):
    """Return True only for an endpoint name identifying an Aura Studio 5."""
    if not name:
        return False
    normalized = re.sub(r'[^a-z0-9]+', ' ', str(name).casefold()).strip()
    return 'aura studio 5' in normalized


def _is_active(device):
    state = getattr(device, 'state', None)
    if state is None:
        return True
    # pycaw exposes an enum whose active member stringifies as
    # "AudioDeviceState.Active"; older versions may expose the raw value 1.
    if isinstance(state, bool):
        return False
    if isinstance(state, int):
        return state == 1
    value = getattr(state, 'value', None)
    if isinstance(value, int):
        return value == 1
    return str(state).casefold().endswith('active')


def select_aura_device(devices):
    """Pick the active Aura Studio 5 endpoint, never another device."""
    for device in devices or ():
        name = getattr(device, 'FriendlyName', None) or getattr(device, 'name', None)
        if is_aura_studio_5_name(name) and _is_active(device):
            return device
    return None


class ComputerVolume:
    """Read and set the matching Windows endpoint volume with read-back."""

    def __init__(self, devices_provider=None):
        self._devices_provider = devices_provider

    def _device(self):
        if self._devices_provider is not None:
            try:
                devices = self._devices_provider()
            except VolumeUnavailable:
                raise
            except Exception as exc:
                raise VolumeUnavailable('无法读取 Windows 输出设备') from exc
        else:
            if sys.platform != 'win32':
                raise VolumeUnavailable('电脑音量仅支持 Windows')
            try:
                from pycaw.pycaw import AudioUtilities
            except Exception as exc:
                raise VolumeUnavailable('Windows 音量组件不可用') from exc
            try:
                devices = AudioUtilities.GetAllDevices()
            except Exception as exc:
                raise VolumeUnavailable('无法读取 Windows 输出设备') from exc
        device = select_aura_device(devices)
        if device is None:
            raise VolumeUnavailable(
                '未找到 Aura Studio 5 电脑输出设备，请确认音响已在 Windows 中连接')
        return device

    @staticmethod
    def _state(device):
        try:
            endpoint = device.EndpointVolume
            scalar = float(endpoint.GetMasterVolumeLevelScalar())
            muted = bool(endpoint.GetMute())
        except Exception as exc:
            raise VolumeUnavailable('无法读取 Windows 电脑音量') from exc
        if not math.isfinite(scalar):
            raise VolumeUnavailable('Windows 返回了无效的电脑音量')
        percent = max(0, min(100, round(scalar * 100)))
        name = getattr(device, 'FriendlyName', None) or getattr(device, 'name', '')
        return VolumeState(str(name), percent, muted)

    def read(self):
        return self._state(self._device())

    def set_percent(self, percent):
        if isinstance(percent, bool) or not isinstance(percent, int) or not 0 <= percent <= 100:
            raise ValueError('电脑音量应为 0 到 100')
        device = self._device()
        endpoint = device.EndpointVolume
        try:
            endpoint.SetMasterVolumeLevelScalar(percent / 100.0, None)
            if percent > 0 and endpoint.GetMute():
                endpoint.SetMute(0, None)
        except Exception as exc:
            raise VolumeUnavailable('无法设置 Windows 电脑音量') from exc
        state = self._state(device)
        # Some endpoints quantize to hardware steps, so allow a small
        # read-back difference while still catching a failed write.
        if abs(state.percent - percent) > 2:
            raise RuntimeError('Windows 没有确认新的电脑音量')
        return state

    def set_muted(self, muted):
        if not isinstance(muted, bool):
            raise ValueError('静音状态应为布尔值')
        device = self._device()
        try:
            device.EndpointVolume.SetMute(1 if muted else 0, None)
        except Exception as exc:
            raise VolumeUnavailable('无法设置 Windows 静音状态') from exc
        state = self._state(device)
        if state.muted != muted:
            raise RuntimeError('Windows 没有确认静音状态')
        return state
