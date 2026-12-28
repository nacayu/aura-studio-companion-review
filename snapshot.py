"""Capture and restore the speaker state seen when a session connects.

This is intentionally not a factory reset: it only re-applies values that
were read from the speaker at connection time, through the same verified
setters used by the rest of the app.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Snapshot:
    enabled: bool
    brightness: int
    pattern: int
    dynamics: int
    element: int
    color: tuple = ()
    equalizer_gains: tuple = ()
    standby_seconds: int | None = None
    pattern_brightness: dict = field(default_factory=dict)


def capture(light, equalizer_bands=(), standby_seconds=None):
    if light is None:
        raise ValueError('还没有读到音响灯光状态，无法记录连接时状态')
    gains = tuple(float(band[1]) for band in (equalizer_bands or ()))
    color = tuple(light.colors.get(light.pattern, ()))
    return Snapshot(
        enabled=bool(light.enabled),
        brightness=int(light.brightness),
        pattern=int(light.pattern),
        dynamics=int(light.dynamics),
        element=int(light.element),
        color=color,
        equalizer_gains=gains,
        standby_seconds=standby_seconds,
        pattern_brightness=dict(light.pattern_brightness),
    )


async def restore(session, snapshot):
    """Restore a captured snapshot, best effort, and verify the read-back.

    One failing field must not strand the rest: every field is attempted,
    missing/invalid captured values become warnings, and any failure is
    reported together at the end instead of aborting halfway silently.
    """
    if session is None or getattr(session, 'light', None) is None:
        raise RuntimeError('音响未连接')
    warnings = []
    failures = []

    async def attempt(label, coro_factory):
        try:
            return await coro_factory()
        except Exception as exc:
            failures.append(f'{label}（{exc}）')
            return None

    if type(snapshot.pattern) is not int:
        warnings.append('连接时的灯效无效，已保留当前灯效')
    elif snapshot.pattern != session.light.pattern:
        if snapshot.pattern in session.light.pattern_brightness:
            await attempt('灯效', lambda: session.set_pattern(snapshot.pattern))
        else:
            warnings.append('连接时的灯效当前不可用，已保留当前灯效')

    if len(snapshot.color) == 4 and snapshot.color[0] == 0xc0:
        current_color = session.light.colors.get(session.light.pattern, ())
        if session.light.pattern == snapshot.pattern and len(current_color) == 4 \
                and current_color[0] == 0xc0:
            if tuple(current_color) != tuple(snapshot.color):
                await attempt('颜色',
                              lambda: session.set_color(snapshot.pattern,
                                                        tuple(snapshot.color)))
        elif session.light.pattern == snapshot.pattern:
            warnings.append('当前灯效不支持恢复连接时的颜色')

    for label, value, current, setter, valid in (
            ('亮度', snapshot.brightness, session.light.brightness,
             session.set_brightness,
             type(snapshot.brightness) is int and 0 <= snapshot.brightness <= 100),
            ('动态强度', snapshot.dynamics, session.light.dynamics,
             session.set_dynamics,
             type(snapshot.dynamics) is int and snapshot.dynamics in (1, 2, 3)),
            ('灯光区域', snapshot.element, session.light.element,
             session.set_element,
             type(snapshot.element) is int and snapshot.element in (1, 2, 3))):
        if not valid:
            warnings.append(f'连接时的{label}无效，已保留当前{label}')
        elif value != current:
            await attempt(label, lambda setter=setter, value=value: setter(value))

    if type(snapshot.enabled) is not bool:
        warnings.append('连接时的灯光开关无效，已保留当前开关')
    elif snapshot.enabled != session.light.enabled:
        await attempt('灯光开关', lambda: session.set_switch(snapshot.enabled))

    equalizer = None
    if snapshot.equalizer_gains:
        async def restore_eq():
            await session.read_equalizer()
            bands = await session.set_equalizer(list(snapshot.equalizer_gains))
            gains = [band[1] for band in bands]
            if len(gains) != len(snapshot.equalizer_gains) or any(
                    abs(got - wanted) > 0.05
                    for got, wanted in zip(gains, snapshot.equalizer_gains)):
                raise RuntimeError('音响没有确认连接时的均衡器设置')
            return gains
        equalizer = await attempt('均衡器', restore_eq)
    else:
        warnings.append('连接时未读到均衡器，未恢复均衡器')

    standby = None
    if snapshot.standby_seconds is None:
        warnings.append('连接时未读到自动待机，未恢复自动待机')
    elif type(snapshot.standby_seconds) is not int or \
            snapshot.standby_seconds not in (0, 600, 3600, 7200, 14400):
        warnings.append('连接时的自动待机时间不受支持，未恢复自动待机')
    else:
        async def restore_standby():
            setting, _ = await session.set_standby(snapshot.standby_seconds)
            if setting != snapshot.standby_seconds:
                raise RuntimeError('音响没有确认连接时的待机设置')
            return setting
        standby = await attempt('自动待机', restore_standby)

    await attempt('状态读回', session.refresh)
    light = session.light
    mismatches = []
    if type(snapshot.enabled) is bool and light.enabled != snapshot.enabled:
        mismatches.append('灯光开关')
    if type(snapshot.brightness) is int and 0 <= snapshot.brightness <= 100 \
            and light.brightness != snapshot.brightness:
        mismatches.append('亮度')
    if type(snapshot.pattern) is int and light.pattern != snapshot.pattern \
            and not any('灯效' in item for item in warnings):
        mismatches.append('灯效')
    if type(snapshot.dynamics) is int and snapshot.dynamics in (1, 2, 3) \
            and light.dynamics != snapshot.dynamics:
        mismatches.append('动态强度')
    if type(snapshot.element) is int and snapshot.element in (1, 2, 3) \
            and light.element != snapshot.element:
        mismatches.append('灯光区域')
    # A field that already failed is reported once, with its reason.
    mismatches = [name for name in mismatches
                  if not any(item.startswith(name) for item in failures)]
    if failures or mismatches:
        parts = []
        if failures:
            parts.append('未恢复：' + '、'.join(failures))
        if mismatches:
            parts.append('恢复后读回不一致：' + '、'.join(mismatches))
        raise RuntimeError('；'.join(parts))

    return {
        'confirmed': True,
        'warnings': warnings,
        'equalizer_gains': equalizer,
        'auto_standby_seconds': standby,
    }
