from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, AsyncIterator, Callable


class LegacyServiceNotFound(RuntimeError):
    """The connected device does not expose the legacy SmartSolar GATT service."""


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

STATUS_NAMES = {
    "battery_current",
    "charger_current",
    "charger_voltage",
    "device_mode",
    "panel_power",
    "panel_voltage",
}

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

HISTORY_NAMES = {
    "max_power_today",
    "yield_today",
}

TREND_AVAILABLE_VREGS = 0xEC5D
TREND_CONFIG_BASE = 0xEC4A
TREND_TIME_REFS_BASE = 0xEC52
TREND_LAST_TIME_REF = 0xEC5A
TREND_PUSH_DATA = 0xEC5B
TREND_ACTIVE_TIME_TUPLE = 0xEC5F
TREND_TIME_TUPLE_LIST = 0xEC63
TREND_REBOOT_LIST = 0xEC64

TREND_METADATA_REGISTER_IDS = [
    TREND_AVAILABLE_VREGS,
    TREND_LAST_TIME_REF,
    TREND_ACTIVE_TIME_TUPLE,
    *range(TREND_CONFIG_BASE, TREND_CONFIG_BASE + 8),
    *range(TREND_TIME_REFS_BASE, TREND_TIME_REFS_BASE + 8),
]


@dataclass(frozen=True)
class LegacyValue:
    name: str
    unit: str | None
    scale: float
    signed: bool = False


TREND_SAMPLE_SPECS = {
    0xEC86: LegacyValue("aux_trend", None, 1),
    0xEC87: LegacyValue("soc_trend", "%", 1),
    0xEC88: LegacyValue("battery_temperature_trend", "C", 1, True),
    0xEC89: LegacyValue("dc_output_current_trend", "A", 10),
    0xEC8A: LegacyValue("dc_input_power_trend", "W", 1),
    0xEC8B: LegacyValue("min_cell_voltage_trend", "V", 100),
}

TREND_SAMPLE_WIDTHS = {
    0xEC86: 2,
    0xEC87: 1,
    0xEC88: 1,
    0xEC89: 1,
    0xEC8A: 2,
    0xEC8B: 1,
    0xED8D: 2,
    0xED8F: 2,
    0xEDBB: 2,
}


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

STATUS_REGISTER_IDS = {
    register_id
    for register_id, spec in REGISTER_MAP.items()
    if spec.name in STATUS_NAMES
}

SETTING_REGISTER_IDS = {
    register_id
    for register_id, spec in REGISTER_MAP.items()
    if spec.name in SETTING_NAMES
}

HISTORY_REGISTER_IDS = {
    register_id
    for register_id, spec in REGISTER_MAP.items()
    if spec.name in HISTORY_NAMES
}


def parse_legacy_register_values(data: bytes) -> dict[int, dict[str, Any]]:
    values: dict[int, dict[str, Any]] = {}
    pos = 0
    while pos + 6 <= len(data):
        start = data.find(b"\x08\x03\x19", pos)
        if start < 0 or start + 6 > len(data):
            break
        category = data[start + 3]
        command = data[start + 4]
        span = _legacy_value_span(data, start)
        if span is None:
            break
        value_start, value_end = span
        if value_start == value_end:
            break
        register_id = (category << 8) | command
        raw = data[value_start:value_end]
        values[register_id] = {
            "register": f"0x{register_id:04X}",
            "raw": raw.hex(),
        }
        pos = value_end
    return values


def _legacy_value_span(data: bytes, start: int) -> tuple[int, int] | None:
    length_type = data[start + 5]
    if length_type == 0x58:
        if start + 7 > len(data):
            return None
        length = data[start + 6]
        value_start = start + 7
    elif length_type == 0x50:
        length = 16
        value_start = start + 6
    else:
        length = length_type & 0x0F
        value_start = start + 6
    value_end = value_start + length
    if length <= 0 or value_end > len(data):
        return None
    return value_start, value_end


