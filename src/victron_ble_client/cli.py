from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import NoReturn

from . import ble
from .codec import decode_value, encode_value
from .legacy_smartsolar import LegacyServiceNotFound, LegacySmartSolarClient
from .legacy_smartsolar import decode_trend_samples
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


def _format_samples(samples: list[dict[str, object]]) -> str:
    if not samples:
        return "No trend samples received."
    keys = ["timestamp"]
    for sample in samples:
        for key in sample:
            if key not in keys:
                keys.append(key)
    rows = [{key: sample.get(key, "") for key in keys} for sample in samples]
    columns = [(key, key) for key in keys]
    widths = {
        key: max(len(label), *(len(str(row[key])) for row in rows))
        for label, key in columns
    }
    lines = [
        "  ".join(label.ljust(widths[key]) for label, key in columns),
        "  ".join("-" * widths[key] for _label, key in columns),
    ]
    for row in rows:
        lines.append("  ".join(str(row[key]).ljust(widths[key]) for _label, key in columns))
    return "\n".join(lines)


def _format_stored_trends(metadata: dict[str, object]) -> str:
    trends = metadata.get("trends") or []
    if not isinstance(trends, list) or not trends:
        return "No stored trend metadata received."
    rows = []
    for trend in trends:
        if not isinstance(trend, dict):
            continue
        for interval in trend.get("intervals") or []:
            rows.append(
                {
                    "name": trend.get("name") or "",
                    "value": f"{interval.get('samples')} samples",
                    "unit": f"{interval.get('interval_seconds')}s",
                    "register": trend.get("vreg") or "",
                    "raw": "",
                    "notes": f"trend {trend.get('index')}, interval {interval.get('index')}, time_ref {interval.get('time_ref')}",
                }
            )
    return _format_rows(rows, "No stored trend metadata received.")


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


