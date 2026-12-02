"""Model-specific identity and transport. Never infer support from a brand name."""
from dataclasses import dataclass

@dataclass(frozen=True)
class DeviceProfile:
    name: str
    product_id_le: bytes
    service_data_uuid: str
    write_uuid: str
    notify_uuid: str
    stable_address_offset: int

AURA_STUDIO_5 = DeviceProfile(
    name='Aura Studio 5',
    product_id_le=bytes.fromhex('2d21'),
    service_data_uuid='fddf',
    write_uuid='65786365-6c70-6f69-6e74-2e636f6d0002',
    notify_uuid='65786365-6c70-6f69-6e74-2e636f6d0001',
    stable_address_offset=11,
)