def parse_legacy_values(data: bytes) -> dict[str, dict[str, Any]]:
    values: dict[str, dict[str, Any]] = {}
    for register_id, item in parse_legacy_register_values(data).items():
        raw = bytes.fromhex(str(item["raw"]))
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
    return values


class LegacySmartSolarClient:
    def __init__(self, address: str, timeout: float = 15.0) -> None:
        try:
            from bleak import BleakClient
        except ImportError as exc:
            raise RuntimeError("bleak is required for BLE operations; install with `pip install bleak`") from exc
        self.address = address
        self.client = BleakClient(address, timeout=timeout)
        self.write_gap = 0.03
        self.values: dict[str, dict[str, Any]] = {}
        self.register_values: dict[int, dict[str, Any]] = {}
        self.raw_notifications: list[str] = []
        self._register_events: dict[int, asyncio.Event] = {}

    async def read_status(self, duration: float = 8.0) -> dict[str, dict[str, Any]]:
        sequence = [(uuid, bytes.fromhex(payload)) for uuid, payload in INIT_SEQUENCE]
        async with self._session():
            await self._write_sequence(sequence)
            await self._request_and_collect(STATUS_REGISTER_IDS, duration)
        return dict(sorted(self.values.items()))

    @asynccontextmanager
    async def status_stream(self) -> AsyncIterator["LegacySmartSolarClient"]:
        """Keep one connection open and pull repeated status samples with sample_status()."""
        async with self._session():
            await self._write_sequence([(uuid, bytes.fromhex(payload)) for uuid, payload in INIT_SEQUENCE])
            yield self

    async def sample_status(self, duration: float = 8.0) -> dict[str, dict[str, Any]]:
        self.values = {}
        self.register_values = {}
        self._register_events = {}
        await self.client.write_gatt_char(CONTROL_UUID, bytes.fromhex("f941"), response=False)
        await self._request_and_collect(STATUS_REGISTER_IDS, duration)
        return dict(sorted(self.values.items()))

    async def read_settings(self, duration: float = 5.0) -> dict[str, dict[str, Any]]:
        sequence = [(uuid, bytes.fromhex(payload)) for uuid, payload in SETTINGS_SEQUENCE]
        async with self._session():
            await self._write_sequence(sequence)
            await self._request_and_collect(SETTING_REGISTER_IDS, duration)
        return {name: item for name, item in sorted(self.values.items()) if name in SETTING_NAMES}

    async def read_history(self, duration: float = 3.0) -> dict[str, dict[str, Any]]:
        sequence = [(uuid, bytes.fromhex(payload)) for uuid, payload in SESSION_HANDSHAKE]
        async with self._session():
            await self._write_sequence(sequence)
            await self._request_and_collect(HISTORY_REGISTER_IDS, duration)
        return {name: item for name, item in sorted(self.values.items()) if name in HISTORY_NAMES}

    async def read_stored_trends_metadata(self, duration: float = 4.0) -> dict[str, Any]:
        sequence = [(uuid, bytes.fromhex(payload)) for uuid, payload in SESSION_HANDSHAKE]
        sequence.extend((SINGLE_UUID, make_legacy_read_frame(register_id)) for register_id in TREND_METADATA_REGISTER_IDS)
        async with self._session():
            await self._write_sequence(sequence)
            await self._wait_for_trend_metadata(duration)
        return decode_stored_trends_metadata(self.register_values)

    async def request_stored_trend_data(
        self,
        trend_index: int,
        interval_index: int,
        time_ref: int,
        duration: float = 4.0,
    ) -> dict[str, Any]:
        payload = make_trend_push_data_request(trend_index, time_ref)
        sequence = [(uuid, bytes.fromhex(payload_hex)) for uuid, payload_hex in SESSION_HANDSHAKE]
        sequence.append((SINGLE_UUID, make_legacy_write_frame(TREND_PUSH_DATA, payload)))
        await self._run_session(sequence, duration, expected={TREND_PUSH_DATA})
        raw = self.register_values.get(TREND_PUSH_DATA)
        return decode_trend_push_reply(
            bytes.fromhex(str(raw["raw"])) if raw else b"",
            trend_index=trend_index,
            interval_index=interval_index,
        )

    async def read_stored_trend_pages(
        self,
        trend_index: int,
        interval_index: int,
        time_ref: int | None,
        pages: int,
        metadata_duration: float = 4.0,
        page_timeout: float = 4.0,
    ) -> dict[str, Any]:
        metadata_sequence = [(uuid, bytes.fromhex(payload)) for uuid, payload in SESSION_HANDSHAKE]
        metadata_sequence.extend((SINGLE_UUID, make_legacy_read_frame(register_id)) for register_id in TREND_METADATA_REGISTER_IDS)
        replies = []
        requested_time_ref = time_ref
        seen_time_refs = set()
        async with self._session():
            await self._write_sequence(metadata_sequence)
            await self._wait_for_trend_metadata(metadata_duration)
            metadata = decode_stored_trends_metadata(self.register_values)
            trend = _find_decoded_trend(metadata, trend_index)
            if trend is None:
                raise ValueError(f"trend {trend_index} was not reported by the device")
            interval_info = _find_decoded_interval(trend, interval_index)
            if interval_info is None:
                raise ValueError(f"interval {interval_index} was not reported for trend {trend_index}")
            if requested_time_ref is None:
                requested_time_ref = int(interval_info.get("time_ref") or 0)
            if not requested_time_ref:
                raise ValueError("no time reference available; pass --time-ref explicitly if you know one")
            initial_time_ref = requested_time_ref
            for _page in range(pages):
                self.register_values.pop(TREND_PUSH_DATA, None)
                self._register_events[TREND_PUSH_DATA] = asyncio.Event()
                payload = make_trend_push_data_request(trend_index, requested_time_ref)
                await self.client.write_gatt_char(SINGLE_UUID, make_legacy_write_frame(TREND_PUSH_DATA, payload), response=False)
                raw = await self._wait_for_register(TREND_PUSH_DATA, page_timeout)
                reply = decode_trend_push_reply(
                    bytes.fromhex(str(raw["raw"])) if raw else b"",
                    trend_index=trend_index,
                    interval_index=interval_index,
                )
                replies.append(reply)
                reply_time_ref = int(reply.get("time_ref") or requested_time_ref)
                if reply_time_ref in seen_time_refs:
                    break
                seen_time_refs.add(reply_time_ref)
                interval = int(reply.get("interval_seconds") or 0)
                sample_count = int(reply.get("sample_count") or 0)
                if not reply.get("data_raw") or interval <= 0 or sample_count <= 0:
                    break
                requested_time_ref = reply_time_ref + interval * sample_count
        return {"metadata": metadata, "replies": replies, "time_ref": initial_time_ref}

    async def read_register(self, register_id: int, duration: float = 2.0) -> dict[str, Any] | None:
        sequence = [(uuid, bytes.fromhex(payload)) for uuid, payload in SESSION_HANDSHAKE]
        async with self._session():
            await self._write_sequence(sequence)
            await self._request_and_collect({register_id}, duration)
        return find_value_by_register(dict(self.values), register_id)

    async def write_register(self, register_id: int, raw_value: bytes, duration: float = 2.0) -> dict[str, Any] | None:
        # Write, then read the register back in the same session so callers get
        # the device's post-write value without paying for another connection.
        sequence = [(uuid, bytes.fromhex(payload)) for uuid, payload in SESSION_HANDSHAKE]
        sequence.append((SINGLE_UUID, make_legacy_write_frame(register_id, raw_value)))
        async with self._session():
            await self._write_sequence(sequence)
            await self._request_and_collect({register_id}, duration)
        return find_value_by_register(dict(self.values), register_id)

    async def _run_session(
        self,
        sequence: list[tuple[str, bytes]],
        duration: float,
        expected: set[int] | frozenset[int] = frozenset(),
    ) -> dict[str, dict[str, Any]]:
        async with self._session():
            await self._write_sequence(sequence)
            await self._collect(duration, expected=expected)
        return dict(sorted(self.values.items()))

    async def _request_and_collect(self, register_ids: set[int], duration: float, retries: int = 2) -> None:
        """Send read frames for the registers and wait for replies, re-requesting
        any that go unanswered. The device drops read requests when several arrive
        back to back, so a couple of quick retries beat one long wait."""
        expected = set(register_ids)
        per_attempt = max(0.5, duration / (retries + 1))
        for _attempt in range(retries + 1):
            missing = expected - self.register_values.keys()
            if not missing:
                break
            await self._write_sequence(
                [(SINGLE_UUID, make_legacy_read_frame(register_id)) for register_id in sorted(missing)]
            )
            await self._collect(per_attempt, expected=expected)

    async def _collect(
        self,
        duration: float,
        expected: set[int] | frozenset[int] = frozenset(),
    ) -> None:
        """Wait for notifications, returning early once every expected register
        has been seen. `duration` is the hard cap and matches the old
        fixed-sleep behaviour."""
        if not expected:
            await asyncio.sleep(duration)
            return
        loop = asyncio.get_running_loop()
        deadline = loop.time() + duration
        while loop.time() < deadline:
            if expected <= self.register_values.keys():
                break
            await asyncio.sleep(0.05)

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[None]:
        self.values = {}
        self.register_values = {}
        self.raw_notifications = []
        self._register_events = {}
        async with self.client:
            if not self._has_legacy_service():
                raise LegacyServiceNotFound(
                    f"{self.address} does not expose the legacy SmartSolar service {SERVICE_UUID}"
                )
            await self._subscribe(SINGLE_UUID, self._handle_notification)
            await self._subscribe(BULK_UUID, self._handle_notification)
            await self._subscribe(CONTROL_UUID, lambda _data: None)
            await asyncio.sleep(0.1)
            yield

    def _has_legacy_service(self) -> bool:
        return any(str(service.uuid).lower() == SERVICE_UUID for service in self.client.services)

    async def _write_sequence(self, sequence: list[tuple[str, bytes]]) -> None:
        for uuid, payload in sequence:
            await self.client.write_gatt_char(uuid, payload, response=False)
            await asyncio.sleep(self.write_gap)

    async def _wait_for_register(self, register_id: int, timeout: float) -> dict[str, Any] | None:
        if register_id in self.register_values:
            return self.register_values[register_id]
        event = self._register_events.setdefault(register_id, asyncio.Event())
        try:
            await asyncio.wait_for(event.wait(), timeout=timeout)
        except TimeoutError:
            return None
        return self.register_values.get(register_id)

    async def _wait_for_registers(self, register_ids: list[int], timeout: float) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        missing = {register_id for register_id in register_ids if register_id not in self.register_values}
        while missing and loop.time() < deadline:
            await asyncio.sleep(0.05)
            missing = {register_id for register_id in missing if register_id not in self.register_values}

    async def _wait_for_trend_metadata(self, timeout: float) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        await self._wait_for_registers([TREND_AVAILABLE_VREGS], max(0.0, deadline - loop.time()))
        available_raw = _raw_register(self.register_values, TREND_AVAILABLE_VREGS)
        available_vregs = [value for value in _decode_u16_list(available_raw) if value and value != 0xFFFF]
        trend_count = min(len(available_vregs), 8)
        expected = [
            TREND_LAST_TIME_REF,
            *range(TREND_CONFIG_BASE, TREND_CONFIG_BASE + trend_count),
            *range(TREND_TIME_REFS_BASE, TREND_TIME_REFS_BASE + trend_count),
        ]
        await self._wait_for_registers(expected, max(0.0, deadline - loop.time()))

    async def _subscribe(self, uuid: str, handler: Callable[[bytes], None]) -> None:
        def callback(_sender: int, data: bytearray) -> None:
            handler(bytes(data))

        await self.client.start_notify(uuid, callback)

    def _handle_notification(self, data: bytes) -> None:
        self.raw_notifications.append(data.hex())
        register_values = parse_legacy_register_values(data)
        self.register_values.update(register_values)
        for register_id in register_values:
            event = self._register_events.get(register_id)
            if event is not None:
                event.set()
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


