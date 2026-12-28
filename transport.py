"""Aura Studio 5 protocol, keeping detection, transport and capabilities separate."""
import asyncio
import struct
import math
from dataclasses import dataclass, field
from bleak import BleakClient, BleakScanner
from probe import paired_classic_address, PID, RX, TX
from profiles import AURA_STUDIO_5


@dataclass(frozen=True)
class Lighting:
    enabled: bool
    brightness: int
    pattern: int
    dynamics: int
    element: int
    pattern_brightness: dict
    colors: dict = field(default_factory=dict)


def parse_lighting(frame, previous=None):
    if len(frame) < 4 or frame[:2] != b'\xaa\x32' or frame[2] != len(frame) - 3 or frame[3] != 0:
        raise ValueError('音响返回的灯光信息不完整或无效')
    data = frame[4:]
    fields = {}
    # Some responses contain only the active pattern's fields. Preserve
    # previously discovered patterns for this session instead of removing them.
    brightness_by_pattern = dict(previous.pattern_brightness) if previous else {}
    colors = dict(previous.colors) if previous else {}
    pos = 0
    while pos < len(data):
        if pos + 2 > len(data):
            raise ValueError('灯光信息字段不完整')
        tag, length = data[pos:pos + 2]
        pos += 2
        value = data[pos:pos + length]
        if len(value) != length:
            raise ValueError('灯光信息字段长度不匹配')
        if tag == 0x4c and length == 2:
            brightness_by_pattern[value[0]] = value[1]
        if tag == 0x54 and length in (2, 5):
            colors[value[0]] = tuple(value[1:])
        fields[tag] = value
        pos += length
    def one(tag):
        value = fields.get(tag, b'')
        if len(value) != 1:
            raise ValueError(f'灯光状态缺少字段 {tag:02x}')
        return value[0]
    return Lighting(bool(one(0x99)), one(0x45), one(0x4f), one(0x4d), one(0x4b), brightness_by_pattern, colors)


