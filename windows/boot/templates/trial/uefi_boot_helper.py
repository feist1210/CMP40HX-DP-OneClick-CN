#!/usr/bin/env python3
"""Windows UEFI helper derived from cat3399 (MIT).
CLI is read-only. Guarded trial logic calls write_var only for a new BootXXXX
or BootNext. Permanent BootOrder writes are rejected.
"""

import argparse
import ctypes
from ctypes import wintypes
import struct
import sys

EFI_GLOBAL_GUID = "{8BE4DF61-93CA-11D2-AA0D-00E098032B8C}"
ATTR_NV_BS_RT = 0x00000007

advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class LUID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Luid", LUID), ("Attributes", wintypes.DWORD)]


class TOKEN_PRIVILEGES(ctypes.Structure):
    _fields_ = [("PrivilegeCount", wintypes.DWORD), ("Privileges", LUID_AND_ATTRIBUTES * 1)]


kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
advapi32.OpenProcessToken.restype = wintypes.BOOL
advapi32.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.POINTER(LUID)]
advapi32.LookupPrivilegeValueW.restype = wintypes.BOOL
advapi32.AdjustTokenPrivileges.argtypes = [
    wintypes.HANDLE, wintypes.BOOL, ctypes.POINTER(TOKEN_PRIVILEGES),
    wintypes.DWORD, wintypes.LPVOID, wintypes.LPVOID,
]
advapi32.AdjustTokenPrivileges.restype = wintypes.BOOL

GetVar = kernel32.GetFirmwareEnvironmentVariableW
GetVar.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPVOID, wintypes.DWORD]
GetVar.restype = wintypes.DWORD

SetVarEx = kernel32.SetFirmwareEnvironmentVariableExW
SetVarEx.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD]
SetVarEx.restype = wintypes.BOOL


def enable_sysenv_priv() -> None:
    h_token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0028, ctypes.byref(h_token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        luid = LUID()
        if not advapi32.LookupPrivilegeValueW(None, "SeSystemEnvironmentPrivilege", ctypes.byref(luid)):
            raise ctypes.WinError(ctypes.get_last_error())
        tp = TOKEN_PRIVILEGES()
        tp.PrivilegeCount = 1
        tp.Privileges[0].Luid = luid
        tp.Privileges[0].Attributes = 0x00000002
        if not advapi32.AdjustTokenPrivileges(h_token, False, ctypes.byref(tp), 0, None, None):
            raise ctypes.WinError(ctypes.get_last_error())
        if ctypes.get_last_error() != 0:
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel32.CloseHandle(h_token)


def read_var(name: str):
    buf = ctypes.create_string_buffer(4096)
    n = GetVar(name, EFI_GLOBAL_GUID, buf, len(buf))
    if n == 0:
        err = ctypes.get_last_error()
        if err == 203:
            return None
        raise ctypes.WinError(err)
    return buf.raw[:n]


def write_var(name: str, data: bytes) -> None:
    if name != "BootNext" and name not in {f"Boot{i:04X}" for i in range(16)}:
        raise RuntimeError("Refusing non-trial firmware variable write")
    buf = ctypes.create_string_buffer(data, len(data)) if data else None
    if not SetVarEx(name, EFI_GLOBAL_GUID, buf, len(data), ATTR_NV_BS_RT):
        raise ctypes.WinError(ctypes.get_last_error())


def parse_load_option(raw: bytes):
    attrs, fpl_len = struct.unpack_from("<IH", raw, 0)
    pos = 6
    desc_bytes = bytearray()
    while pos + 2 <= len(raw):
        ch = raw[pos : pos + 2]
        pos += 2
        if ch == b"\x00\x00":
            break
        desc_bytes.extend(ch)
    return attrs, desc_bytes.decode("utf-16le", errors="replace"), raw[pos : pos + fpl_len]


def extract_hd_node(fpl: bytes) -> bytes:
    pos = 0
    while pos + 4 <= len(fpl):
        t, st, length = struct.unpack_from("<BBH", fpl, pos)
        if length < 4 or pos + length > len(fpl):
            break
        if t == 0x04 and st == 0x01 and length == 42:
            return fpl[pos : pos + length]
        if t == 0x7F and st == 0xFF:
            break
        pos += length
    raise RuntimeError("42-byte GPT HD Media Device Path not found")


def build_load_option(hd_node: bytes, desc: str, efi_path: str) -> bytes:
    desc_u16 = (desc + "\0").encode("utf-16le")
    path_u16 = (efi_path + "\0").encode("utf-16le")
    fp_node = struct.pack("<BBH", 0x04, 0x04, 4 + len(path_u16)) + path_u16
    end_node = struct.pack("<BBH", 0x7F, 0xFF, 4)
    fpl = hd_node + fp_node + end_node
    return struct.pack("<IH", 0x00000001, len(fpl)) + desc_u16 + fpl


def find_esp_hd_node() -> bytes:
    for i in range(16):
        v = read_var(f"Boot{i:04X}")
        if v is not None:
            _, desc, fpl = parse_load_option(v)
            if "Windows Boot Manager" in desc:
                return extract_hd_node(fpl)
    raise RuntimeError("Windows Boot Manager entry with GPT ESP node not found")


def show_status() -> None:
    bo = read_var("BootOrder")
    order = struct.unpack(f"<{len(bo)//2}H", bo) if bo else ()
    bn = read_var("BootNext")
    print("BootOrder:", [f"Boot{x:04X}" for x in order])
    print("BootNext :", f"Boot{struct.unpack('<H', bn)[0]:04X}" if bn and len(bn) == 2 else None)
    for i in range(16):
        v = read_var(f"Boot{i:04X}")
        if v is not None:
            attrs, desc, _ = parse_load_option(v)
            print(f"  Boot{i:04X}: attrs=0x{attrs:x} desc={desc!r} bytes={len(v)}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Read-only UEFI status helper")
    ap.add_argument("--status", action="store_true")
    ap.parse_args()
    enable_sysenv_priv()
    show_status()
    return 0

if __name__ == "__main__":
    sys.exit(main())
