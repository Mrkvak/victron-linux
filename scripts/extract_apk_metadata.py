#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import subprocess
import zipfile
from pathlib import Path


UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
VREG_HINT_RE = re.compile(r"(vreg|register|vedirect|hexproto|SmartSolar|BlueSolar|MPPT|charge|voltage)", re.I)


def strings_from_member(apk: Path, member: str) -> list[str]:
    data = subprocess.check_output(["unzip", "-p", str(apk), member])
    proc = subprocess.run(["strings", "-n", "4"], input=data, stdout=subprocess.PIPE, check=True)
    return proc.stdout.decode("utf-8", errors="replace").splitlines()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("apk", type=Path)
    parser.add_argument("--output", type=Path, default=Path("docs/apk_metadata_candidates.json"))
    args = parser.parse_args()

    with zipfile.ZipFile(args.apk) as zf:
        members = [name for name in zf.namelist() if name.endswith(".so") or name.endswith(".rcc") or name.endswith(".dex")]

    uuids: set[str] = set()
    hints: set[str] = set()
    for member in members:
        try:
            lines = strings_from_member(args.apk, member)
        except subprocess.CalledProcessError:
            continue
        for line in lines:
            uuids.update(match.lower() for match in UUID_RE.findall(line))
            if VREG_HINT_RE.search(line):
                hints.add(line[:240])

    payload = {
        "apk": str(args.apk),
        "uuids": sorted(uuids),
        "vreg_hints": sorted(hints),
        "notes": "Candidate strings only; review before promoting to product metadata.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(args.output)


if __name__ == "__main__":
    main()
