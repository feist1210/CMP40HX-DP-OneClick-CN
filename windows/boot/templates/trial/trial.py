"""Guarded one-shot trial using cat3399's pinned UEFI helper.
No persistent BootOrder writes, registry edits, driver installs or reboot.
"""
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


def choose_slot(h, order, option):
    for n in range(16):
        if n not in order and h.read_var(f"Boot{n:04X}") == option:
            return n
    for n in range(16):
        if n not in order and h.read_var(f"Boot{n:04X}") is None:
            return n
    raise RuntimeError("No unused Boot0000..Boot000F slot. No changes to boot variables.")


def safe_arm(h, prior, order, slot, option):
    require(h.read_var("BootOrder") == prior and slot not in order, "BootOrder changed; stopped.")
    require(h.read_var("BootNext") is None, "Another BootNext exists; stopped.")
    name = f"Boot{slot:04X}"
    existing = h.read_var(name)
    require(existing is None or existing == option, "Trial slot is occupied; stopped.")
    if existing is None:
        h.write_var(name, option)
    require(h.read_var(name) == option, "Trial slot did not verify.")
    require(h.read_var("BootOrder") == prior and h.read_var("BootNext") is None,
            "Firmware state changed. Did not arm BootNext.")
    next_bytes = struct.pack("<H", slot)
    h.write_var("BootNext", next_bytes)
    require(h.read_var("BootNext") == next_bytes and h.read_var("BootOrder") == prior,
            "BootNext or BootOrder readback failed; DO NOT reboot; run CANCEL and inspect.")
    return slot


def safe_cancel(h, option):
    prior, order = ordered_slots(h)
    next_bytes = h.read_var("BootNext")
    if next_bytes is None:
        print("No BootNext is pending. Nothing changed.")
        return
    require(len(next_bytes) == 2, "Unexpected BootNext encoding.")
    slot = struct.unpack("<H", next_bytes)[0]
    require(slot not in order and h.read_var(f"Boot{slot:04X}") == option,
            "BootNext is not this exact trial or is in BootOrder. Refusing to cancel.")
    require(h.read_var("BootNext") == next_bytes and h.read_var("BootOrder") == prior
            and h.read_var(f"Boot{slot:04X}") == option, "Firmware state changed; stopped.")
    h.write_var("BootNext", b"")
    require(h.read_var("BootNext") is None and h.read_var("BootOrder") == prior,
            "Cancellation readback failed; DO NOT reboot.")
    print("Trial BootNext canceled and verified. BootOrder unchanged.")


