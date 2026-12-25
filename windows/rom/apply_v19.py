"""对明确指定的 ASUS 1F07 设备配置 V19 软件覆盖；默认只读计划。"""
import argparse
import base64
import ctypes
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from prepare_rom import validate, sha, V19_HASHES, require

# 已实测 DP 的 RM 配置；不使用强制 EDID / DevicesConnected。
RM = {
    "AdapterType":1, "EnableMsHybrid":0, "EnableGpuFirmware":0,
    "RmDisableGspLoad":1, "RmDpuHdcpOffload":0, "RmDisableHdcp22":1,
    "RMHdcpOffload":0, "RMDisableDispNotifyCfgCmd":1, "RMEnableIMP":0,
    "RmDisableDisplayMux":17, "RMDisableOptimalPowerForPadlinkPll":1,
    "RMDisableDispClkDisablement":1, "RmDispLowPowerFeatures":0,
    "RmDispInitLatencyDispclkOptimization":0, "RMI2cValidatedPortMask":0xEE,
    "RMI2cRevalidateDdcPortWAR":1, "RMPcieLinkSpeed":5,
}
# 不自动删除未知旧配置；若存在这些高风险遗留项，要求先审核。
CONFLICTS=("RmDisableGsp","RmDisableDisplay","EdidLock","DevicesConnected")
CLASS=r"SYSTEM\CurrentControlSet\Control\Class"
ENUM=r"SYSTEM\CurrentControlSet\Enum"
PAT=r"PCI\\VEN_10DE&DEV_1F07&SUBSYS_88041043&REV_[0-9A-F]{2}\\[A-Z0-9&]+"

def keypath(w,instance):
    require(re.fullmatch(PAT,instance,re.I),"只允许完整 ASUS 1F07 设备实例")
    p=subprocess.run(["pnputil.exe","/enum-devices","/class","Display","/connected"],
                     stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=60)
    raw=p.stdout
    report=raw.decode("utf-16le" if raw.count(b"\0")>len(raw)//5 else "ascii",errors="replace")
    require(p.returncode==0 and instance.upper() in report.upper(),"指定设备不在当前已连接显示设备中")
    with w.OpenKey(w.HKEY_LOCAL_MACHINE,ENUM+"\\"+instance) as k:
        link,kind=w.QueryValueEx(k,"Driver")
    require(kind==w.REG_SZ and re.fullmatch(r"\{4d36e968-e325-11ce-bfc1-08002be10318\}\\[0-9]{4}",link,re.I),"驱动键异常")
    path=CLASS+"\\"+link
    with w.OpenKey(w.HKEY_LOCAL_MACHINE,path) as k:
        match,kind=w.QueryValueEx(k,"MatchingDeviceId")
        require(kind==w.REG_SZ and match.lower()==r"pci\ven_10de&dev_1f07","驱动设备 ID 不匹配")
    return path

def read(w,k,name):
    try: return w.QueryValueEx(k,name)
    except FileNotFoundError: return None

def encode(entry):
    if entry is None: return None
    val,kind=entry
    if isinstance(val,bytes): val={"base64":base64.b64encode(val).decode("ascii")}
    require(isinstance(val,(int,str,list,dict)),"不支持的原注册表数据类型")
    return [val,kind]

def decode(entry):
    if entry is None: return None
    val,kind=entry
    if isinstance(val,dict): val=base64.b64decode(val["base64"],validate=True)
    return val,kind

def snapshot(w,k,names):
    return {n:encode(read(w,k,n)) for n in names}

def set_entry(w,k,n,entry):
    item=decode(entry)
    if item is None:
        if read(w,k,n) is not None: w.DeleteValue(k,n)
    else:
        val,kind=item
        w.SetValueEx(k,n,0,kind,val)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--instance",required=True)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--apply",action="store_true")
    mode.add_argument("--rollback",action="store_true")
    p.add_argument("--rom",type=Path)
    p.add_argument("--backup",type=Path,required=True)
    a=p.parse_args()
    require(os.name=="nt" and ctypes.windll.shell32.IsUserAnAdmin(),"请在 Windows 管理员终端运行")
    import winreg as w
    path=keypath(w,a.instance)
    names=set(RM)|{"vbios"}
    with w.OpenKey(w.HKEY_LOCAL_MACHINE,path,0,w.KEY_READ) as k:
        prior=snapshot(w,k,names)
        if not a.rollback:
            for n in CONFLICTS:
                require(read(w,k,n) is None,"存在需人工审核的遗留项："+n)
    if a.rollback:
        b=json.loads(a.backup.read_text(encoding="utf-8"))
        require(b["instance"].upper()==a.instance.upper() and b["path"].lower()==path.lower(),"备份不属于当前设备")
        require(set(b["prior"])==set(b["desired"])==names,"备份字段不符")
        require(prior==b["desired"],"当前配置已变化，拒绝覆盖；请人工检查备份")
        desired=b["prior"]
    else:
        require(a.rom is not None,"需要 --rom 指向本机生成的 V19")
        raw=a.rom.read_bytes()
        validate(raw)
        require(sha(raw) in V19_HASHES,"V19 哈希不受支持")
        desired={n:encode((v,w.REG_DWORD)) for n,v in RM.items()}
        desired["vbios"]=encode((raw,w.REG_BINARY))
        print("目标:",path,"V19 SHA256:",sha(raw))
        for n,v in RM.items(): print(n,"=",hex(v))
        if not a.apply:
            print("只读计划完成；未写入。确认备份与恢复路径后才追加 --apply。")
            return
        require(not a.backup.exists(),"备份文件已存在，不覆盖")
    print("修改驱动配置可能引起 Code 43/黑屏。须有备用显卡/核显、可用恢复环境和加密恢复密钥。")
    require(input("确认恢复条件后输入大写 READY: ").strip()=="READY","已取消")
    require(keypath(w,a.instance)==path,"驱动映射已改变")
    with w.OpenKey(w.HKEY_LOCAL_MACHINE,path,0,w.KEY_READ|w.KEY_SET_VALUE) as k:
        require(snapshot(w,k,names)==prior,"配置已改变，停止")
        if not a.rollback:
            a.backup.parent.mkdir(parents=True,exist_ok=True)
            with a.backup.open("x",encoding="utf-8") as f:
                json.dump({"instance":a.instance,"path":path,"prior":prior,"desired":desired},f,indent=2)
                f.flush(); os.fsync(f.fileno())
            require(json.loads(a.backup.read_text(encoding="utf-8"))["prior"]==prior,"备份验证失败")
        changed=[]
        try:
            for n in sorted(names):
                changed.append(n)
                set_entry(w,k,n,desired[n])
            require(snapshot(w,k,names)==desired,"写入校验失败")
        except Exception:
            for n in reversed(changed): set_entry(w,k,n,prior[n])
            require(snapshot(w,k,names)==prior,"自动回退未验证，禁止重启")
            raise
    print("已验证配置；不会自动重启。请先确认下一次 Trace BootNext 已安排。")

if __name__=="__main__":
    try: main()
    except Exception as e: sys.exit("停止："+str(e))
