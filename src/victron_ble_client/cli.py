from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import NoReturn

from . import ble
from .codec import decode_value, encode_value
from .legacy_smartsolar import SERVICE_UUID as LEGACY_SMARTSOLAR_SERVICE_UUID
from .legacy_smartsolar import LegacySmartSolarClient
from .products import by_name_or_id, load_registers
from .state import DeviceRecord, DeviceStore
from .vedirect_hex import HexSession
from .victron_transport import VictronBleUuids, make_transport


def _print_json(value: object) -> None:
    print(json.dumps(value, indent=2, sort_keys=True))


def _format_scan_results(devices: list[ble.BleDevice]) -> str:
    if not devices:
        return "No matching BLE devices found."

    rows = []
    for index, device in enumerate(devices, start=1):
        adv = device.advertisement
        services = adv.get("service_uuids") or []
        manufacturer_data = adv.get("manufacturer_data") or {}
        service_data = adv.get("service_data") or {}
        hints = []
        if services:
            hints.append(f"{len(services)} svc")
        if manufacturer_data:
            hints.append(f"mfg {', '.join(sorted(manufacturer_data))}")
        if service_data:
            hints.append(f"data {', '.join(sorted(service_data))}")
        rows.append(
            {
                "#": str(index),
                "address": device.address,
                "rssi": str(device.rssi) if device.rssi is not None else "-",
                "name": device.name or adv.get("local_name") or "(unknown)",
                "hints": "; ".join(hints) if hints else "-",
            }
        )

    columns = [
        ("#", "#"),
        ("Address", "address"),
        ("RSSI", "rssi"),
        ("Name", "name"),
        ("Advertisement", "hints"),
    ]
    widths = {
        key: max(len(label), *(len(row[key]) for row in rows))
        for label, key in columns
    }
    lines = [
        "  ".join(label.ljust(widths[key]) for label, key in columns),
        "  ".join("-" * widths[key] for _label, key in columns),
    ]
    for row in rows:
        lines.append("  ".join(row[key].ljust(widths[key]) for _label, key in columns))
    lines.extend(
        [
            "",
            "Pair with:   bluetoothctl",
            "Inspect with: victron-ble dump-services <address>",
            "Use --json for full advertisement details.",
        ]
    )
    return "\n".join(lines)


def _display_value(value: object, unit: str | None = None) -> str:
    if isinstance(value, dict) and "label" in value:
        value = f"{value['value']} ({value['label']})"
    if isinstance(value, float):
        value = f"{value:.3f}".rstrip("0").rstrip(".")
    text = str(value)
    return f"{text} {unit}" if unit else text


def _format_rows(rows: list[dict[str, object]], empty_message: str) -> str:
    if not rows:
        return empty_message

    columns = [
        ("Name", "name"),
        ("Value", "value"),
        ("Unit", "unit"),
        ("Register", "register"),
        ("Raw", "raw"),
        ("Notes", "notes"),
    ]
    normalized = []
    for row in rows:
        normalized.append({key: str(row.get(key) or "") for _label, key in columns})
    widths = {
        key: max(len(label), *(len(row[key]) for row in normalized))
        for label, key in columns
    }
    lines = [
        "  ".join(label.ljust(widths[key]) for label, key in columns),
        "  ".join("-" * widths[key] for _label, key in columns),
    ]
    for row in normalized:
        lines.append("  ".join(row[key].ljust(widths[key]) for _label, key in columns))
    return "\n".join(lines)


def _format_status(output: dict[str, dict[str, object]]) -> str:
    rows = []
    for name, item in output.items():
        if "error" in item:
            rows.append({"name": name, "notes": item["error"]})
            continue
        rows.append(
            {
                "name": name,
                "value": _display_value(item.get("decoded")),
                "unit": item.get("unit"),
                "register": item.get("register"),
                "raw": item.get("raw"),
            }
        )
    return _format_rows(rows, "No status values received.")


