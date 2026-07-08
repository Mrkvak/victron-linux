from __future__ import annotations

import json
from dataclasses import dataclass
from importlib import resources
from typing import Any


@dataclass(frozen=True)
class Register:
    id: int
    name: str
    description: str
    type: str
    unit: str | None = None
    scale: float = 1.0
    writable: bool = False
    minimum: float | int | None = None
    maximum: float | int | None = None
    enum: dict[str, str] | None = None
    source: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Register":
        item = dict(data)
        item["id"] = int(str(item["id"]), 16) if isinstance(item["id"], str) else int(item["id"])
        return cls(**item)


def load_registers(product: str = "mppt") -> list[Register]:
    if product != "mppt":
        raise ValueError(f"unknown product metadata set: {product}")
    text = resources.files(__package__).joinpath("mppt_registers.json").read_text()
    data = json.loads(text)
    return [Register.from_dict(item) for item in data["registers"]]


def by_name_or_id(value: str, product: str = "mppt") -> Register:
    registers = load_registers(product)
    normalized = value.lower().replace("-", "_")
    try:
        register_id = int(value, 0)
    except ValueError:
        register_id = None
    for register in registers:
        if register_id is not None and register.id == register_id:
            return register
        if register.name == normalized:
            return register
    raise KeyError(f"unknown register: {value}")
