from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Callable


SERVICE_UUID = "306b0001-b081-4037-83dc-e59fcc3cdfd0"
CONTROL_UUID = "306b0002-b081-4037-83dc-e59fcc3cdfd0"
SINGLE_UUID = "306b0003-b081-4037-83dc-e59fcc3cdfd0"
BULK_UUID = "306b0004-b081-4037-83dc-e59fcc3cdfd0"


INIT_SEQUENCE = [
    (CONTROL_UUID, "fa80ff"),
    (CONTROL_UUID, "f980"),
    (SINGLE_UUID, "01"),
    (SINGLE_UUID, "0300"),
    (SINGLE_UUID, "060082189342102703010303"),
    (BULK_UUID, "05008119ec0f05008119ec0e05008119010c0500"),
    (SINGLE_UUID, "81189005008119ec3f05008119ec12"),
    (SINGLE_UUID, "19ecdc05038119eceb05038119eced"),
    (CONTROL_UUID, "f941"),
    (SINGLE_UUID, "0600821893421027"),
    (CONTROL_UUID, "f941"),
]

SESSION_HANDSHAKE = [
    (CONTROL_UUID, "fa80ff"),
    (CONTROL_UUID, "f980"),
    (SINGLE_UUID, "01"),
    (SINGLE_UUID, "0300"),
    (SINGLE_UUID, "060082189342102703010303"),
]

SETTINGS_SEQUENCE = [
    *SESSION_HANDSHAKE,
    (SINGLE_UUID, "810405038119edef05038119edf105038119edf0"),
    (BULK_UUID, "05038119edf705038119edf605038119edf40503"),
    (BULK_UUID, "8119edfb05038119edfd05038119edf205038119"),
    (BULK_UUID, "ede605038119ede005038119ede205038119ed2e"),
    (BULK_UUID, "05038119ede305038119ede405038119ede50503"),
    (BULK_UUID, "8119edfe05038119ede705038119edca05038119"),
    (BULK_UUID, "d0c005038119ed2f05038119edab05038119ed9c"),
    (BULK_UUID, "05038119ed9d05038119ed9005038119ed9e0503"),
    (SINGLE_UUID, "8119ed9805038119edd905038119100a"),
    (CONTROL_UUID, "f941"),
]

SETTING_NAMES = {
    "adaptive_mode",
    "absorption_time_limit",
    "absorption_voltage",
    "automatic_equalisation_mode",
    "battery_temp_compensation",
    "battery_type",
    "battery_voltage_setting",
    "batterysafe_mode",
    "bulk_time_limit",
    "charge_current_limit",
    "equalisation_voltage",
    "float_voltage",
}


@dataclass(frozen=True)
class LegacyValue:
    name: str
    unit: str | None
    scale: float
    signed: bool = False


REGISTER_MAP = {
    0x0200: LegacyValue("device_mode", None, 1),
    0x0201: LegacyValue("device_state", None, 1),
    0x0244: LegacyValue("tracker_count", None, 1),
    0x0150: LegacyValue("product_id", None, 1),
    0xED8C: LegacyValue("charger_current", "A", 1000, True),
    0xED8D: LegacyValue("charger_voltage", "V", 100),
    0xED8F: LegacyValue("battery_current", "A", 10, True),
    0xEDBB: LegacyValue("panel_voltage", "V", 100),
    0xEDBC: LegacyValue("panel_power", "W", 100),
    0xEDBD: LegacyValue("panel_current", "A", 10),
    0xEDDA: LegacyValue("charger_error_code", None, 1),
    0xEDD2: LegacyValue("max_power_today", "W", 1),
    0xEDD3: LegacyValue("yield_today", "kWh", 100),
    0xEDEF: LegacyValue("battery_voltage_setting", "V", 1),
    0xEDF0: LegacyValue("charge_current_limit", "A", 10),
    0xEDF1: LegacyValue("battery_type", None, 1),
    0xEDF2: LegacyValue("battery_temp_compensation", "mV/K", 100, True),
    0xEDF4: LegacyValue("equalisation_voltage", "V", 100),
    0xEDF6: LegacyValue("float_voltage", "V", 100),
    0xEDF7: LegacyValue("absorption_voltage", "V", 100),
    0xEDFB: LegacyValue("absorption_time_limit", "h", 100),
    0xEDFC: LegacyValue("bulk_time_limit", "h", 100),
    0xEDFD: LegacyValue("automatic_equalisation_mode", None, 1),
    0xEDFE: LegacyValue("adaptive_mode", None, 1),
    0xEDFF: LegacyValue("batterysafe_mode", None, 1),
}

SETTING_REGISTER_IDS = {
    register_id
    for register_id, spec in REGISTER_MAP.items()
    if spec.name in SETTING_NAMES
}