def _write_dict_csv(path: str, rows: list[dict[str, object]]) -> None:
    if not rows:
        Path(path).write_text("")
        return
    fieldnames: list[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with Path(path).open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _value_rows(values: dict[str, dict[str, object]]) -> list[dict[str, object]]:
    rows = []
    for name, item in values.items():
        rows.append(
            {
                "name": name,
                "value": item.get("decoded"),
                "unit": item.get("unit"),
                "register": item.get("register"),
                "raw": item.get("raw"),
            }
        )
    return rows


def _flatten_status(timestamp: str, values: dict[str, dict[str, object]], fields: list[str]) -> dict[str, object]:
    row: dict[str, object] = {"timestamp": timestamp}
    for field in fields:
        item = values.get(field)
        row[field] = "" if item is None else item.get("decoded", "")
    return row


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
        try:
            output = await LegacySmartSolarClient(args.address, timeout=args.timeout).read_settings(duration=args.duration)
        except LegacyServiceNotFound:
            pass
        else:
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
        client = LegacySmartSolarClient(args.address, timeout=args.timeout)
        try:
            before = await client.read_register(register.id, duration=args.duration)
        except LegacyServiceNotFound:
            pass
        else:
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

            after = await client.write_register(register.id, target, duration=args.duration)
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


async def cmd_history(args: argparse.Namespace) -> None:
    if not args.force_hex:
        try:
            output = await LegacySmartSolarClient(args.address, timeout=args.timeout).read_history(duration=args.duration)
        except LegacyServiceNotFound:
            pass
        else:
            rows = _value_rows(output)
            if args.csv:
                _write_dict_csv(args.csv, rows)
            if args.json:
                _print_json(output)
            elif not args.csv:
                print(_format_settings(output))
            else:
                print(f"Wrote {len(rows)} history row(s) to {args.csv}")
            return

    candidates = ["yield_today", "max_power_today"]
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
    rows = _value_rows({key: value for key, value in output.items() if "error" not in value})
    if args.csv:
        _write_dict_csv(args.csv, rows)
    if args.json:
        _print_json(output)
    elif not args.csv:
        print(_format_settings(output))
    else:
        print(f"Wrote {len(rows)} history row(s) to {args.csv}")


async def _legacy_trend_samples(args: argparse.Namespace, fields: list[str]) -> list[dict[str, object]]:
    client = LegacySmartSolarClient(args.address, timeout=args.timeout)
    samples: list[dict[str, object]] = []
    while len(samples) < args.samples:
        collected_before = len(samples)
        try:
            async with client.status_stream():
                while len(samples) < args.samples:
                    timestamp = datetime.now(timezone.utc).isoformat()
                    values = await client.sample_status(args.sample_duration)
                    samples.append(_flatten_status(timestamp, values, fields))
                    if len(samples) < args.samples:
                        await asyncio.sleep(args.interval)
        except LegacyServiceNotFound:
            raise
        except Exception:
            # Connection dropped mid-run; reconnect and continue, but give up
            # if a whole session produced no samples.
            if len(samples) == collected_before:
                raise
    return samples


async def cmd_trends(args: argparse.Namespace) -> None:
    fields = [field.strip() for field in args.fields.split(",") if field.strip()]
    if not args.force_hex:
        try:
            samples = await _legacy_trend_samples(args, fields)
        except LegacyServiceNotFound:
            pass
        else:
            _output_trend_samples(args, samples)
            return

    samples = []
    for index in range(args.samples):
        timestamp = datetime.now(timezone.utc).isoformat()
        values = {}
        async with make_transport(args.address, VictronBleUuids(args.service_uuid, args.rx_uuid, args.tx_uuid), args.timeout) as transport:
            async with HexSession(transport, timeout=args.hex_timeout, retries=args.retries) as session:
                for name in fields:
                    register = by_name_or_id(name)
                    try:
                        response = await session.get_register(register.id)
                        values[name] = {"decoded": decode_value(register, response.value), "unit": register.unit}
                    except Exception:
                        values[name] = {"decoded": "", "unit": None}
        samples.append(_flatten_status(timestamp, values, fields))
        if index + 1 < args.samples:
            await asyncio.sleep(args.interval)

    _output_trend_samples(args, samples)


def _output_trend_samples(args: argparse.Namespace, samples: list[dict[str, object]]) -> None:
    if args.csv:
        _write_dict_csv(args.csv, samples)
    if args.json:
        _print_json(samples)
    elif not args.csv:
        print(_format_samples(samples))
    else:
        print(f"Wrote {len(samples)} trend sample(s) to {args.csv}")


async def cmd_stored_trends(args: argparse.Namespace) -> None:
    if args.force_hex:
        _die("stored-trends is currently implemented for the legacy SmartSolar BLE GATT service only")

    if args.trend is None:
        client = LegacySmartSolarClient(args.address, timeout=args.timeout)
        metadata = await client.read_stored_trends_metadata(duration=args.duration)
        if args.csv:
            rows = []
            for trend in metadata.get("trends", []):
                for interval in trend.get("intervals", []):
                    rows.append(
                        {
                            "trend": trend.get("index"),
                            "vreg": trend.get("vreg"),
                            "name": trend.get("name"),
                            "interval_index": interval.get("index"),
                            "samples": interval.get("samples"),
                            "interval_seconds": interval.get("interval_seconds"),
                            "time_ref": interval.get("time_ref"),
                        }
                    )
            _write_dict_csv(args.csv, rows)
        if args.json:
            _print_json(metadata)
        elif not args.csv:
            print(_format_stored_trends(metadata))
        else:
            print(f"Wrote stored trend metadata to {args.csv}")
        return

    if args.interval_index is None:
        _die("--interval is required when --trend is used")
    if not 0 <= args.trend <= 7 or not 0 <= args.interval_index <= 7:
        _die("--trend and --interval must be from 0 to 7")
    if args.pages < 1:
        _die("--pages must be at least 1")

    try:
        trend_result = await LegacySmartSolarClient(args.address, timeout=args.timeout).read_stored_trend_pages(
            args.trend,
            args.interval_index,
            args.time_ref,
            args.pages,
            metadata_duration=args.duration,
            page_timeout=args.page_timeout,
        )
    except ValueError as exc:
        _die(str(exc))

    metadata = trend_result["metadata"]
    trend = _find_trend(metadata, args.trend)
    if trend is None:
        _die(f"trend {args.trend} was not reported by the device")
    interval_info = _find_interval(trend, args.interval_index)
    if interval_info is None:
        _die(f"interval {args.interval_index} was not reported for trend {args.trend}")

    replies = trend_result["replies"]
    samples = []
    for reply in replies:
        reply_time_ref = int(reply.get("time_ref") or trend_result["time_ref"])
        if not reply.get("data_raw") or reply.get("interval_seconds") is None:
            continue
        vreg_text = trend.get("vreg")
        vreg_id = int(str(vreg_text), 16) if vreg_text else None
        page_samples = decode_trend_samples(
            bytes.fromhex(str(reply["data_raw"])),
            vreg_id,
            reply_time_ref,
            int(reply.get("interval_seconds") or interval_info.get("interval_seconds") or 0),
        )
        samples.extend(page_samples)
    result = {
        "metadata": metadata,
        "request": {"trend": args.trend, "interval_index": args.interval_index, "time_ref": trend_result["time_ref"], "pages": args.pages},
        "replies": replies,
        "reply": replies[-1] if replies else {},
        "samples": samples,
    }
    last_reply = replies[-1] if replies else {}
    if args.csv:
        _write_dict_csv(args.csv, samples or [last_reply])
    if args.json:
        _print_json(result)
    elif samples and not args.csv:
        print(_format_samples(samples))
    elif not args.csv:
        print(_format_samples([last_reply]))
    else:
        print(f"Wrote {len(samples) if samples else 1} stored trend row(s) to {args.csv}")


async def cmd_status(args: argparse.Namespace) -> None:
    if not args.force_hex:
        try:
            output = await LegacySmartSolarClient(args.address, timeout=args.timeout).read_status(duration=args.duration)
        except LegacyServiceNotFound:
            pass
        else:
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

    history = sub.add_parser("history")
    _add_session_args(history)
    history.add_argument("address")
    history.add_argument("--duration", type=float, default=3.0, help="seconds to wait for legacy SmartSolar history replies")
    history.add_argument("--force-hex", action="store_true", help="force VE.Direct HEX tunnel instead of auto-detecting legacy GATT")
    history.add_argument("--json", action="store_true", help="output history values as JSON")
    history.add_argument("--csv", help="write history rows to CSV")
    history.set_defaults(func=cmd_history)

    trends = sub.add_parser("trends")
    _add_session_args(trends)
    trends.add_argument("address")
    trends.add_argument("--fields", default="panel_power,panel_voltage,charger_voltage,charger_current,battery_current", help="comma-separated status fields to sample")
    trends.add_argument("--samples", type=int, default=10, help="number of samples to collect")
    trends.add_argument("--interval", type=float, default=10.0, help="seconds between samples")
    trends.add_argument("--sample-duration", type=float, default=2.0, help="seconds to collect each legacy SmartSolar sample")
    trends.add_argument("--force-hex", action="store_true", help="force VE.Direct HEX tunnel instead of auto-detecting legacy GATT")
    trends.add_argument("--json", action="store_true", help="output trend samples as JSON")
    trends.add_argument("--csv", help="write trend samples to CSV")
    trends.set_defaults(func=cmd_trends)

    stored_trends = sub.add_parser("stored-trends")
    _add_session_args(stored_trends)
    stored_trends.add_argument("address")
    stored_trends.add_argument("--duration", type=float, default=4.0, help="seconds to wait for stored-trend replies")
    stored_trends.add_argument("--trend", type=int, help="stored trend index to request, 0-7")
    stored_trends.add_argument("--interval", dest="interval_index", type=int, help="stored interval index to request, 0-7")
    stored_trends.add_argument("--subtrend", dest="interval_index", type=int, help=argparse.SUPPRESS)
    stored_trends.add_argument("--time-ref", type=lambda value: int(value, 0), help="override requested time reference")
    stored_trends.add_argument("--pages", type=int, default=1, help="number of stored trend pages to request")
    stored_trends.add_argument("--page-timeout", type=float, default=1.5, help="seconds to wait for each stored trend page reply")
    stored_trends.add_argument("--force-hex", action="store_true", help=argparse.SUPPRESS)
    stored_trends.add_argument("--json", action="store_true", help="output stored trend metadata/data as JSON")
    stored_trends.add_argument("--csv", help="write stored trend metadata or samples to CSV")
    stored_trends.set_defaults(func=cmd_stored_trends)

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


def _find_trend(metadata: dict[str, object], trend_index: int) -> dict[str, object] | None:
    for trend in metadata.get("trends", []):
        if isinstance(trend, dict) and trend.get("index") == trend_index:
            return trend
    return None


def _find_interval(trend: dict[str, object], interval_index: int) -> dict[str, object] | None:
    for interval in trend.get("intervals", []):
        if isinstance(interval, dict) and interval.get("index") == interval_index:
            return interval
    return None


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    try:
        asyncio.run(args.func(args))
    except KeyboardInterrupt:
        raise SystemExit(130)


if __name__ == "__main__":
    main()
