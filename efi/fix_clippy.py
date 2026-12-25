#!/usr/bin/env python3
"""Port four loops to iter_mut().enumerate() without changing MMIO logic."""
from pathlib import Path
import re
import sys

p = Path(sys.argv[1]).resolve()
backup = Path(sys.argv[2]).resolve()
text = p.read_text(encoding="utf-8")
a = text.index("fn run_display_probe(")
b = text.index("fn fuse_sense_ctrl(", a)
probe = text[a:b]
if all(x in probe for x in [
    "out.gpio_in_cntl.iter_mut().enumerate()",
    "out.gpio_in_cntl_post.iter_mut().enumerate()",
    "out.aux.iter_mut().enumerate()",
]) and "out.aux[i]." not in probe:
    print("Four loop fixes already applied; no edit needed.")
    sys.exit(0)
original = probe
for field in ("gpio_in_cntl", "gpio_in_cntl_post"):
    pat = re.compile(r"for idx in 0\.\.7usize \{(\s+)out\."+field+r"\[idx\](\s*=)")
    probe, n = pat.subn(lambda m: f"for (idx, slot) in out.{field}.iter_mut().enumerate() {{{m.group(1)}*slot{m.group(2)}", probe)
    if n != 1:
        raise SystemExit(f"FAIL: expected exactly one original loop for {field}, found {n}")
if probe.count("for i in 0..PMGR_DP_AUX_COUNT {") != 2:
    raise SystemExit("FAIL: expected exactly two original AUX loops")
num = probe.count("out.aux[i].")
if num != 10:
    raise SystemExit(f"FAIL: expected exactly 10 indexed AUX accesses, found {num}")
probe = probe.replace("for i in 0..PMGR_DP_AUX_COUNT {", "for (i, aux) in out.aux.iter_mut().enumerate() {")
probe = probe.replace("out.aux[i].", "aux.")
# Verify that all io.* call expressions and their order remain byte-for-byte identical.
# Compare an exact inverse transformation: all other original text must be untouched.
inv = probe
for field in ("gpio_in_cntl", "gpio_in_cntl_post"):
    pattern = re.compile(r"for \(idx, slot\) in out\."+field+r"\.iter_mut\(\)\.enumerate\(\) \{(\s+)\*slot(\s*=)")
    inv, n = pattern.subn(lambda m: f"for idx in 0..7usize {{{m.group(1)}out.{field}[idx]{m.group(2)}", inv)
    if n != 1:
        raise SystemExit("FAIL: inverse transform mismatch")
inv = inv.replace("for (i, aux) in out.aux.iter_mut().enumerate() {", "for i in 0..PMGR_DP_AUX_COUNT {").replace("aux.", "out.aux[i].")
if inv != original:
    raise SystemExit("FAIL: inverse transform did not match original; refusing to edit")
if backup.exists():
    raise SystemExit("FAIL: pre-fix backup exists but source is not recognized as already fixed; refusing overwrite")
backup.write_bytes(p.read_bytes())
p.write_text(text[:a] + probe + text[b:], encoding="utf-8")
print("PASS: exactly four loop headers changed, 10 AUX references adapted, exact inverse equivalence proved.")
print("PASS: all register addresses, values, timing and access order unchanged.")
print("Original backup at", backup)
