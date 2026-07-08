from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


def default_state_path() -> Path:
    return Path.home() / ".local" / "state" / "victron-ble-client" / "devices.json"


@dataclass
class DeviceRecord:
    address: str
    product_id: str | None = None
    firmware: str | None = None
    app_version: str | None = None
    last_service_map: dict[str, Any] | None = None
    instant_readout_key: str | None = None
    name: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class DeviceStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_state_path()

    def load(self) -> dict[str, DeviceRecord]:
        if not self.path.exists():
            return {}
        data = json.loads(self.path.read_text())
        return {address: DeviceRecord(**record) for address, record in data.items()}

    def save(self, records: dict[str, DeviceRecord]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({k: asdict(v) for k, v in records.items()}, indent=2, sort_keys=True) + "\n")

    def upsert(self, record: DeviceRecord) -> None:
        records = self.load()
        records[record.address] = record
        self.save(records)
