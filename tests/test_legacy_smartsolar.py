from victron_ble_client.legacy_smartsolar import make_legacy_read_frame, make_legacy_write_frame, parse_legacy_values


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


def test_legacy_read_write_frames():
    assert make_legacy_read_frame(0xEDF6).hex() == "05038119edf6"
    assert make_legacy_write_frame(0xEDF6, bytes.fromhex("a005")).hex() == "06038219edf642a005"