class AuraSession:
    def __init__(self, emit=lambda *_: None):
        self.emit = emit
        self.scanner = None
        self.client = None
        self.replies = asyncio.Queue()
        self.light = None
        self.equalizer_payload = None

    async def connect(self):
        if self.client is not None and getattr(self.client, 'is_connected', False):
            return
        classic = paired_classic_address()
        match = asyncio.Event()
        found = []
        def discovered(device, ad):
            for uuid, payload in ad.service_data.items():
                data = bytes(payload)
                offset = AURA_STUDIO_5.stable_address_offset
                if (AURA_STUDIO_5.service_data_uuid in str(uuid).lower() and len(data) >= offset + 6
                        and data[:2] == PID and data[offset:offset+6] == classic):
                    found.append(device)
                    match.set()
        self.emit('status', '正在查找音响控制通道…')
        self.scanner = BleakScanner(detection_callback=discovered)
        try:
            await self.scanner.start()
            try:
                await asyncio.wait_for(match.wait(), 45)
            except asyncio.TimeoutError as exc:
                raise TimeoutError('未发现控制通道。请退出手机 App，短按音响蓝牙键后重试。') from exc
            self.emit('status', '已找到音响，正在连接…')
            self.client = BleakClient(found[0], timeout=15)
            await self.client.connect()
            def notified(_, payload):
                data = bytes(payload)
                if len(data) >= 3 and data[0] == 0xaa:
                    self.replies.put_nowait(data)
            await self.client.start_notify(RX, notified)
            await self.refresh()
        except BaseException:
            # A failed or cancelled attempt must not leave the scanner
            # running or a half-open client behind for the next retry.
            await self.close()
            raise
        # Scanning is only for discovery; stop it once connected.
        scanner, self.scanner = self.scanner, None
        if scanner is not None:
            try:
                await asyncio.wait_for(scanner.stop(), 3)
            except Exception:
                pass

    async def close(self):
        try:
            if self.client:
                try:
                    await asyncio.wait_for(self.client.stop_notify(RX), 3)
                except (Exception, asyncio.CancelledError):
                    pass
                try:
                    await asyncio.wait_for(self.client.disconnect(), 3)
                except (Exception, asyncio.CancelledError):
                    pass
        finally:
            if self.scanner:
                try:
                    await asyncio.wait_for(self.scanner.stop(), 3)
                except (Exception, asyncio.CancelledError):
                    pass
            self.client = None
            self.scanner = None

    async def request(self, command, reply_id):
        if self.client is None or not getattr(self.client, 'is_connected', False):
            raise RuntimeError('音响未连接')
        while not self.replies.empty():
            self.replies.get_nowait()
        await self.client.write_gatt_char(TX, command, response=False)
        try:
            async with asyncio.timeout(8):
                while True:
                    frame = await self.replies.get()
                    if len(frame) >= 2 and frame[1] == reply_id:
                        return frame
        except TimeoutError as exc:
            raise TimeoutError('音响没有响应，请确认连接后重试') from exc

    async def refresh(self):
        frame = await self.request(bytes.fromhex('aa3100'), 0x32)
        self.light = parse_lighting(frame, self.light)
        # Immediately after a mode change, some firmware returns only one
        # pattern. A second initial read can discover the full list; later
        # partial responses are merged with the session's known capabilities.
        if len(self.light.pattern_brightness) <= 1:
            frame = await self.request(bytes.fromhex('aa3100'), 0x32)
            self.light = parse_lighting(frame, self.light)
        self.emit('light', self.light)
        return self.light

    async def read_equalizer(self):
        frame = await self.request(bytes.fromhex('aae100'), 0xe2)
        if len(frame) < 10 or len(frame) != 4 + int.from_bytes(frame[2:4], 'little'):
            raise ValueError('无法识别当前设备的均衡器数据')
        payload = frame[4:]
        # Responses contain both the active category and an embedded C2 curve.
        base = 1
        if len(payload) < base + 6 or payload[base] != 0xc2:
            raise ValueError('此均衡器配置格式尚不支持')
        count = payload[base + 1]
        if count < 1 or count > 16 or len(payload) != base + 6 + 13 * count:
            raise ValueError('无法识别当前设备的均衡器数据')
        result = []
        for offset in range(base + 6, len(payload), 13):
            kind, gain, frequency, q = struct.unpack_from('<Bfff', payload, offset)
            if not all(math.isfinite(v) for v in (gain, frequency, q)):
                raise ValueError('音响返回了无效的均衡器数据')
            result.append((frequency, gain, kind, q))
        self.equalizer_payload = payload
        self.emit('equalizer', result)
        return result

    async def set_equalizer(self, gains):
        if self.equalizer_payload is None:
            raise RuntimeError('请先读取音响均衡器')
        original = self.equalizer_payload
        base = 1
        payload = bytearray(original[base:])
        count = payload[1]
        original_gains=[struct.unpack_from('<f',payload,6+13*i+1)[0] for i in range(count)]
        if (not isinstance(gains, (list, tuple)) or len(gains) != count
                or any(isinstance(v, bool) or not isinstance(v, (int, float))
                       or not math.isfinite(v) for v in gains)
                or any(not -6 <= wanted <= 6 and abs(wanted-old)>0.001
                       for wanted,old in zip(gains,original_gains))):
            raise ValueError('均衡器增益需要在 -6 至 +6 dB 之间')
        for index, value in enumerate(gains):
            struct.pack_into('<f', payload, 6 + 13 * index + 1, float(value))
        frame = b'\xaa\xe3' + len(payload).to_bytes(2, 'little') + payload
        await self.request(frame, 0xe2)
        updated = await self.read_equalizer()
        if any(abs(band[1]-wanted) > 0.05 for band,wanted in zip(updated,gains)):
            raise RuntimeError('设备没有确认全部均衡器增益')
        return updated

    async def read_standby(self):
        frame = await self.request(bytes.fromhex('aab800'), 0xb9)
        if len(frame) != 7:
            raise ValueError('无法识别当前设备的待机数据')
        setting, remaining = struct.unpack_from('<HH', frame, 3)
        self.emit('standby', (setting, remaining))
        return setting, remaining

    async def set_standby(self, seconds):
        if type(seconds) is not int or seconds not in (0, 600, 3600, 7200, 14400):
            raise ValueError('音响不支持此待机时间')
        ack=await self.request(bytes.fromhex('aaba02') + struct.pack('<H', seconds), 0x00)
        if len(ack) < 5 or ack[3:5] != bytes.fromhex('ba00'):
            raise RuntimeError('音响未确认待机设置')
        setting,remaining=await self.read_standby()
        if setting != seconds:
            raise RuntimeError('音响未确认新的待机时间')
        return setting,remaining

    async def set_fields(self, payload):
        frame = bytes([0xaa, 0x33, 1 + len(payload), 0]) + payload
        reply = await self.request(frame, 0x00)
        if len(reply) < 5 or reply[3:5] != bytes([0x33, 0]):
            raise RuntimeError('音响未确认修改成功')
        return await self.refresh()

    async def set_switch(self, enabled):
        if type(enabled) is not bool:
            raise ValueError('灯光开关应为布尔值')
        state = await self.set_fields(bytes([0x99, 1, int(enabled)]))
        if state.enabled != bool(enabled):
            raise RuntimeError('设备没有确认灯光开关的新状态')
        return state

    async def set_brightness(self, value):
        if type(value) is not int or not 0 <= value <= 100:
            raise ValueError('亮度应为 0 到 100')
        state = await self.set_fields(bytes([0x45, 1, value]))
        if state.brightness != value:
            raise RuntimeError('设备没有确认新的亮度')
        return state

    async def set_pattern(self, pattern):
        if type(pattern) is not int or self.light is None or pattern not in self.light.pattern_brightness:
            raise ValueError('设备没有报告此灯效可用')
        level = self.light.pattern_brightness[pattern]
        state = await self.set_fields(bytes([0x4f, 1, pattern, 0x4c, 2, pattern, level]))
        if state.pattern != pattern:
            raise RuntimeError('设备没有确认新的灯效')
        return state

    async def set_dynamics(self, value):
        if type(value) is not int or value not in (1, 2, 3):
            raise ValueError('无效动态等级')
        state = await self.set_fields(bytes([0x4d, 1, value]))
        if state.dynamics != value:
            raise RuntimeError('设备没有确认新的动态等级')
        return state

    async def set_element(self, value):
        if type(value) is not int or value not in (1, 2, 3):
            raise ValueError('无效灯光区域')
        state = await self.set_fields(bytes([0x4b, 1, value]))
        if state.element != value:
            raise RuntimeError('设备没有确认新的灯光区域')
        return state

    async def set_color(self, pattern, color):
        if self.light is None or pattern != self.light.pattern or pattern not in self.light.colors:
            raise ValueError('当前灯效没有报告可调颜色')
        if (not isinstance(color, (list, tuple, bytes)) or len(color) != 4
                or color[0] != 0xc0
                or any(type(c) is not int or not 0 <= c <= 255 for c in color)):
            raise ValueError('颜色格式无效')
        state = await self.set_fields(bytes([0x4f, 1, pattern, 0x54, 5, pattern, *color]))
        if state.colors.get(pattern) != tuple(color):
            raise RuntimeError('设备没有确认新的颜色')
        return state