def new_result(prefix):
    p = HERE / "RESULTS" / (prefix + "-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    p.mkdir(parents=True)
    return p


def capture(path, args):
    with path.open("wb") as stream:
        try:
            result = subprocess.run(args, stdout=stream, stderr=subprocess.STDOUT, timeout=90)
            stream.write(f"\r\nExit code: {result.returncode}\r\n".encode())
        except (OSError, subprocess.TimeoutExpired) as e:
            stream.write(str(e).encode("utf-8"))


def backup(h, prior, order, slot, old, dest):
    out = new_result("backup")
    if old.is_dir():
        shutil.copytree(old, out / "40HX")
    else:
        (out / "40HX").mkdir()
    shutil.copy2(ESP / "EFI/Microsoft/Boot/bootmgfw.efi", out / "bootmgfw.efi")
    (out / "BootOrder.bin").write_bytes(prior)
    for n in sorted(set(order) | {slot}):
        raw = h.read_var(f"Boot{n:04X}")
        if raw is not None:
            (out / f"Boot{n:04X}.bin").write_bytes(raw)
    capture(out / "bcd-firmware.txt", ["bcdedit.exe", "/enum", "firmware"])
    capture(out / "display.txt", ["pnputil.exe", "/enum-devices", "/class", "Display", "/connected"])
    files = [p for p in sorted(old.rglob("*")) if p.is_file()] if old.is_dir() else []
    manifest = {}
    for p in files:
        rel = p.relative_to(old)
        digest = sha(p)
        require(sha(out / "40HX" / rel) == digest, "EFI backup verification failed.")
        manifest[str(rel)] = digest
    require(sha(out / "bootmgfw.efi") == sha(ESP / "EFI/Microsoft/Boot/bootmgfw.efi"),
            "Windows Boot Manager backup verification failed.")
    (out / "sha256.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("Backup verified:", out)
    return out


def preflight(h):
    partition = mount_esp()
    prior, order = ordered_slots(h)
    hd = matching_hd(h, order, partition)
    return prior, order, h.build_load_option(hd, DESC, TRIAL_PATH) + TRACE_OPTION


def policy_snapshot(folder):
    snapshot = {}
    for name, expected in POLICIES.items():
        p = folder / name
        if not p.exists():
            snapshot[name] = None
            continue
        require(p.is_file(), f"{name}: not a regular file.")
        raw = p.read_bytes()
        # Only change a known 0/1 option, not arbitrary/unknown file content.
        values = {expected, expected[:-2] + (b"0" if expected[-2:-1] == b"1" else b"1") + b"\n"}
        values |= {x.replace(b"\n",b"\r\n") for x in values}
        require(raw in values, f"{name}: unknown contents. No changes.")
        snapshot[name] = raw
    return snapshot

def write_policies(folder, before):
    folder.mkdir(parents=True, exist_ok=True)
    changed = []
    try:
        for name, expected in POLICIES.items():
            if before[name] == expected:
                continue
            p = folder / name
            current = p.read_bytes() if p.exists() else None
            require(current == before[name], f"{name}: changed concurrently.")
            with p.open("xb" if current is None else "wb") as f:
                changed.append(name)
                f.write(expected)
                f.flush()
                os.fsync(f.fileno())
            require(p.read_bytes() == expected, f"{name}: verification failed.")
        require(policy_snapshot(folder) == POLICIES, "CFG verification failed.")
    except Exception:
        for name in reversed(changed):
            p = folder / name
            if before[name] is None:
                if p.exists(): p.unlink()
            else:
                p.write_bytes(before[name])
        raise

def trial(h):
    require(CANDIDATE.is_file() and sha(CANDIDATE) == EXPECTED, "Candidate SHA256 mismatch.")
    require(h.read_var("SecureBoot") == b"\x00", "Secure Boot not confirmed OFF. No changes; do not disable automatically.")
    partition = mount_esp()
    prior, order, option = preflight(h)
    require(h.read_var("BootNext") is None, "BootNext already pending; no changes.")
    require(shutil.disk_usage(ESP).free >= 12*1024*1024, "EFI partition has less than 12 MiB free; no changes.")
    old = ESP / "EFI/40HX"
    require(not old.exists() or old.is_dir(), "EFI/40HX exists but is not a directory.")
    require((ESP / "EFI/Microsoft/Boot/bootmgfw.efi").is_file(), "Windows boot manager file missing.")
    before = policy_snapshot(old)
    changes = [name for name, expected in POLICIES.items() if before[name] != expected]
    if changes:
        print("需要配置/更新以下 CFG；会先备份原值：", ", ".join(changes))
        if not (old / "40HXUNLK.EFI").is_file():
            print("注意：没有旧版 40HX EFI；全新环境的配置路径未经过实机验证。Windows Boot Manager 将保留。")
    dest = ESP / TRIAL_PATH.lstrip("\\").replace("\\", "/")
    require(not dest.exists() or (dest.is_file() and sha(dest) == EXPECTED),
            "Trial target already exists with unrelated content. Will not overwrite.")
    slot = choose_slot(h, order, option)
    print("候选 SHA256、Secure Boot、ESP GPT、CFG 检查通过。")
    print("现有 EFI 可执行文件及永久 BootOrder 保留；仅调整已知 CFG 和单次启动项。")
    print("仅单次 Trace：使用 --trace 启动参数，不改永久启动顺序。")
    print("警告：无核显主机即使单次试验也可能黑屏或卡死。")
    print("必须具备经过验证的备用显卡/核显及恢复路线。")
    print("若启用了 BitLocker / 设备加密，请提前备好恢复密钥（不要在此输入）。")
    print("不能本地恢复请停止。不会自动重启。")
    require(input("确认恢复条件后，输入大写 READY 继续：").strip() == "READY",
            "User canceled before staging.")
    out = backup(h, prior, order, slot, old, dest)
    require(h.read_var("BootOrder") == prior and h.read_var("BootNext") is None,
            "Firmware changed during backup; no configuration writes.")
    require(policy_snapshot(old) == before, "CFG changed during backup.")
    require(mount_esp() == partition and preflight(h) == (prior, order, option), "ESP or boot configuration changed during backup.")
    (out / "policy-backup.json").write_text(json.dumps({
        "esp_guid": str(partition),
        "before": {k: (v.hex() if v is not None else None) for k,v in before.items()},
        "after": {k:v.hex() for k,v in POLICIES.items()}
    }, indent=2), encoding="utf-8")
    if changes:
        write_policies(old, before)
    # Do not overwrite any existing EFI. A same-hash file from this trial is reusable.
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as f:
            f.write(CANDIDATE.read_bytes())
            f.flush()
            os.fsync(f.fileno())
    require(sha(dest) == EXPECTED, "Staged EFI SHA256 mismatch. BootNext not armed.")
    (out / "trial.json").write_text(json.dumps({"slot": slot, "path": TRIAL_PATH,
        "sha256": EXPECTED, "before_bootorder_hex": prior.hex(), "esp": str(ESP)}, indent=2),
        encoding="utf-8")
    safe_arm(h, prior, order, slot, option)
    print(f"ARMED: BootNext=Boot{slot:04X}. Verified BootOrder unchanged.")
    print("Trace entry armed with --trace; no new register operations.")
    print("确认 ARMED 后才手动重启，进入 Windows 后再次打开中文向导。")
    print("重启前若要取消，请使用向导的取消选项。")


def collect(h):
    mount_esp()
    out = new_result("diagnostics")
    for name, args in [
        ("bcd-firmware.txt", ["bcdedit.exe", "/enum", "firmware"]),
        ("display.txt", ["pnputil.exe", "/enum-devices", "/class", "Display", "/connected"]),
        ("nvidia-smi.txt", ["nvidia-smi.exe"]),
        ("nvidia-display.txt", ["nvidia-smi.exe", "--query-gpu=name,pci.device_id,display_active", "--format=csv"]),
    ]:
        capture(out / name, args)
    prior, order = ordered_slots(h)
    (out / "BootOrder.bin").write_bytes(prior)
    next_bytes = h.read_var("BootNext")
    (out / "bootnext.txt").write_text(next_bytes.hex() if next_bytes else "none", encoding="ascii")
    logs = ESP / "EFI/40HX/LOGS"
    if logs.is_dir():
        newest = sorted((p for p in logs.iterdir() if p.is_file() and p.suffix.casefold() == ".log"),
                        key=lambda p:p.stat().st_mtime, reverse=True)[:5]
        for p in newest:
            shutil.copy2(p, out / p.name)
    else:
        (out / "NO-EFI-LOGS.txt").write_text("No logs directory found. Execution not established.", encoding="ascii")
    archive = shutil.make_archive(str(out), "zip", out)
    print("本地诊断压缩包（发布前请脱敏）：", archive)


def main():
    require(os.name == "nt", "Run on the target Windows computer, not WSL.")
    import ctypes
    require(ctypes.windll.shell32.IsUserAnAdmin(), "Right-click the CMD and Run as Administrator.")
    import uefi_boot_helper as h
    h.enable_sysenv_priv()
    mode = sys.argv[1] if len(sys.argv) == 2 else ""
    if mode == "trial":
        trial(h)
    elif mode == "check":
        print("只读 EFI 检查（必要时挂载 S:；不修改启动变量和 EFI 文件）。")
        prior, order, option = preflight(h)
        print("GPT ESP 与 Windows Boot Manager 匹配。")
        print("BootOrder:", prior.hex(), "BootNext:", h.read_var("BootNext"))
        print("SecureBoot:", h.read_var("SecureBoot"))
        print("EFI optional data:", repr(TRACE_OPTION))
        print("CHECK PASS：本次检查没有安排启动。")
    elif mode == "cancel":
        _, _, option = preflight(h)
        safe_cancel(h, option)
    elif mode == "collect":
        collect(h)
    else:
        raise RuntimeError("Choose one of the provided CMD files.")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("停止：", exc, "\n如果尝试了设置 BootNext 但未验证，请勿重启。")
        sys.exit(1)
