# Victron BLE Client

Linux Bluetooth CLI and Python library for Victron SmartSolar/MPPT chargers.

The current implementation supports the legacy VictronConnect BLE GATT protocol seen on SmartSolar devices exposing the `306b0001-b081-4037-83dc-e59fcc3cdfd0` service. It can scan, dump services, read live status, read charger settings, and write supported settings with readback verification.

## Status

Implemented:

- BLE scan with readable default output and `--json`.
- GATT service dumping.
- Live SmartSolar status over the legacy `306b...` protocol.
- Charger setting reads over the legacy `306b...` protocol.
- Charger setting writes over the legacy `306b...` protocol.
- Basic history counters with CSV export.
- Live trend sampling with CSV export.
- APK-derived stored trend metadata and targeted stored trend reads via `stored-trends`.
- VE.Direct HEX frame encode/decode and a HEX tunnel path for devices that expose the `00001530/1531/1532-1212-efde-1523-785feabcd123` UUID family.
- Read-before-write, confirmation, write, readback, and mismatch failure for writes.

Known limits:

- Tested on Linux with BlueZ.
- Tested against one paired SmartSolar/MPPT using the `306b...` GATT protocol.
- `history` currently reads exposed day counters such as yield today and max power today. It does not yet fetch the full VictronConnect stored history archive.
- `trends` records live samples taken by this CLI.
- `stored-trends` uses VictronConnect APK metadata for the proprietary trend VREGs. It reads the device's available trend list, retention intervals, and time references, then can request a selected trend/interval and export decoded samples to CSV.
- Phoenix Smart Charger support is not implemented yet.
- Encrypted instant readout is not bypassed or cracked.
- The provided APK extraction script is for local metadata research; do not redistribute third-party APKs unless you have the right to do so.

## Setup

Create a virtual environment and install dependencies:

```bash
python -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
```

For day-to-day local development, you can run without installing the package entry point:

```bash
.venv/bin/python victron-ble.py status AA:BB:CC:DD:EE:FF
```

The direct runner adds `src/` to `sys.path`, so local source edits are picked up immediately.

## Usage

Scan for Victron-like devices:

```bash
.venv/bin/python victron-ble.py scan
```

Get full scan JSON:

```bash
.venv/bin/python victron-ble.py scan --json
```

Pair a device with BlueZ:

```bash
bluetoothctl
```

Inside `bluetoothctl`:

```text
power on
agent KeyboardDisplay
default-agent
scan on
```

Wait until the charger appears, then pair and trust it:

```text
pair AA:BB:CC:DD:EE:FF
trust AA:BB:CC:DD:EE:FF
connect AA:BB:CC:DD:EE:FF
quit
```

Use the PIN printed on the product sticker if present. If no PIN is printed, Victron devices commonly use `000000`. If pairing fails, turn off VictronConnect on nearby phones and retry after power-cycling Bluetooth:

```text
power off
power on
```

Dump GATT services:

```bash
.venv/bin/python victron-ble.py dump-services AA:BB:CC:DD:EE:FF
```

Read live charger status:

```bash
.venv/bin/python victron-ble.py status AA:BB:CC:DD:EE:FF
```

Read status as JSON:

```bash
.venv/bin/python victron-ble.py status AA:BB:CC:DD:EE:FF --json
```

Read charger settings:

```bash
.venv/bin/python victron-ble.py read-settings AA:BB:CC:DD:EE:FF
```

Read history counters:

```bash
.venv/bin/python victron-ble.py history AA:BB:CC:DD:EE:FF
```

Export history counters as CSV:

```bash
.venv/bin/python victron-ble.py history AA:BB:CC:DD:EE:FF --csv history.csv
```

Record live trend samples:

```bash
.venv/bin/python victron-ble.py trends AA:BB:CC:DD:EE:FF --samples 60 --interval 10 --csv trends.csv
```

Choose trend fields:

```bash
.venv/bin/python victron-ble.py trends AA:BB:CC:DD:EE:FF --fields panel_power,panel_voltage,charger_voltage --csv trends.csv
```

Read APK-derived stored trend metadata:

```bash
.venv/bin/python victron-ble.py stored-trends AA:BB:CC:DD:EE:FF
```

Get diagnostics as JSON:

```bash
.venv/bin/python victron-ble.py stored-trends AA:BB:CC:DD:EE:FF --json
```

Request one stored trend interval after metadata shows a valid trend:

```bash
.venv/bin/python victron-ble.py stored-trends AA:BB:CC:DD:EE:FF --trend 0 --interval 0 --csv stored-trend.csv
```

Request more APK-style stored trend pages, for example solar power at the longest retention tier:

```bash
.venv/bin/python victron-ble.py stored-trends AA:BB:CC:DD:EE:FF --trend 2 --interval 3 --pages 20 --csv solar-power.csv
```

If a page occasionally times out over BLE, raise the per-page wait:

```bash
.venv/bin/python victron-ble.py stored-trends AA:BB:CC:DD:EE:FF --trend 2 --interval 3 --pages 20 --page-timeout 3 --csv solar-power.csv
```

Write a setting:

```bash
.venv/bin/python victron-ble.py write-setting AA:BB:CC:DD:EE:FF absorption_voltage 14.0
```

Non-interactive write:

```bash
.venv/bin/python victron-ble.py write-setting AA:BB:CC:DD:EE:FF charge_current_limit 15 --yes
```

## Write Safety

Every write command:

- Reads the current value first.
- Shows the register, current raw value, current decoded value, target raw value, and target decoded value.
- Requires explicit confirmation unless `--yes` is supplied.
- Reads back the register after writing.
- Exits with failure if readback does not match the target raw value.

Changing charger settings can affect battery charging behavior. Know the correct battery profile before writing voltage, current, or equalisation settings.

## Development

Run tests:

```bash
.venv/bin/python -m pytest -q
```

Run compile checks:

```bash
.venv/bin/python -m compileall -q src victron-ble.py
```

Extract candidate metadata from a local VictronConnect APK:

```bash
.venv/bin/python scripts/extract_apk_metadata.py VictronConnect-v6.34.apk
```

The generated candidate file is a review aid, not authoritative metadata.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).

This repository is not affiliated with or endorsed by Victron Energy. Victron product names are used only to describe interoperability.
