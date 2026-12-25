#!/usr/bin/env python3
"""Offline structural checks. Not a Rust compiler or a hardware validator."""
import hashlib
import re
import struct
import sys
from pathlib import Path

EXPECTED_GATES = (0x210e0, 0x88ab4, 0x8e1b0, 0x210dc, 0xe5c4, 0xe2b0, 0xe2b4)
EXPECTED_STOCK_SHA = "de7288bcfb80c2d4b259a59e823c926ba0a9adcab594219cc6802c94257ce271"
EXPECTED_DP_SHA = "15e72e1acb212e7cab73b1dbaa681fe7f86197d6eb93df9a1cf34208e1dab3d1"

def require(ok, label):
    if not ok:
        raise SystemExit("FAIL: " + label)
    print("PASS:", label)

root = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else Path.cwd()
core = (root / "windows/efi-rust/core/src/gen3.rs").read_text()
app = (root / "windows/efi-rust/app/src/gen3.rs").read_text()
unlock = (root / "windows/efi-rust/app/src/unlock.rs").read_text()
gate_table = core.split("pub const GATES:", 1)[1].split("];", 1)[0]
gates = tuple(int(x.replace("_", ""), 16) for x in re.findall(r"addr:\s*(0x[0-9a-f_]+)", gate_table))
require(gates == EXPECTED_GATES and "GATE_COUNT: usize = 7" in core, "exact cat3399 7-gate order")
raw = (root / "windows/tools/unlock40x/v67_payload.bin").read_bytes()
require(len(raw) == 64000 and hashlib.sha256(raw).hexdigest() == EXPECTED_STOCK_SHA, "pinned upstream stock payload")
output = bytearray(raw)
tail = raw[0xbc3c:0xbcb0]
offset = 0xbc3c
for gate in gates:
    output[offset:offset+48] = struct.pack("<12I", 0xffffffff, 0xcbd, 0x10aa, 0xcbd, 0, 0, 0, gate, 0xcbd, 0x1f89, 0, 0)
    offset += 48
output[offset:offset+len(tail)] = tail
require(hashlib.sha256(output).hexdigest() == EXPECTED_DP_SHA, "derived 7-gate payload matches cat3399 digest")
require("CMP40HX_DEVID_SWAP_V1=1" in core and "TU106_DEVIDA_RTX2070: u32 = 0x1f07" in core and "TU106_DEVIDA_RTX2060S: u32 = 0x1f06" in core, "upstream ID selection intact")
probe = core.split("fn run_display_probe(", 1)[1].split("fn fuse_sense_ctrl(", 1)[0]
forbidden = {"FUSE_WDATA", "FUSE_CTRL", "0x0000_e1b8", "0x0000_e288", "0x0013_2a00", "0x0061_0800"}
writes = {x.strip() for x in re.findall(r"mmio_write\(\s*([^,]+),", probe)}
require(not (writes & forbidden), "no direct probe writes to listed dangerous registers")
require("run_display_probe(io, &mut report.display)" in core and "report.display.wdata_end != 0" in core, "display execution + WDATA checks")
require("DISPLAY_STATE" in app and "DISPLAY_AUX3" in app and EXPECTED_DP_SHA in unlock, "diagnostic labels and payload digest")
print("Static checks only: cargo tests, EFI compilation, QEMU and hardware boot remain separate acceptance gates.")