def decode_stored_trends_metadata(registers: dict[int, dict[str, Any]]) -> dict[str, Any]:
    available_raw = _raw_register(registers, TREND_AVAILABLE_VREGS)
    available_vregs = _decode_u16_list(available_raw)
    available_vregs = [value for value in available_vregs if value and value != 0xFFFF]
    trends = []
    diagnostics = {
        "available_vregs_raw": available_raw.hex(),
        "last_time_ref_raw": _raw_register(registers, TREND_LAST_TIME_REF).hex(),
        "short_replies": [],
    }
    for index in range(8):
        config_raw = _raw_register(registers, TREND_CONFIG_BASE + index)
        time_refs_raw = _raw_register(registers, TREND_TIME_REFS_BASE + index)
        if config_raw and len(config_raw) < 34:
            diagnostics["short_replies"].append(
                {
                    "register": f"0x{TREND_CONFIG_BASE + index:04X}",
                    "expected_bytes": 34,
                    "actual_bytes": len(config_raw),
                    "raw": config_raw.hex(),
                }
            )
            continue
        if time_refs_raw and len(time_refs_raw) < 32:
            diagnostics["short_replies"].append(
                {
                    "register": f"0x{TREND_TIME_REFS_BASE + index:04X}",
                    "expected_bytes": 32,
                    "actual_bytes": len(time_refs_raw),
                    "raw": time_refs_raw.hex(),
                }
            )
            continue
        config = _decode_trend_config(config_raw)
        time_refs = _decode_u32_list(time_refs_raw)
        intervals = []
        max_push_samples = config.get("max_push_samples")
        for interval in config.get("intervals", []):
            interval_index = int(interval["index"])
            time_ref = time_refs[interval_index] if interval_index < len(time_refs) else 0
            if interval["samples"] or interval["interval_seconds"] or time_ref:
                intervals.append(
                    {
                        "index": interval_index,
                        "samples": interval["samples"],
                        "interval_seconds": interval["interval_seconds"],
                        "time_ref": time_ref,
                    }
                )
        if config_raw or time_refs_raw:
            vreg_id = available_vregs[index] if index < len(available_vregs) else None
            spec = _trend_spec(vreg_id) if vreg_id is not None else None
            trends.append(
                {
                    "index": index,
                    "vreg": None if vreg_id is None else f"0x{vreg_id:04X}",
                    "name": None if spec is None else spec.name,
                    "num_intervals": config.get("num_intervals"),
                    "max_push_samples": max_push_samples,
                    "intervals": intervals,
                    "config_raw": config_raw.hex(),
                    "time_refs_raw": time_refs_raw.hex(),
                }
            )
    return {
        "available_vregs": [f"0x{value:04X}" for value in available_vregs],
        "last_time_ref": _first_u32(_raw_register(registers, TREND_LAST_TIME_REF)),
        "trends": trends,
        "diagnostics": diagnostics,
    }


