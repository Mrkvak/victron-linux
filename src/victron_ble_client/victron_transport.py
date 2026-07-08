from __future__ import annotations

from dataclasses import dataclass

from .ble import BleGattTransport


VICTRON_SERVICE_UUID = "00001530-1212-efde-1523-785feabcd123"
VICTRON_RX_UUID = "00001531-1212-efde-1523-785feabcd123"
VICTRON_TX_UUID = "00001532-1212-efde-1523-785feabcd123"


@dataclass(frozen=True)
class VictronBleUuids:
    service: str = VICTRON_SERVICE_UUID
    rx: str = VICTRON_RX_UUID
    tx: str = VICTRON_TX_UUID


def make_transport(address: str, uuids: VictronBleUuids | None = None, timeout: float = 15.0) -> BleGattTransport:
    selected = uuids or VictronBleUuids()
    return BleGattTransport(address, tx_uuid=selected.tx, rx_uuid=selected.rx, timeout=timeout)
