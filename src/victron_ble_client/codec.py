from __future__ import annotations

from .products import Register


TYPE_WIDTHS = {
    "un8": 1,
    "sn8": 1,
    "un16": 2,
    "sn16": 2,
    "un32": 4,
    "sn32": 4,
}


def decode_value(register: Register, raw: bytes) -> object:
    if register.type == "string":
        return raw.rstrip(b"\x00").decode("ascii", errors="replace")
    signed = register.type.startswith("sn")
    if register.type not in TYPE_WIDTHS:
        return raw.hex()
    value = int.from_bytes(raw[: TYPE_WIDTHS[register.type]], "little", signed=signed)
    decoded = value * register.scale
    if register.enum and str(value) in register.enum:
        return {"value": decoded, "label": register.enum[str(value)]}
    return decoded


def encode_value(register: Register, value: str) -> bytes:
    if register.type == "string":
        return value.encode("ascii") + b"\x00"
    if register.type not in TYPE_WIDTHS:
        raise ValueError(f"unsupported writable type: {register.type}")
    number = float(value)
    if register.minimum is not None and number < register.minimum:
        raise ValueError(f"{register.name} below minimum {register.minimum}")
    if register.maximum is not None and number > register.maximum:
        raise ValueError(f"{register.name} above maximum {register.maximum}")
    raw_number = round(number / register.scale)
    signed = register.type.startswith("sn")
    return int(raw_number).to_bytes(TYPE_WIDTHS[register.type], "little", signed=signed)
