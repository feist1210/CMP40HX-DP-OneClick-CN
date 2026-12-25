"""Read-only preflight logic reused from the tested trace/daily package."""
import datetime as dt


import hashlib


import json


import os


from pathlib import Path


import shutil


import struct


import subprocess


import sys


import uuid


HERE = Path(__file__).resolve().parent


EXPECTED = "__EFI_SHA256__"


CANDIDATE = HERE / "40HX-DP-DEVID-UNTESTED.efi"


TRIAL_PATH = r"\EFI\40HX-DIAG\40HX-DP-__EFI_TAG__.EFI"


DESC = "40HX DP DEVID Trace __EFI_TAG__"


TRACE_OPTION = "--trace\0".encode("utf-16le")


ESP = Path("S:/")


POLICIES = {
    "GEN3.CFG": b"CMP40HX_GEN3_V1=1\n",
    "DEVID.CFG": b"CMP40HX_DEVID_SWAP_V1=1\n",
    "REBAR.CFG": b"CMP40HX_REBAR_V1=0\n",
}


ESP_TYPE = uuid.UUID("c12a7328-f81f-11d2-ba4b-00a0c93ec93b")


BOOTMGR = r"\efi\microsoft\boot\bootmgfw.efi"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def mount_esp():
    from esp_lookup import identify_drive
    if not ESP.exists():
        subprocess.run(["mountvol.exe", "S:", "/S"], check=True)
    require(ESP.is_dir(), "S: is unavailable.")
    guid, method = identify_drive("S:")
    print("ESP GPT GUID:", guid, "| verified by:", method)
    return guid


def ordered_slots(h):
    raw = h.read_var("BootOrder")
    require(raw and len(raw) % 2 == 0, "BootOrder is missing or invalid.")
    items = struct.unpack("<" + "H"*(len(raw)//2), raw)
    require(len(set(items)) == len(items), "BootOrder has duplicate entries.")
    return raw, items


def parse_path(h, raw):
    attrs, desc, fpl = h.parse_load_option(raw)
    pos, paths = 0, []
    while pos + 4 <= len(fpl):
        typ, sub, length = struct.unpack_from("<BBH", fpl, pos)
        require(length >= 4 and pos + length <= len(fpl), "Malformed device path.")
        if (typ, sub) == (4, 4):
            paths.append(fpl[pos+4:pos+length].decode("utf-16le").rstrip("\0"))
        pos += length
    return attrs, desc, "".join(paths).casefold(), fpl


def matching_hd(h, order, guid):
    matches = set()
    for slot in order:
        raw = h.read_var(f"Boot{slot:04X}")
        if raw is None:
            continue
        attrs, desc, path, fpl = parse_path(h, raw)
        if path != BOOTMGR:
            continue
        hd = h.extract_hd_node(fpl)
        # UEFI HD() GPT signature and type bytes; must match mounted ESP GUID.
        if hd[40:42] == b"\x02\x02" and uuid.UUID(bytes_le=hd[24:40]) == guid:
            matches.add(hd)
    require(len(matches) == 1, "Cannot prove S: matches Windows Boot Manager's GPT device path.")
    return matches.pop()


def preflight(h):
    partition = mount_esp()
    prior, order = ordered_slots(h)
    hd = matching_hd(h, order, partition)
    return prior, order, h.build_load_option(hd, DESC, TRIAL_PATH) + TRACE_OPTION

