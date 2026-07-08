from victron_ble_client import ble
from victron_ble_client.cli import _format_samples, _format_scan_results, _format_settings, _format_status


def test_format_scan_results_empty():
    assert _format_scan_results([]) == "No matching BLE devices found."


def test_format_scan_results_table():
    devices = [
        ble.BleDevice(
            address="AA:BB:CC:DD:EE:FF",
            name="SmartSolar MPPT",
            rssi=-61,
            advertisement={
                "local_name": "SmartSolar MPPT",
                "service_uuids": ["00001530-1212-efde-1523-785feabcd123"],
                "manufacturer_data": {"737": "0102"},
                "service_data": {},
            },
        )
    ]

    output = _format_scan_results(devices)

    assert "AA:BB:CC:DD:EE:FF" in output
    assert "SmartSolar MPPT" in output
    assert "mfg 737" in output
    assert "--json" in output


def test_format_status_table():
    output = _format_status(
        {
            "panel_power": {"decoded": 20.0, "unit": "W", "register": "0xEDBC", "raw": "d0070000"},
            "panel_voltage": {"decoded": 15.87, "unit": "V", "register": "0xEDBB", "raw": "3306"},
        }
    )

    assert "panel_power" in output
    assert "20" in output
    assert "W" in output
    assert "0xEDBC" in output


def test_format_settings_table_from_legacy_dict():
    output = _format_settings(
        {
            "charge_current_limit": {"decoded": 15.0, "unit": "A", "register": "0xEDF0", "raw": "9600"},
            "float_voltage": {"decoded": 13.5, "unit": "V", "register": "0xEDF6", "raw": "4605"},
        }
    )

    assert "charge_current_limit" in output
    assert "15" in output
    assert "A" in output
    assert "0xEDF0" in output


def test_format_samples_table():
    output = _format_samples(
        [
            {
                "timestamp": "2026-07-08T12:00:00+00:00",
                "panel_power": 20.5,
                "panel_voltage": 16.2,
            }
        ]
    )

    assert "timestamp" in output
    assert "panel_power" in output
    assert "20.5" in output