def _format_settings(output: list[dict[str, object]] | dict[str, dict[str, object]]) -> str:
    rows = []
    if isinstance(output, dict):
        iterable = []
        for name, item in output.items():
            merged = {"name": name, **item}
            iterable.append(merged)
    else:
        iterable = output

    for item in iterable:
        name = str(item.get("name") or item.get("register") or "")
        notes = []
        if item.get("writable"):
            notes.append("writable")
        if "error" in item:
            notes.append(str(item["error"]))
        rows.append(
            {
                "name": name,
                "value": _display_value(item.get("decoded")),
                "unit": item.get("unit"),
                "register": item.get("id") or item.get("register"),
                "raw": item.get("raw"),
                "notes": ", ".join(notes),
            }
        )
    return _format_rows(rows, "No settings received.")


def _format_write_summary(summary: dict[str, object]) -> str:
    rows = [
        {
            "name": str(summary["register"]),
            "value": _display_value(summary["current_decoded"]),
            "unit": summary.get("unit"),
            "register": summary["id"],
            "raw": summary["current_raw"],
            "notes": "current",
        },
        {
            "name": str(summary["register"]),
            "value": _display_value(summary["target_decoded"]),
            "unit": summary.get("unit"),
            "register": summary["id"],
            "raw": summary["target_raw"],
            "notes": "target",
        },
    ]
    return _format_rows(rows, "No write summary.")


def _die(message: str) -> NoReturn:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(2)


async def cmd_scan(args: argparse.Namespace) -> None:
    devices = await ble.scan(args.timeout, victron_only=not args.all)
    store = DeviceStore()
    for device in devices:
        store.upsert(DeviceRecord(address=device.address, name=device.name, metadata={"advertisement": device.advertisement}))
    if args.json:
        _print_json([device.__dict__ for device in devices])
    else:
        print(_format_scan_results(devices))


async def cmd_dump_services(args: argparse.Namespace) -> None:
    service_map = await ble.dump_services(args.address, args.timeout)
    records = DeviceStore().load()
    record = records.get(args.address, DeviceRecord(address=args.address))
    record.last_service_map = service_map
    DeviceStore().upsert(record)
    _print_json(service_map)


async def _session(address: str, args: argparse.Namespace) -> HexSession:
    uuids = VictronBleUuids(service=args.service_uuid, rx=args.rx_uuid, tx=args.tx_uuid)
    transport = make_transport(address, uuids=uuids, timeout=args.timeout)
    return HexSession(transport, timeout=args.hex_timeout, retries=args.retries)


async def cmd_read_setting(args: argparse.Namespace) -> None:
    register = by_name_or_id(args.setting)
    async with make_transport(args.address, VictronBleUuids(args.service_uuid, args.rx_uuid, args.tx_uuid), args.timeout) as transport:
        async with HexSession(transport, timeout=args.hex_timeout, retries=args.retries) as session:
            response = await session.get_register(register.id)
    _print_json(
        {
            "register": register.name,
            "id": f"0x{register.id:04X}",
            "raw": response.value.hex(),
            "decoded": decode_value(register, response.value),
            "unit": register.unit,
        }
    )


async def cmd_read_settings(args: argparse.Namespace) -> None:
    if not args.force_hex:
        service_map = await ble.dump_services(args.address, args.timeout)
        if LEGACY_SMARTSOLAR_SERVICE_UUID in service_map:
            output = await LegacySmartSolarClient(args.address, timeout=args.timeout).read_settings(duration=args.duration)
            if args.json:
                _print_json(output)
            else:
                print(_format_settings(output))
            return

    output = []
    async with make_transport(args.address, VictronBleUuids(args.service_uuid, args.rx_uuid, args.tx_uuid), args.timeout) as transport:
        async with HexSession(transport, timeout=args.hex_timeout, retries=args.retries) as session:
            for register in load_registers():
                try:
                    response = await session.get_register(register.id)
                except Exception as exc:
                    output.append({"register": register.name, "id": f"0x{register.id:04X}", "error": str(exc)})
                    continue
                output.append(
                    {
                        "register": register.name,
                        "id": f"0x{register.id:04X}",
                        "raw": response.value.hex(),
                        "decoded": decode_value(register, response.value),
                        "writable": register.writable,
                        "unit": register.unit,
                    }
                )
    if args.json:
        _print_json(output)
    else:
        print(_format_settings(output))


