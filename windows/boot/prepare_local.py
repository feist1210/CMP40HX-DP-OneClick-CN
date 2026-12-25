"""为本机生成一次性 Trace 或已验证的自动 BootNext 工具；本脚本不写启动变量。"""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import struct
import sys
import os
import ctypes

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOCAL = ROOT / "local"
TESTED = "11caf82f11cfb9c0aa5a4f247e4a5c1e07181a81f600435898443f1d647972a9"
INSTANCE_RE = r"PCI\\VEN_10DE&DEV_1F07&SUBSYS_88041043&REV_[0-9A-F]{2}\\[A-Z0-9&]+"
sys.path.insert(0, str(ROOT / "windows/rom"))
from prepare_rom import V19_HASHES, validate, sha

def need(ok, msg):
    if not ok:
        raise RuntimeError(msg)

def render(mode, values, dest):
    need(not dest.exists(), "本机输出目录已存在，拒绝覆盖："+str(dest))
    dest.mkdir(parents=True)
    for p in (HERE / "templates" / mode).iterdir():
        if not p.is_file():
            continue
        s = p.read_text(encoding="utf-8")
        for k,v in values.items():
            s = s.replace("__"+k+"__",str(v))
        need(not re.search(r"__[A-Z][A-Z0-9_]+__",s), "模板参数未完整替换: "+p.name)
        target = dest / p.name
        if p.suffix == ".cmd":
            target.write_bytes(s.replace("\n","\r\n").encode("utf-8"))
        else:
            target.write_text(s,encoding="utf-8")
    print("本机工具目录:",dest)

def make_trial(a):
    data = a.efi.read_bytes()
    digest = a.sha256.lower()
    need(re.fullmatch(r"[a-f0-9]{64}", digest) and sha(data)==digest,"EFI SHA256 校验失败")
    dest = LOCAL / ("trial-"+digest[:8])
    vals = {"EFI_SHA256":digest,"EFI_TAG":digest[:8].upper()}
    render("trial",vals,dest)
    (dest/"40HX-DP-DEVID-UNTESTED.efi").write_bytes(data)
    print("与原实测 EFI 哈希一致" if digest==TESTED else "新构建未在实机验证；请先单次测试")
    print("下一步：以管理员运行 00_CHECK_ONLY.cmd；按中文文档进行，未安装、未重启。")

def make_auto(a):
    need(os.name=="nt" and ctypes.windll.shell32.IsUserAnAdmin(),"请在目标 Windows 管理员终端运行")
    import winreg as w
    from subprocess import run, PIPE, STDOUT
    instance = a.instance.upper()
    need(re.fullmatch(INSTANCE_RE,instance),"只支持指定 ASUS 1F07 / 88041043 的完整 PnP 实例 ID")
    td = a.trial_dir.resolve()
    need(td.parent==LOCAL.resolve() and td.name.startswith("trial-"),"请选择本仓库 local 下生成的 trial 目录")
    sys.path.insert(0,str(td))
    import trial as t
    import uefi_boot_helper as h
    h.enable_sysenv_priv()
    need(t.CANDIDATE.is_file() and t.sha(t.CANDIDATE)==t.EXPECTED,"本地候选文件校验失败")
    need(h.read_var("SecureBoot")==b"\x00","Secure Boot 未确认关闭")
    guid=t.mount_esp()
    order,slots,option=t.preflight(h)
    cur=h.read_var("BootCurrent")
    need(cur is not None and len(cur)==2,"无法确认本次启动项")
    slot=struct.unpack("<H",cur)[0]
    need(h.read_var(f"Boot{slot:04X}")==option,"本次实际启动项不是完整的已验证 Trace；不会猜测重复名称")
    need(h.read_var("BootNext") in (None,cur),"已有其他 BootNext")
    path=t.ESP/t.TRIAL_PATH.lstrip("\\").replace("\\","/")
    need(path.is_file() and t.sha(path)==t.EXPECTED,"ESP EFI 哈希不符")
    for name,val in t.POLICIES.items():
        need((t.ESP/"EFI/40HX"/name).read_bytes()==val,"EFI 配置不符: "+name)
    p=run(["pnputil.exe","/enum-devices","/class","Display","/connected"],stdout=PIPE,stderr=STDOUT,timeout=60)
    raw=p.stdout
    report=raw.decode("utf-16le" if raw.count(b"\0")>len(raw)//5 else "ascii",errors="replace")
    need(p.returncode==0 and instance in report.upper(),"指定显卡未连接")
    p=run(["nvidia-smi.exe","--query-gpu=pci.device_id,display_active","--format=csv,noheader"],stdout=PIPE,stderr=STDOUT,timeout=60)
    lines=[x.replace(" ","").lower() for x in p.stdout.decode("ascii",errors="replace").splitlines()]
    need(p.returncode==0 and lines.count("0x1f0710de,enabled")==1,"没有唯一的活动 RTX2070 显示")
    cls=r"SYSTEM\CurrentControlSet\Control\Class"
    with w.OpenKey(w.HKEY_LOCAL_MACHINE,r"SYSTEM\CurrentControlSet\Enum" + "\\" + instance) as k:
        link,kind=w.QueryValueEx(k,"Driver")
    need(kind==w.REG_SZ and re.fullmatch(r"\{4d36e968-e325-11ce-bfc1-08002be10318\}\\[0-9]{4}",link,re.I),"驱动映射异常")
    with w.OpenKey(w.HKEY_LOCAL_MACHINE,cls+"\\"+link) as k:
        match,kind=w.QueryValueEx(k,"MatchingDeviceId")
        need(kind==w.REG_SZ and match.lower()==r"pci\ven_10de&dev_1f07","驱动不匹配")
        rom,kind=w.QueryValueEx(k,"vbios")
    need(kind==w.REG_BINARY,"vbios 类型错误")
    validate(rom)
    need(sha(rom) in V19_HASHES,"V19 哈希不受支持")
    vals={"EFI_SHA256":t.EXPECTED,"EFI_TAG":t.EXPECTED[:8].upper(),"ESP_GUID":str(guid).lower(),
          "GPU_INSTANCE":instance,"V19_SHA256":sha(rom),"BOOT_SLOT":slot}
    render("auto",vals,LOCAL/("auto-"+t.EXPECTED[:8]))
    print("已确认 BootCurrent、完整 Trace、V19 和活动显示；仅生成工具，未注册任务。")

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="mode",required=True)
    t=sub.add_parser("trial")
    t.add_argument("--efi",type=Path,required=True)
    t.add_argument("--sha256",required=True)
    a=sub.add_parser("auto")
    a.add_argument("--trial-dir",type=Path,required=True)
    a.add_argument("--instance",required=True)
    args=ap.parse_args()
    {"trial":make_trial,"auto":make_auto}[args.mode](args)

if __name__=="__main__":
    try: main()
    except Exception as e: sys.exit("停止："+str(e))
