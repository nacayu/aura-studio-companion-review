"""Read-only Aura Studio 5 discovery and GATT inventory for Windows."""
import asyncio
import os
import re
import subprocess
import sys
from bleak import BleakClient, BleakScanner
from profiles import AURA_STUDIO_5

PID = AURA_STUDIO_5.product_id_le
TX = AURA_STUDIO_5.write_uuid
RX = AURA_STUDIO_5.notify_uuid

def paired_classic_address(name=AURA_STUDIO_5.name):
    cmd = "Get-PnpDevice -PresentOnly -Class Bluetooth | Where-Object { $_.FriendlyName -eq $env:AURA_CONTROLLER_DEVICE_NAME -and $_.InstanceId -match '^BTHENUM\\\\DEV_' } | Select-Object -ExpandProperty InstanceId"
    env = os.environ.copy()
    env['AURA_CONTROLLER_DEVICE_NAME'] = name
    result = subprocess.run(['powershell', '-NoProfile', '-Command', cmd], capture_output=True, text=True, timeout=15, check=True, env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    found = set(re.findall(r'DEV_([0-9A-Fa-f]{12})', result.stdout))
    if len(found) != 1:
        raise RuntimeError(f'需要恰好一个已配对的 Aura Studio 5；找到 {len(found)} 个。')
    return bytes.fromhex(found.pop())

async def main():
    classic = paired_classic_address()
    found = []
    event = asyncio.Event()
    def on_adv(device, ad):
        for uuid, payload in ad.service_data.items():
            data = bytes(payload)
            if 'fddf' not in str(uuid).lower() or len(data) < 17 or data[:2] != PID:
                continue
            if data[11:17] not in (classic, classic[::-1]):
                continue
            found.append(device)
            event.set()
    print('正在扫描音响蓝牙广播（最长 45 秒）...', flush=True)
    async with BleakScanner(detection_callback=on_adv):
        try:
            await asyncio.wait_for(event.wait(), timeout=45)
        except asyncio.TimeoutError:
            print('未发现与已配对音响身份匹配的控制广播。')
            return 2
        print('已核对音响身份，正在读取 GATT 服务...', flush=True)
        device = found[0]
        try:
            async with BleakClient(device, timeout=15) as client:
                print('控制连接:', '成功' if client.is_connected else '未连接')
                for service in client.services:
                    print('服务', service.uuid)
                    for characteristic in service.characteristics:
                        print('  特征', characteristic.uuid, ','.join(characteristic.properties))
                if '--query' in sys.argv:
                    response = asyncio.Event()
                    def notified(_sender, payload):
                        if len(payload) >= 3 and payload[0] == 0xaa:
                            print('收到协议帧，类型:', hex(payload[1]), '长度:', len(payload), flush=True)
                            if payload[1] == 0x12:
                                response.set()
                    await client.start_notify(RX, notified)
                    print('发送设备信息查询...', flush=True)
                    await client.write_gatt_char(TX, bytes.fromhex('aa1100'), response=False)
                    try:
                        await asyncio.wait_for(response.wait(), timeout=8)
                        print('设备信息查询获得回复。')
                    except asyncio.TimeoutError:
                        print('未在 8 秒内收到设备信息回复。')
                    await client.stop_notify(RX)
                if '--lights' in sys.argv:
                    response = asyncio.Event()
                    def on_light_info(_sender, payload):
                        if len(payload) >= 3 and payload[0] == 0xaa and payload[1] == 0x32:
                            print('收到灯光信息，长度:', len(payload), '原始数据:', bytes(payload).hex(), flush=True)
                            response.set()
                    await client.start_notify(RX, on_light_info)
                    print('发送灯光状态查询...', flush=True)
                    await client.write_gatt_char(TX, bytes.fromhex('aa3100'), response=False)
                    try:
                        await asyncio.wait_for(response.wait(), timeout=8)
                    except asyncio.TimeoutError:
                        print('未在 8 秒内收到灯光状态回复。')
                    await client.stop_notify(RX)
                if '--more' in sys.argv:
                    replies = asyncio.Queue()
                    def on_more(_sender, payload):
                        if len(payload) >= 3 and payload[0] == 0xaa:
                            replies.put_nowait(bytes(payload))
                    await client.start_notify(RX, on_more)
                    for name, request, response in [('自动待机', 'aab800', 0xb9), ('均衡器', 'aae100', 0xe2)]:
                        while not replies.empty():
                            replies.get_nowait()
                        await client.write_gatt_char(TX, bytes.fromhex(request), response=False)
                        try:
                            async with asyncio.timeout(6):
                                while True:
                                    frame = await replies.get()
                                    if frame[1] == response:
                                        print(name, '响应:', frame.hex())
                                        break
                        except asyncio.TimeoutError:
                            print(name, '查询未收到回复')
                    await client.stop_notify(RX)
                print('即将断开诊断连接；没有修改音响设置。')
                return 0
        except Exception as exc:
            print('读取服务失败:', type(exc).__name__, str(exc))
            return 3

if __name__ == '__main__':
    try:
        sys.exit(asyncio.run(main()))
    except (RuntimeError, subprocess.SubprocessError) as exc:
        print('诊断失败:', str(exc))
        sys.exit(1)