async def cmd_write_setting(args: argparse.Namespace) -> None:
    register = by_name_or_id(args.setting)
    if not register.writable:
        _die(f"{register.name} (0x{register.id:04X}) is not marked writable")
    target = encode_value(register, args.value)

    if not args.force_hex:
        service_map = await ble.dump_services(args.address, args.timeout)
        if LEGACY_SMARTSOLAR_SERVICE_UUID in service_map:
            before = await LegacySmartSolarClient(args.address, timeout=args.timeout).read_register(register.id, duration=args.duration)
            if before is None:
                _die(f"could not read current value for {register.name} (0x{register.id:04X}); refusing to write")
            current_decoded = before["decoded"]
            target_decoded = decode_value(register, target)
            summary = {
                "register": register.name,
                "id": f"0x{register.id:04X}",
                "current_raw": before["raw"],
                "current_decoded": current_decoded,
                "target_raw": target.hex(),
                "target_decoded": target_decoded,
                "unit": before.get("unit") or register.unit,
            }
            if args.json:
                _print_json(summary)
            else:
                print(_format_write_summary(summary))
            if not args.yes and not args.non_interactive:
                answer = input("Write this setting? Type 'yes' to continue: ")
                if answer.strip().lower() != "yes":
                    _die("write cancelled")
            elif args.non_interactive and not args.yes:
                _die("--non-interactive requires --yes for writes")

            client = LegacySmartSolarClient(args.address, timeout=args.timeout)
            await client.write_register(register.id, target, duration=0.75)
            after = await LegacySmartSolarClient(args.address, timeout=args.timeout).read_register(register.id, duration=args.duration)
            if after is None:
                _die(f"write sent, but readback for {register.name} (0x{register.id:04X}) was not received")
            if after["raw"].lower() != target.hex():
                _print_json({"status": "mismatch", "expected_raw": target.hex(), "actual_raw": after["raw"], "actual_decoded": after["decoded"]})
                raise SystemExit(1)
            result = {"status": "ok", "readback_raw": after["raw"], "readback_decoded": after["decoded"], "unit": after.get("unit")}
            if args.json:
                _print_json(result)
            else:
                print()
                print(f"Write verified: {register.name} = {_display_value(result['readback_decoded'], result.get('unit'))}")
            return

    async with make_transport(args.address, VictronBleUuids(args.service_uuid, args.rx_uuid, args.tx_uuid), args.timeout) as transport:
        async with HexSession(transport, timeout=args.hex_timeout, retries=args.retries) as session:
            before = await session.get_register(register.id)
            current_decoded = decode_value(register, before.value)
            target_decoded = decode_value(register, target)
            summary = {
                "register": register.name,
                "id": f"0x{register.id:04X}",
                "current_raw": before.value.hex(),
                "current_decoded": current_decoded,
                "target_raw": target.hex(),
                "target_decoded": target_decoded,
                "unit": register.unit,
            }
            if args.json:
                _print_json(summary)
            else:
                print(_format_write_summary(summary))
            if not args.yes and not args.non_interactive:
                answer = input("Write this setting? Type 'yes' to continue: ")
                if answer.strip().lower() != "yes":
                    _die("write cancelled")
            elif args.non_interactive and not args.yes:
                _die("--non-interactive requires --yes for writes")
            await session.set_register(register.id, target)
            after = await session.get_register(register.id)
    if after.value != target:
        _print_json({"status": "mismatch", "expected_raw": target.hex(), "actual_raw": after.value.hex()})
        raise SystemExit(1)
    result = {"status": "ok", "readback_raw": after.value.hex(), "readback_decoded": decode_value(register, after.value), "unit": register.unit}
    if args.json:
        _print_json(result)
    else:
        print()
        print(f"Write verified: {register.name} = {_display_value(result['readback_decoded'], register.unit)}")


