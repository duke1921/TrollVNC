#!/usr/bin/env python3
"""Bind the exact iOS 15 Swift Foundation imports to their real provider.

The iOS 16.5 SDK emits these undefined symbols with a Foundation ordinal while
iOS 15.8.3 exports them from /usr/lib/swift/libswiftFoundation.dylib. The manager
already links that provider explicitly. Change only n_desc's library-ordinal byte
for the 11 verified names; names, addresses, stubs, flags, and code are untouched.
Run before the existing bundle ldid signature.
"""
from __future__ import annotations

import hashlib
import json
import struct
import sys
from pathlib import Path

FOUNDATION = "/System/Library/Frameworks/Foundation.framework/Foundation"
PROVIDER = "/usr/lib/swift/libswiftFoundation.dylib"
TARGETS = {
    "_$s10Foundation22_convertErrorToNSErrorySo0E0Cs0C0_pF",
    "_$s10Foundation4DateV19_bridgeToObjectiveCSo6NSDateCyF",
    "_$s10Foundation4DateV20timeIntervalSinceNowACSd_tcfC",
    "_$s10Foundation4DateVMa",
    "_$sSD10FoundationE19_bridgeToObjectiveCSo12NSDictionaryCyF",
    "_$sSD10FoundationE36_unconditionallyBridgeFromObjectiveCySDyxq_GSo12NSDictionaryCSgFZ",
    "_$sSS10FoundationE19_bridgeToObjectiveCSo8NSStringCyF",
    "_$sSS10FoundationE36_unconditionallyBridgeFromObjectiveCySSSo8NSStringCSgFZ",
    "_$sSa10FoundationE19_bridgeToObjectiveCSo7NSArrayCyF",
    "_$sSa10FoundationE36_unconditionallyBridgeFromObjectiveCySayxGSo7NSArrayCSgFZ",
    "__swift_FORCE_LOAD_$_swiftFoundation",
}
LOAD_COMMANDS = {0xC, 0x18, 0x80000018, 0x1F, 0x8000001F, 0x20, 0x23, 0x80000023}


def cstring(data, offset):
    end = data.find(b"\0", offset)
    if end < 0:
        raise ValueError("Unterminated Mach-O string")
    return data[offset:end].decode("utf-8")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def patch(path: Path, report_path: Path | None):
    original = path.read_bytes()
    data = bytearray(original)
    if data[:4] != b"\xcf\xfa\xed\xfe":
        raise RuntimeError("Expected a thin 64-bit little-endian Mach-O manager")
    ncmds = struct.unpack_from("<I", data, 16)[0]
    libraries = []
    symtab = None
    offset = 32
    for _ in range(ncmds):
        command, size = struct.unpack_from("<II", data, offset)
        if size < 8 or offset + size > len(data):
            raise RuntimeError("Invalid Mach-O load command size")
        if command in LOAD_COMMANDS:
            name_offset = struct.unpack_from("<I", data, offset + 8)[0]
            libraries.append(cstring(data, offset + name_offset))
        elif command == 2:
            symtab = struct.unpack_from("<6I", data, offset)
        offset += size
    if PROVIDER not in libraries or FOUNDATION not in libraries or symtab is None:
        raise RuntimeError("Required provider/Foundation load command or symbol table is missing")
    foundation_ordinal = libraries.index(FOUNDATION) + 1
    provider_ordinal = libraries.index(PROVIDER) + 1

    _, _, symoff, nsyms, stroff, strsize = symtab
    if symoff + nsyms * 16 > len(data) or stroff + strsize > len(data):
        raise RuntimeError("Symbol table lies outside the manager")
    patches = []
    for index in range(nsyms):
        entry = symoff + index * 16
        strx = struct.unpack_from("<I", data, entry)[0]
        if not strx:
            continue
        name = cstring(data, stroff + strx)
        if name not in TARGETS:
            continue
        desc = struct.unpack_from("<H", data, entry + 6)[0]
        ordinal = (desc >> 8) & 0xFF
        if ordinal != foundation_ordinal:
            raise RuntimeError(f"Unexpected ordinal {ordinal} for {name}; expected {foundation_ordinal}")
        patches.append({"symbol": name, "index": index, "offset": entry + 7, "old_ordinal": ordinal})

    if len(patches) != len(TARGETS) or {p["symbol"] for p in patches} != TARGETS:
        raise RuntimeError(f"Expected exactly {len(TARGETS)} unique targets, found {len(patches)}")
    for item in patches:
        data[item["offset"]] = provider_ordinal
        item["new_ordinal"] = provider_ordinal

    changed_offsets = [i for i, (before, after) in enumerate(zip(original, data)) if before != after]
    expected_offsets = sorted(p["offset"] for p in patches)
    if changed_offsets != expected_offsets or len(changed_offsets) != 11:
        raise RuntimeError("Ordinal patch changed bytes outside the exact 11 n_desc ordinal positions")
    path.write_bytes(data)
    if path.read_bytes() != data:
        raise RuntimeError("Patched manager readback mismatch")

    report = {
        "manager": str(path), "provider": PROVIDER, "expected_library": FOUNDATION,
        "foundation_ordinal": foundation_ordinal, "provider_ordinal": provider_ordinal,
        "before_sha256": sha256(original), "after_sha256": sha256(data),
        "file_size": len(data), "changed_byte_count": len(changed_offsets),
        "changed_offsets": changed_offsets, "patches": patches,
        "verification": "Exactly 11 n_desc library-ordinal bytes changed; every other byte preserved",
    }
    if report_path:
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "patches"}, indent=2))


if __name__ == "__main__":
    if len(sys.argv) not in {2, 3}:
        raise SystemExit("Usage: ios15_swift_foundation_ordinals.py MANAGER [REPORT.json]")
    patch(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) == 3 else None)
