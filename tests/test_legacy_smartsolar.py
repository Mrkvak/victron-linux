from victron_ble_client.legacy_smartsolar import (
    decode_stored_trends_metadata,
    decode_trend_samples,
    make_legacy_read_frame,
    make_legacy_write_frame,
    make_trend_push_data_request,
    parse_legacy_register_values,
    parse_legacy_values,
)


def test_parse_legacy_smartsolar_values():
    data = bytes.fromhex(
        "080319ed8f420f00"
        "080319ed8d423805"
        "080319edbc4434080000"
        "080319edbb42b506"
        "08031902004101"
    )

    values = parse_legacy_values(data)

    assert values["battery_current"]["decoded"] == 1.5
    assert values["charger_voltage"]["decoded"] == 13.36
    assert values["panel_power"]["decoded"] == 21.0
    assert values["panel_voltage"]["decoded"] == 17.17
    assert values["device_mode"]["decoded"] == 1


def test_parse_legacy_smartsolar_settings():
    data = bytes.fromhex(
        "080319edf0429600"
        "080319edf7429a05"
        "080319edf6424605"
        "080319edf442dc05"
    )

    values = parse_legacy_values(data)

    assert values["charge_current_limit"]["decoded"] == 15.0
    assert values["absorption_voltage"]["decoded"] == 14.34
    assert values["float_voltage"]["decoded"] == 13.5
    assert values["equalisation_voltage"]["decoded"] == 15.0


def test_parse_legacy_smartsolar_history():
    data = bytes.fromhex(
        "080319edd3427b00"
        "080319edd2422a00"
    )

    values = parse_legacy_values(data)

    assert values["yield_today"]["decoded"] == 1.23
    assert values["max_power_today"]["decoded"] == 42


def test_legacy_read_write_frames():
    assert make_legacy_read_frame(0xEDF6).hex() == "05038119edf6"
    assert make_legacy_write_frame(0xEDF6, bytes.fromhex("a005")).hex() == "06038219edf642a005"


def test_parse_unknown_legacy_register_values():
    values = parse_legacy_register_values(bytes.fromhex("080319ec5d44eeee8aec"))

    assert values[0xEC5D]["raw"] == "eeee8aec"


def test_parse_extended_legacy_register_values():
    values = parse_legacy_register_values(
        bytes.fromhex(
            "080319ec5d5089ecbbed8aec88ec8ded8fedffffffff"
            "080319ec4a5822043878000100ef001e0020012c0170080807ffffffffffffffffffffffffffffffff"
        )
    )

    assert values[0xEC5D]["raw"] == "89ecbbed8aec88ec8ded8fedffffffff"
    assert values[0xEC4A]["raw"] == "043878000100ef001e0020012c0170080807ffffffffffffffffffffffffffffffff"


def test_stored_trend_metadata_decoder():
    registers = {
        0xEC5D: {"raw": "89ecbbed8aec88ec8ded8fedffffffff"},
        0xEC4A: {"raw": "043878000100ef001e0020012c0170080807ffffffffffffffffffffffffffffffff"},
        0xEC52: {"raw": "c0d4ce0348d4ce032ab8ce03d865cd03ffffffffffffffffffffffffffffffff"},
        0xEC5A: {"raw": "e8030000"},
    }

    metadata = decode_stored_trends_metadata(registers)

    assert metadata["available_vregs"] == ["0xEC89", "0xEDBB", "0xEC8A", "0xEC88", "0xED8D", "0xED8F"]
    assert metadata["last_time_ref"] == 1000
    assert metadata["trends"][0]["name"] == "dc_output_current_trend"
    assert metadata["trends"][0]["num_intervals"] == 4
    assert metadata["trends"][0]["max_push_samples"] == 56
    assert metadata["trends"][0]["intervals"][0]["samples"] == 120
    assert metadata["trends"][0]["intervals"][0]["interval_seconds"] == 1
    assert metadata["trends"][0]["intervals"][3]["samples"] == 2160
    assert metadata["trends"][0]["intervals"][3]["interval_seconds"] == 1800


def test_trend_request_and_sample_decode():
    assert make_trend_push_data_request(2, 0x01020304).hex() == "020403020101"

    samples = decode_trend_samples(bytes.fromhex("10002000ffff"), 0xEC8A, 1000, 60)

    assert samples[0]["value"] == 16
    assert samples[1]["value"] == 32
    assert samples[2]["value"] is None