async def cmd_status(args: argparse.Namespace) -> None:
    if not args.force_hex:
        service_map = await ble.dump_services(args.address, args.timeout)
        if LEGACY_SMARTSOLAR_SERVICE_UUID in service_map:
            output = await LegacySmartSolarClient(args.address, timeout=args.timeout).read_status(duration=args.duration)
            if args.json:
                _print_json(output)
            else:
                print(_format_status(output))
            return

    candidates = [
        "product_id",
        "model_name",
        "serial_number",
        "device_state",
        "device_mode",
        "charger_error_code",
        "charger_voltage",
        "charger_current",
        "panel_power",
        "panel_voltage",
        "panel_current",
        "tracker_mode",
        "yield_today",
        "max_power_today",
    ]
    output = {}
    async with make_transport(args.address, VictronBleUuids(args.service_uuid, args.rx_uuid, args.tx_uuid), args.timeout) as transport:
        async with HexSession(transport, timeout=args.hex_timeout, retries=args.retries) as session:
            for name in candidates:
                register = by_name_or_id(name)
                try:
                    response = await session.get_register(register.id)
                    output[name] = {
                        "register": f"0x{register.id:04X}",
                        "raw": response.value.hex(),
                        "decoded": decode_value(register, response.value),
                        "unit": register.unit,
                    }
                except Exception as exc:
                    output[name] = {"error": str(exc)}
    if args.json:
        _print_json(output)
    else:
        print(_format_status(output))


async def cmd_dump_raw(args: argparse.Namespace) -> None:
    async with make_transport(args.address, VictronBleUuids(args.service_uuid, args.rx_uuid, args.tx_uuid), args.timeout) as transport:
        def show(data: bytes) -> None:
            print(data.hex())

        await transport.start_notify(show)
        await asyncio.sleep(args.duration)
        await transport.stop_notify()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="victron-ble")
    parser.add_argument("--timeout", type=float, default=15.0)
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan")
    scan.add_argument("--timeout", type=float, default=8.0)
    scan.add_argument("--all", action="store_true", help="show all BLE devices, not only Victron-like advertisements")
    scan.add_argument("--json", action="store_true", help="output full scan results as JSON")
    scan.set_defaults(func=cmd_scan)

    dump = sub.add_parser("dump-services")
    dump.add_argument("address")
    dump.set_defaults(func=cmd_dump_services)

    raw = sub.add_parser("dump-raw")
    _add_session_args(raw)
    raw.add_argument("address")
    raw.add_argument("--duration", type=float, default=10.0)
    raw.set_defaults(func=cmd_dump_raw)

    status = sub.add_parser("status")
    _add_session_args(status)
    status.add_argument("address")
    status.add_argument("--duration", type=float, default=8.0, help="seconds to collect legacy SmartSolar notifications")
    status.add_argument("--force-hex", action="store_true", help="force VE.Direct HEX tunnel instead of auto-detecting legacy GATT")
    status.add_argument("--json", action="store_true", help="output full status as JSON")
    status.set_defaults(func=cmd_status)

    read_all = sub.add_parser("read-settings")
    _add_session_args(read_all)
    read_all.add_argument("address")
    read_all.add_argument("--duration", type=float, default=5.0, help="seconds to collect legacy SmartSolar setting notifications")
    read_all.add_argument("--force-hex", action="store_true", help="force VE.Direct HEX tunnel instead of auto-detecting legacy GATT")
    read_all.add_argument("--json", action="store_true", help="output full settings as JSON")
    read_all.set_defaults(func=cmd_read_settings)

    read_one = sub.add_parser("read-setting")
    _add_session_args(read_one)
    read_one.add_argument("address")
    read_one.add_argument("setting")
    read_one.set_defaults(func=cmd_read_setting)

    write = sub.add_parser("write-setting")
    _add_session_args(write)
    write.add_argument("address")
    write.add_argument("setting")
    write.add_argument("value")
    write.add_argument("--yes", action="store_true")
    write.add_argument("--non-interactive", action="store_true")
    write.add_argument("--duration", type=float, default=2.0, help="seconds to wait for legacy SmartSolar readback notifications")
    write.add_argument("--force-hex", action="store_true", help="force VE.Direct HEX tunnel instead of auto-detecting legacy GATT")
    write.add_argument("--json", action="store_true", help="output write summary/result as JSON")
    write.set_defaults(func=cmd_write_setting)
    return parser


def _add_session_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--service-uuid", default="00001530-1212-efde-1523-785feabcd123")
    parser.add_argument("--rx-uuid", default="00001531-1212-efde-1523-785feabcd123")
    parser.add_argument("--tx-uuid", default="00001532-1212-efde-1523-785feabcd123")
    parser.add_argument("--hex-timeout", type=float, default=3.0)
    parser.add_argument("--retries", type=int, default=1)


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    try:
        asyncio.run(args.func(args))
    except KeyboardInterrupt:
        raise SystemExit(130)


if __name__ == "__main__":
    main()