def make_trend_push_data_request(trend_index: int, time_ref: int) -> bytes:
    if not 0 <= trend_index <= 7:
        raise ValueError("trend index must be from 0 to 7")
    if not 0 <= time_ref <= 0xFFFFFFFF:
        raise ValueError("time reference must fit in 32 bits")
    return bytes([trend_index]) + time_ref.to_bytes(4, "little") + b"\x01"


def decode_trend_push_reply(raw: bytes, trend_index: int, interval_index: int) -> dict[str, Any]:
    result: dict[str, Any] = {
        "trend_index": trend_index,
        "interval_index": interval_index,
        "register": f"0x{TREND_PUSH_DATA:04X}",
        "raw": raw.hex(),
    }
    if len(raw) < 8:
        result["status"] = "no_reply" if not raw else "unparsed"
        return result
    # VictronConnect names this reply as: trend id, newest time reference,
    # number of samples, interval, then the packed data block.
    result.update(
        {
            "status": "parsed_header",
            "reply_trend_index": raw[0],
            "time_ref": int.from_bytes(raw[1:5], "little"),
            "sample_count": raw[5],
            "interval_seconds": int.from_bytes(raw[6:8], "little"),
            "data_raw": raw[8:].hex(),
        }
    )
    return result


def decode_trend_samples(data: bytes, vreg_id: int | None, start_time_ref: int, interval_seconds: int) -> list[dict[str, Any]]:
    if vreg_id is None:
        return []
    spec = _trend_spec(vreg_id)
    if spec is None:
        return []
    width = TREND_SAMPLE_WIDTHS.get(vreg_id, 1)
    rows = []
    for index in range(0, len(data) // width):
        raw = data[index * width : (index + 1) * width]
        if width == 1:
            invalid = raw[0] in {0x7F, 0xFF}
            integer = int.from_bytes(raw, "little", signed=spec.signed)
        else:
            invalid = raw == b"\xff\xff"
            integer = int.from_bytes(raw, "little", signed=spec.signed)
        value: float | int | None = None if invalid else integer / spec.scale
        if isinstance(value, float) and spec.scale == 1:
            value = int(value)
        rows.append(
            {
                "index": index,
                "time_ref": start_time_ref - index * interval_seconds if interval_seconds else "",
                "value": value,
                "unit": spec.unit,
                "raw": raw.hex(),
            }
        )
    return rows


def _trend_spec(vreg_id: int | None) -> LegacyValue | None:
    if vreg_id is None:
        return None
    return TREND_SAMPLE_SPECS.get(vreg_id) or REGISTER_MAP.get(vreg_id) or LegacyValue(f"vreg_0x{vreg_id:04X}", None, 1)


def _find_decoded_trend(metadata: dict[str, Any], trend_index: int) -> dict[str, Any] | None:
    for trend in metadata.get("trends", []):
        if isinstance(trend, dict) and trend.get("index") == trend_index:
            return trend
    return None


def _find_decoded_interval(trend: dict[str, Any], interval_index: int) -> dict[str, Any] | None:
    for interval in trend.get("intervals", []):
        if isinstance(interval, dict) and interval.get("index") == interval_index:
            return interval
    return None


def _decode_trend_config(raw: bytes) -> dict[str, Any]:
    if len(raw) < 2:
        return {"num_intervals": None, "max_push_samples": None, "intervals": []}
    intervals = []
    for index in range(8):
        offset = 2 + index * 4
        if offset + 4 > len(raw):
            break
        samples = int.from_bytes(raw[offset : offset + 2], "little")
        interval = int.from_bytes(raw[offset + 2 : offset + 4], "little")
        if samples == 0xFFFF and interval == 0xFFFF:
            continue
        intervals.append(
            {
                "index": index,
                "samples": samples,
                "interval_seconds": interval,
            }
        )
    return {
        "num_intervals": raw[0],
        "max_push_samples": raw[1],
        "intervals": intervals,
    }


def _raw_register(registers: dict[int, dict[str, Any]], register_id: int) -> bytes:
    item = registers.get(register_id)
    return bytes.fromhex(str(item["raw"])) if item else b""


def _decode_u16_list(raw: bytes) -> list[int]:
    return [int.from_bytes(raw[index : index + 2], "little") for index in range(0, len(raw) - 1, 2)]


def _decode_u32_list(raw: bytes) -> list[int]:
    return [int.from_bytes(raw[index : index + 4], "little") for index in range(0, len(raw) - 3, 4)]


def _first_u32(raw: bytes) -> int | None:
    return int.from_bytes(raw[:4], "little") if len(raw) >= 4 else None
