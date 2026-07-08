from victron_ble_client.codec import decode_value, encode_value
from victron_ble_client.products import by_name_or_id, load_registers


def test_metadata_loads_writable_registers():
    registers = load_registers()
    assert by_name_or_id("charge_current_limit").writable
    assert by_name_or_id("0x0200").name == "device_mode"
    assert any(register.writable for register in registers)


def test_scaled_encode_decode():
    register = by_name_or_id("charge_current_limit")
    raw = encode_value(register, "15.5")
    assert raw == (155).to_bytes(2, "little")
    assert decode_value(register, raw) == 15.5


def test_enum_decode():
    register = by_name_or_id("device_mode")
    decoded = decode_value(register, b"\x01")
    assert decoded == {"value": 1.0, "label": "Charger on"}
