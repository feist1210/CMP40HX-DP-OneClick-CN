"""Read-only preflight logic reused from the tested trace/daily package."""
import base64


import datetime as dt


import hashlib


import json


import os


from pathlib import Path


import re


import struct


import subprocess


import sys


import trial as t


ROOT=Path(__file__).resolve().parent


BACKUP=ROOT/"BACKUP"/"bootorder-backup.json"


INSTANCE=r"__GPU_INSTANCE__"


V19="__V19_SHA256__"


CLASS=r"SYSTEM\CurrentControlSet\Control\Class"


GUID="{4d36e968-e325-11ce-bfc1-08002be10318}"


def need(cond,msg):
    if not cond: raise RuntimeError(msg)


PINNED_SLOT = __BOOT_SLOT__

def get_slot(h,order,option):
    # 本机生成阶段用 BootCurrent 锁定完整已验证 Trace 项，不按名称猜测。
    need(h.read_var(slot_name(PINNED_SLOT)) == option,
         "Selected local Trace no longer matches exactly. No writes.")
    print("Exact local Trace selected:", slot_name(PINNED_SLOT))
    return PINNED_SLOT

def slot_name(slot):return f"Boot{slot:04X}"


def verify_active():
    import winreg as w
    p=subprocess.run(["pnputil.exe","/enum-devices","/class","Display","/connected"],
                     stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=60)
    raw=p.stdout
    text=raw.decode("utf-16le",errors="replace") if raw.count(b"\0")>len(raw)//5 else raw.decode("ascii",errors="replace")
    need(p.returncode==0 and INSTANCE.upper() in text.upper(),"The exact CMP40HX-as-RTX2070 device is not present.")
    p=subprocess.run(["nvidia-smi.exe","--query-gpu=pci.device_id,display_active","--format=csv,noheader"],
                     stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=60)
    lines=[x.replace(" ","").lower() for x in p.stdout.decode("ascii",errors="replace").splitlines()]
    need(p.returncode==0 and "0x1f0710de,enabled" in lines,"NVIDIA DP display not active. Do not set permanent boot.")
    with w.OpenKey(w.HKEY_LOCAL_MACHINE,"SYSTEM\\CurrentControlSet\\Enum\\"+INSTANCE,0,w.KEY_READ) as k:
        link,kind=w.QueryValueEx(k,"Driver")
    need(kind==w.REG_SZ and re.fullmatch(re.escape(GUID)+r"\\[0-9]{4}",link,re.I),"Unexpected display driver mapping.")
    with w.OpenKey(w.HKEY_LOCAL_MACHINE,CLASS+"\\"+link,0,w.KEY_READ) as k:
        mid,kind=w.QueryValueEx(k,"MatchingDeviceId")
        need(kind==w.REG_SZ and mid.lower()==r"pci\ven_10de&dev_1f07","Driver device ID changed.")
        data,kind=w.QueryValueEx(k,"vbios")
        need(kind==w.REG_BINARY and len(data)==327168 and hashlib.sha256(data).hexdigest()==V19,
             "VBIOS no longer matches your proven V19.")
    print("Exact CMP40HX-as-RTX2070, active display, board-specific V19: PASS.")


def verify_efi(h):
    need(h.read_var("SecureBoot")==b"\x00","Secure Boot not confirmed OFF. Do not change it automatically.")
    raw,order,option=t.preflight(h)
    candidate=t.ESP/t.TRIAL_PATH.lstrip("\\").replace("\\","/")
    need(candidate.is_file() and t.sha(candidate)==t.EXPECTED,"Existing tested EFI missing or SHA256 mismatch.")
    for name,expected in t.POLICIES.items():
        p=t.ESP/"EFI/40HX"/name
        need(p.is_file() and p.read_bytes()==expected,f"{name} differs from proven config.")
    slot=get_slot(h,order,option)
    return raw,order,option,slot

