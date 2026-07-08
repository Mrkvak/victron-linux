from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Callable


def _require_bleak():
    try:
        from bleak import BleakClient, BleakScanner
    except ImportError as exc:
        raise RuntimeError("bleak is required for BLE operations; install with `pip install bleak`") from exc
    return BleakClient, BleakScanner


@dataclass(frozen=True)
class BleDevice:
    address: str
    name: str | None
    rssi: int | None
    advertisement: dict[str, Any]


async def scan(timeout: float = 8.0, victron_only: bool = True) -> list[BleDevice]:
    _client, scanner_cls = _require_bleak()
    devices = await scanner_cls.discover(timeout=timeout, return_adv=True)
    result: list[BleDevice] = []
    for device, adv in devices.values():
        name = device.name or adv.local_name
        text = f"{name or ''} {adv.service_uuids or ''} {adv.manufacturer_data or ''}".lower()
        if victron_only and "victron" not in text and "solar" not in text and "mppt" not in text:
            continue
        result.append(
            BleDevice(
                address=device.address,
                name=name,
                rssi=getattr(adv, "rssi", None),
                advertisement={
                    "local_name": adv.local_name,
                    "service_uuids": list(adv.service_uuids or []),
                    "manufacturer_data": {str(k): v.hex() for k, v in (adv.manufacturer_data or {}).items()},
                    "service_data": {str(k): v.hex() for k, v in (adv.service_data or {}).items()},
                },
            )
        )
    return result


async def dump_services(address: str, timeout: float = 15.0) -> dict[str, Any]:
    client_cls, _scanner = _require_bleak()
    async with client_cls(address, timeout=timeout) as client:
        if hasattr(client, "get_services"):
            services = await client.get_services()
        else:
            services = client.services
        output: dict[str, Any] = {}
        for service in services:
            output[str(service.uuid)] = {
                "description": service.description,
                "characteristics": [
                    {
                        "uuid": str(char.uuid),
                        "description": char.description,
                        "properties": list(char.properties),
                        "handle": getattr(char, "handle", None),
                    }
                    for char in service.characteristics
                ],
            }
        return output


class BleGattTransport:
    def __init__(self, address: str, tx_uuid: str, rx_uuid: str, timeout: float = 15.0) -> None:
        client_cls, _scanner = _require_bleak()
        self.address = address
        self.tx_uuid = tx_uuid
        self.rx_uuid = rx_uuid
        self.timeout = timeout
        self.client = client_cls(address, timeout=timeout)

    async def __aenter__(self) -> "BleGattTransport":
        await self.client.connect()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.client.disconnect()

    async def start_notify(self, callback: Callable[[bytes], None]) -> None:
        def _callback(_sender: int, data: bytearray) -> None:
            callback(bytes(data))

        await self.client.start_notify(self.rx_uuid, _callback)

    async def stop_notify(self) -> None:
        await self.client.stop_notify(self.rx_uuid)

    async def write(self, data: bytes) -> None:
        await self.client.write_gatt_char(self.tx_uuid, data, response=True)


def run(coro):
    return asyncio.run(coro)