def parse_legacy_values(data: bytes) -> dict[str, dict[str, Any]]:
    values: dict[str, dict[str, Any]] = {}
    pos = 0
    while pos + 6 <= len(data):
        start = data.find(b"\x08\x03\x19", pos)
        if start < 0 or start + 6 > len(data):
            break
        category = data[start + 3]
        command = data[start + 4]
        length_type = data[start + 5]
        length = length_type & 0x0F
        value_start = start + 6
        value_end = value_start + length
        if length <= 0 or value_end > len(data):
            break
        register_id = (category << 8) | command
        raw = data[value_start:value_end]
        spec = REGISTER_MAP.get(register_id)
        if spec is not None:
            integer = int.from_bytes(raw, "little", signed=spec.signed)
            decoded = integer / spec.scale
            if spec.scale == 1:
                decoded = int(decoded)
            values[spec.name] = {
                "register": f"0x{register_id:04X}",
                "raw": raw.hex(),
                "decoded": decoded,
                "unit": spec.unit,
            }
        pos = value_end
    return values


class LegacySmartSolarClient:
    def __init__(self, address: str, timeout: float = 15.0) -> None:
        try:
            from bleak import BleakClient
        except ImportError as exc:
            raise RuntimeError("bleak is required for BLE operations; install with `pip install bleak`") from exc
        self.address = address
        self.client = BleakClient(address, timeout=timeout)
        self.values: dict[str, dict[str, Any]] = {}
        self.raw_notifications: list[str] = []

    async def read_status(self, duration: float = 8.0) -> dict[str, dict[str, Any]]:
        return await self._read_sequence(INIT_SEQUENCE, duration)

    async def read_settings(self, duration: float = 5.0) -> dict[str, dict[str, Any]]:
        sequence = [(uuid, bytes.fromhex(payload)) for uuid, payload in SETTINGS_SEQUENCE]
        sequence.extend((SINGLE_UUID, make_legacy_read_frame(register_id)) for register_id in sorted(SETTING_REGISTER_IDS))
        values = await self._run_session(sequence, duration)
        return {name: item for name, item in values.items() if name in SETTING_NAMES}

    async def read_register(self, register_id: int, duration: float = 2.0) -> dict[str, Any] | None:
        sequence = [(uuid, bytes.fromhex(payload)) for uuid, payload in SESSION_HANDSHAKE]
        sequence.append((SINGLE_UUID, make_legacy_read_frame(register_id)))
        values = await self._run_session(sequence, duration)
        return find_value_by_register(values, register_id)

    async def write_register(self, register_id: int, raw_value: bytes, duration: float = 2.0) -> dict[str, Any] | None:
        sequence = [(uuid, bytes.fromhex(payload)) for uuid, payload in SESSION_HANDSHAKE]
        sequence.append((SINGLE_UUID, make_legacy_write_frame(register_id, raw_value)))
        values = await self._run_session(sequence, duration)
        return find_value_by_register(values, register_id)

    async def _read_sequence(self, sequence: list[tuple[str, str]], duration: float) -> dict[str, dict[str, Any]]:
        sequence_bytes = [(uuid, bytes.fromhex(hex_payload)) for uuid, hex_payload in sequence]
        return await self._run_session(sequence_bytes, duration)

    async def _run_session(self, sequence: list[tuple[str, bytes]], duration: float) -> dict[str, dict[str, Any]]:
        self.values = {}
        self.raw_notifications = []
        async with self.client:
            await self._subscribe(SINGLE_UUID, self._handle_notification)
            await self._subscribe(BULK_UUID, self._handle_notification)
            await self._subscribe(CONTROL_UUID, lambda _data: None)
            await asyncio.sleep(0.25)
            for uuid, payload in sequence:
                await self.client.write_gatt_char(uuid, payload, response=False)
                await asyncio.sleep(0.15)
            await asyncio.sleep(duration)
        return dict(sorted(self.values.items()))

    async def _subscribe(self, uuid: str, handler: Callable[[bytes], None]) -> None:
        def callback(_sender: int, data: bytearray) -> None:
            handler(bytes(data))

        await self.client.start_notify(uuid, callback)

    def _handle_notification(self, data: bytes) -> None:
        self.raw_notifications.append(data.hex())
        self.values.update(parse_legacy_values(data))


def find_value_by_register(values: dict[str, dict[str, Any]], register_id: int) -> dict[str, Any] | None:
    register = f"0x{register_id:04X}"
    for item in values.values():
        if item.get("register") == register:
            return item
    return None


def make_legacy_read_frame(register_id: int) -> bytes:
    return bytes([0x05, 0x03, 0x81, 0x19, (register_id >> 8) & 0xFF, register_id & 0xFF])


def make_legacy_write_frame(register_id: int, raw_value: bytes) -> bytes:
    if not 0 < len(raw_value) <= 23:
        raise ValueError("legacy writes only support raw values from 1 to 23 bytes")
    return bytes([0x06, 0x03, 0x82, 0x19, (register_id >> 8) & 0xFF, register_id & 0xFF, 0x40 + len(raw_value)]) + raw_value
