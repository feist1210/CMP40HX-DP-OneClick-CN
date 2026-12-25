# -*- coding: utf-8 -*-
"""中文交互式向导。一个入口，多阶段确认；不自动重启。"""
import ctypes
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "local"
INPUT = LOCAL / "input"
BUILD = LOCAL / "build-output"
ROM = LOCAL / "V19.bin"
BACKUP = LOCAL / "registry-backup.json"
CANDIDATE = "40HX-DP-DEVID-UNTESTED.efi"
PYTHON = sys.executable
sys.path.insert(0, str(ROOT/"windows/rom"))
from prepare_rom import sha, validate, V19_HASHES
sys.path.insert(0, str(ROOT/"windows/boot"))
import prepare_local as pl

CARD_RE = re.compile(r"PCI\\VEN_10DE&DEV_(1F0B|1F07)&SUBSYS_88041043&REV_[0-9A-F]{2}\\[A-Z0-9&]+", re.I)

def need(ok, text):
    if not ok:
        raise RuntimeError(text)

def confirm(text, word="READY"):
    need(input(text + "（输入 " + word + " 确认，其他输入取消）：").strip() == word, "用户取消。")

def admin():
    return os.name == "nt" and bool(ctypes.windll.shell32.IsUserAnAdmin())

def elevate():
    if admin():
        return True
    print("此操作需要管理员权限。Windows 将显示 UAC 确认；只读查询不需要提权。")
    confirm("确认以管理员身份重新打开本向导", "Y")
    # Launch verified local Python/script as a new process; no shell interpolation.
    args = subprocess.list2cmdline([str(Path(__file__).resolve())])
    result = ctypes.windll.shell32.ShellExecuteW(None,"runas",PYTHON,args,str(ROOT),1)
    need(result > 32,"管理员启动失败或被取消。")
    return False

def capture(args, timeout=90):
    p = subprocess.run([str(a) for a in args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    raw=p.stdout
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text=raw.decode("utf-16",errors="replace")
    elif raw and raw.count(b"\0")>len(raw)//5:
        text=raw.decode("utf-16le",errors="replace")
    else:
        try: text=raw.decode("utf-8")
        except UnicodeDecodeError: text=raw.decode("oem" if os.name=="nt" else "utf-8",errors="replace")
    return p.returncode,text

def run_script(script,*args):
    return subprocess.run([PYTHON,str(script),*map(str,args)],cwd=str(ROOT)).returncode

def one_script(script,*args):
    need(run_script(script,*args)==0, "子步骤失败；请阅读原始输出。若启动项未验证，请勿重启。")

def device():
    rc,report=capture(["pnputil.exe","/enum-devices","/class","Display","/connected"])
    need(rc==0,"无法读取显示设备。")
    items={m.group(0).upper() for m in CARD_RE.finditer(report)}
    need(len(items)==1,"仅支持当前连接的唯一 ASUS 40HX（88041043，1F0B/1F07）；未找到或有多个。")
    return next(iter(items))

def read_v19(instance):
    if "&DEV_1F07&" not in instance:
        return None
    import winreg as w
    try:
        with w.OpenKey(w.HKEY_LOCAL_MACHINE,r"SYSTEM\CurrentControlSet\Enum"+chr(92)+instance) as k:
            link,kind=w.QueryValueEx(k,"Driver")
        if kind!=w.REG_SZ or not re.fullmatch(r"\{4d36e968-e325-11ce-bfc1-08002be10318\}\\[0-9]{4}",link,re.I):
            return None
        with w.OpenKey(w.HKEY_LOCAL_MACHINE,r"SYSTEM\CurrentControlSet\Control\Class"+chr(92)+link) as k:
            match,kind=w.QueryValueEx(k,"MatchingDeviceId")
            if kind!=w.REG_SZ or match.lower()!=r"pci\ven_10de&dev_1f07":
                return None
            raw,kind=w.QueryValueEx(k,"vbios")
            if kind!=w.REG_BINARY: return None
            validate(raw)
            return sha(raw) if sha(raw) in V19_HASHES else None
    except (OSError,ValueError):
        return None

def display_active():
    try:
        rc,out=capture(["nvidia-smi.exe","--query-gpu=pci.device_id,display_active","--format=csv,noheader"])
        lines=[x.replace(" ","").lower() for x in out.splitlines()]
        return rc==0 and lines.count("0x1f0710de,enabled")==1 and sum(x.startswith("0x1f0710de,") for x in lines)==1
    except (OSError,subprocess.TimeoutExpired):
        return False

def state_label(instance, v19, active):
    if "&DEV_1F0B&" in instance: return "尚未解锁设备 ID"
    if not v19: return "RTX 2070 已识别，但未验证 V19"
    if not active: return "RTX 2070 + V19 已存在，但未检测到活动显示"
    return "RTX 2070 + V19 + 活动显示已通过"

def status():
    print("\n========= 只读状态 =========")
    try:
        i=device(); v=read_v19(i); a=display_active()
        print("显卡：",state_label(i,v,a))
        print("V19：", "校验通过" if v else "尚未验证")
        print("DP：", "驱动报告活动显示（请确认实际 DP 画面）" if a else "未确认")
    except Exception as e: print("显卡检查：",e)
    try:
        rc,out=capture(["nvidia-smi.exe","--query-gpu=name,driver_version,pci.bus_id,pcie.link.gen.current,pcie.link.gen.max,pcie.link.width.current,pcie.link.width.max","--format=csv"])
        print("NVIDIA 驱动报告：\n"+out)
        if rc: print("驱动查询失败。")
    except Exception as e: print("NVIDIA 驱动查询失败：",e)
    print("提示：NVML 显示 Gen1 不等于实际链路只有 Gen1，请运行 PCIe 带宽测试。")
    autos=sorted(LOCAL.glob("auto-*")) if LOCAL.exists() else []
    if len(autos)==1 and admin():
        run_script(autos[0]/"auto.py","status")
    elif len(autos)>1: print("检测到多个本机自动引导配置，需逐一审核，未选择。")
    else:
        try:
            rc,out=capture(["schtasks.exe","/Query","/TN",r"\CMP40HX Verified DP BootNext 11CAF82F","/FO","LIST"])
            if rc==0: print("检测到原成功版本的自动引导任务（未修改）：\n"+out)
        except OSError: pass

def recovered():
    print("\n重要：本工具会写入 EFI 配置/单次启动项或驱动注册表；必须做好恢复准备。")
    print("1. 备用显卡/5600G 核显或其他已测试的显示、Windows 恢复路线。")
    print("2. 若启用 BitLocker/设备加密，已另行保存恢复密钥。")
    print("3. 自己拥有的兼容 ASUS 40HX，已备份现有系统；Secure Boot 已处于方案要求的关闭状态。")
    confirm("确认上述恢复条件全部满足；不会自动重启")

def wsl_path(p):
    rc,out=capture(["wsl.exe","--exec","wslpath","-a","-u",str(p)])
    # wsl.exe may output a localized warning before the actual Linux path.
    lines=[l.strip() for l in out.splitlines() if l.strip().startswith("/")]
    need(rc==0 and len(lines)==1,"没有可用的默认 WSL Linux，或路径转换失败。")
    return lines[0]

def build():
    if BUILD.exists():
        existing=check_build()
        if existing:
            print("已有通过摘要校验的本机构建候选，直接复用。")
            return existing
        raise RuntimeError("构建输出目录已存在但不完整；保留日志，先人工检查/移走 local/build-output，拒绝覆盖。")
    need(shutil.which("wsl.exe") is not None,"没有 WSL。公开版首次构建需要已初始化的 x86-64 WSL；也可导入本人已构建的原实测 EFI。")
    root_linux=wsl_path(ROOT)
    out_linux=wsl_path(LOCAL)+"/build-output"
    print("将从 GitHub 固定提交及 Rust 官方源下载并在独立 WSL 目录编译；耗时可能较长。")
    confirm("确认开始本地构建（不安装显卡、不写 EFI）","Y")
    print("若 WSL 缺少 git/gcc/python/curl，会停止并提示；不会自动安装系统软件包。")
    log=LOCAL/("build-"+dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")+".log")
    with log.open("xb") as f:
        p=subprocess.Popen(["wsl.exe","--exec","bash",root_linux+"/wizard/build-wsl.sh",root_linux,out_linux],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        while True:
            line=p.stdout.readline()
            if not line: break
            f.write(line); f.flush()
            print(line.decode("utf-8",errors="replace").replace("\x00","").rstrip(),flush=True)
        rc=p.wait()
    need(rc==0,"编译失败，未安装。日志："+str(log))
    result=check_build()
    need(result is not None,"构建未产生匹配的 EFI 与 SHA256。")
    return result

def check_build():
    p=BUILD/CANDIDATE
    digestfile=BUILD/"candidate.sha256"
    if not (p.is_file() and digestfile.is_file()): return None
    digest=digestfile.read_text(encoding="ascii").split()[0].lower()
    need(re.fullmatch(r"[0-9a-f]{64}",digest) and sha(p.read_bytes())==digest,"构建候选 SHA256 不匹配。")
    return p,digest

def choose_candidate():
    private=ROOT/"assets"/CANDIDATE
    known=INPUT/CANDIDATE
    for p in (private,known):
        if p.exists():
            need(p.is_file() and sha(p.read_bytes())==pl.TESTED,"预置/导入 EFI 不等于历史实测 SHA256；拒绝使用。")
            print("使用与原成功方案 SHA256 完全一致的 EFI。")
            return p,pl.TESTED
    if BUILD.exists():
        return build()
    print("尚无 EFI 候选。")
    print("1. 自动从固定源码构建（需要 WSL、网络）")
    print("2. 导入自己已有的、与历史实测 SHA256 一致的 EFI")
    ans=input("选择 [1/2]：").strip()
    if ans=="1": return build()
    need(ans=="2","已取消。")
    path=Path(input("请粘贴 EFI 完整路径：").strip().strip('"'))
    need(path.is_file() and sha(path.read_bytes())==pl.TESTED,"不是原实测 EFI；新构建请用本向导的本地构建功能。")
    INPUT.mkdir(parents=True,exist_ok=True)
    with known.open("xb") as f: f.write(path.read_bytes())
    return known,pl.TESTED

def ensure_trial():
    path,digest=choose_candidate()
    directory=LOCAL/("trial-"+digest[:8])
    if directory.exists():
        f=directory/CANDIDATE
        need(f.is_file() and sha(f.read_bytes())==digest,"已生成试验目录候选不匹配，拒绝覆盖。")
    else:
        one_script(ROOT/"windows/boot/prepare_local.py","trial","--efi",path,"--sha256",digest)
    return directory,digest

def ensure_rom():
    if ROM.exists():
        data=ROM.read_bytes(); validate(data); need(sha(data) in V19_HASHES,"已有 V19 数据未通过校验。")
        return
    source=INPUT/"stock.rom"
    if not source.is_file():
        print("需要自己板卡导出的 stock ROM（不刷写 ROM、不下载他人 ROM）。")
        print("如果尚未导出，请先退出，用可信只读工具导出本卡 ROM 后再运行。")
        src=input("请粘贴本卡 ROM 文件完整路径，或直接回车取消：").strip().strip('"')
        need(src and Path(src).is_file(),"未提供自己的 ROM。")
        source=Path(src)
    one_script(ROOT/"windows/rom/prepare_rom.py",source,ROM)

def verify_trace(td, digest):
    # Use only the rendered local trial module and verify the actual boot option.
    sys.path.insert(0,str(td))
    import importlib.util
    spec=importlib.util.spec_from_file_location("wizard_trace",str(td/"trial.py"))
    t=importlib.util.module_from_spec(spec); spec.loader.exec_module(t)
    import uefi_boot_helper as h
    h.enable_sysenv_priv()
    need(h.read_var("SecureBoot")==b"\x00","Secure Boot 未确认关闭；不会自动改变该设置。")
    need(t.EXPECTED==digest and t.sha(t.CANDIDATE)==digest,"试验文件不匹配。")
    raw,slots,opt=t.preflight(h)
    cur=h.read_var("BootCurrent"); bn=h.read_var("BootNext")
    # Existing unrelated Windows updates or a pre-armed trial must never be overwritten.
    if bn is not None:
        if len(bn)==2 and h.read_var("Boot%04X"%struct.unpack("<H",bn)[0])==opt:
            return False,True
        raise RuntimeError("存在其他 BootNext，保留原状态，不继续。")
    if not cur or len(cur)!=2:
        return False,False
    if h.read_var("Boot%04X"%struct.unpack("<H",cur)[0])!=opt:
        return False,False
    p=t.ESP/t.TRIAL_PATH.lstrip("\\").replace("\\","/")
    need(p.is_file() and t.sha(p)==digest,"当前 Trace EFI 文件不匹配。")
    for name,data in t.POLICIES.items():
        need((t.ESP/"EFI/40HX"/name).read_bytes()==data,"当前 Trace 配置不匹配。")
    return True,False

def arm_trial(td):
    one_script(td/"trial.py","trial")
    print("\n单次启动项已通过读取校验。请手动重启。")
    print("进入 Windows 后，再双击 START.cmd，选择 1（继续安装）。")
    print("不要在任一检查失败或未确认 ARMED 时重启。")

def install_auto(td,digest,instance):
    a=LOCAL/("auto-"+digest[:8])
    if a.exists():
        print("已有本机自动引导配置；不覆盖；先检查状态。")
        one_script(a/"auto.py","status")
        return
    # Check for existing installed task before attempting to generate/compile.
    task=r"\CMP40HX Verified DP BootNext "+digest[:8].upper()
    rc,_=capture(["schtasks.exe","/Query","/TN",task])
    if rc==0:
        print("系统中已有对应自动引导任务，保留原任务，不重复安装。请使用原工具检查。")
        return
    confirm("请确认显示器已直接接在 40HX DP 并且正常显示，随后生成自动引导配置","DP")
    one_script(ROOT/"windows/boot/prepare_local.py","auto","--trial-dir",td,"--instance",instance)
    one_script(a/"auto.py","install")
    print("安装完成后等 Windows 启动至少 2 分钟，再用菜单 2 检查下次启动。")

def guided():
    i=device(); v=read_v19(i); a=display_active()
    print("当前状态："+state_label(i,v,a))
    if v and a:
        print("检测到已点亮的 V19 2070，默认不重复修改 EFI、注册表或任务。")
        print("若确实尚未安装自动引导，可选择菜单 3。")
        return
    recovered()
    td,digest=ensure_trial()
    current,pending=verify_trace(td,digest)
    if pending:
        print("本方案的单次 Trace 已安排。不会重复写入；请确认原先 ARMED、恢复条件，再手动重启。")
        return
    if not current:
        if not v: ensure_rom()
        arm_trial(td)
        return
    need("&DEV_1F07&" in i,"已走 Trace 但未识别为 1F07；停止，不重复刷写或强制更改 ID。")
    if not v:
        ensure_rom()
        args=["--instance",i,"--rom",ROM,"--backup",BACKUP]
        one_script(ROOT/"windows/rom/apply_v19.py",*args)
        one_script(ROOT/"windows/rom/apply_v19.py",*args,"--apply")
        arm_trial(td)
        return
    print("已走 Trace 且 V19 正确，但驱动未报告活动显示。")
    print("检查 DP 插头、输入源、官方驱动/Code 43；不会盲目重试或修改更多 RM 选项。")

def enable_auto():
    i=device()
    need(read_v19(i) and display_active(),"未验证 V19 和活动显示，禁止启用自动引导。")
    recovered()
    td,digest=ensure_trial()
    # prepare_local independently validates exact BootCurrent and EFI;
    # a pending matching BootNext is allowed in that stage.
    install_auto(td,digest,i)

def select_generated(prefix):
    arr=sorted(p for p in LOCAL.glob(prefix+"-*") if p.is_dir())
    need(len(arr)==1,"未找到唯一的本机生成配置；请先完成向导或用原版工具。")
    return arr[0]

def cancel():
    one_script(select_generated("trial")/"trial.py","cancel")

def disable():
    confirm("确认关闭自动 BootNext；下一次可能没有 DP，需备用显示","Y")
    one_script(select_generated("auto")/"auto.py","disable")

def rollback_registry():
    recovered()
    i=device()
    one_script(ROOT/"windows/rom/apply_v19.py","--instance",i,"--backup",BACKUP,"--rollback")

def run_bench():
    print("PCIe 测试会占用显存和短时 GPU 负载，先关闭其他负载。")
    confirm("开始测试","Y")
    one_script(ROOT/"diagnostics/pcie/pcie_check.py")
    one_script(ROOT/"diagnostics/dxr/dxr_check.py")

def gen3_status():
    print("Windows Gen3 helper 属于固定上游项目；只读查询，不安装/覆盖其任务。")
    rc,out=capture(["schtasks.exe","/Query","/TN","40HX PCIe Gen3 Bring-up","/FO","LIST","/V"])
    print(out)
    if rc: print("没有查询到原版 Gen3 任务；请参考中文手册，不能假称训练成功。")
    print("如需原版计算/Gen3 状态，请选择本机自己确认来源的 40HXInstaller.exe。")
    value=input("输入可信文件完整路径（回车跳过）：").strip().strip('"')
    if not value: return
    exe=Path(value); need(exe.is_file() and exe.name.lower()=="40hxinstaller.exe","不是所需本地工具。")
    confirm("确认该工具来自固定版可信上游，仅以 -gen3-status/-status 参数运行","Y")
    for mode in ("-gen3-status","-status"):
        log=LOCAL/("upstream-"+mode[1:]+"-"+dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")+".log")
        result=subprocess.run([str(exe),mode,"-log",str(log)],timeout=120)
        need(result.returncode==0 and log.is_file(),"上游状态查询失败。")
        print(log.read_text(encoding="utf-8-sig",errors="replace"))

def main():
    need(os.name=="nt","请在 Windows 中双击 START.cmd。")
    need(sys.version_info>=(3,8) and struct.calcsize("P")==8,"需要 64 位 Python 3.8+。")
    LOCAL.mkdir(exist_ok=True)
    actions={
        "1":(guided,True),"2":(status,False),"3":(enable_auto,True),
        "4":(cancel,True),"5":(disable,True),"6":(run_bench,False),
        "7":(lambda: build(),False),"8":(gen3_status,False),"9":(rollback_registry,True),
    }
    while True:
        print("\n"+"="*64)
        print(" CMP 40HX → RTX 2070  中文一键解锁向导")
        print(" 仅支持已知 ASUS 88041043 / DP 板型；不刷物理 ROM。")
        print("="*64)
        print(" 1. 安装 / 重启后继续（自动判断当前阶段）")
        print(" 2. 查看当前显卡、驱动与自动启动状态（只读）")
        print(" 3. DP 已亮：启用自动启动（BootNext，不改 BootOrder）")
        print(" 4. 取消尚未执行的单次 Trace")
        print(" 5. 关闭本向导安装的自动启动任务")
        print(" 6. 测试 PCIe 带宽及光追能力")
        print(" 7. 仅从源码构建 EFI（无部署）")
        print(" 8. 查看上游 Gen3 / 算力状态")
        print(" 9. 根据本向导备份回退 V19 驱动配置")
        print(" H. 打开中文使用说明")
        print(" 0. 退出")
        try:
            choice=input("请选择：").strip().upper()
            if choice=="0": return
            if choice=="H":
                os.startfile(str(ROOT/"一键使用说明.txt"));continue
            need(choice in actions,"请输入菜单中的选项。")
            fn,needs_admin=actions[choice]
            if needs_admin and not elevate(): return
            fn()
        except (Exception,KeyboardInterrupt) as e:
            print("\n停止：",str(e) or "用户取消")
            print("如曾尝试写入启动项但未验证，请勿重启；保持原启动顺序并检查。")
        input("\n按回车返回主菜单……")

if __name__=="__main__":
    try: main()
    except Exception as e:
        print("无法启动向导：",e)
        sys.exit(1)
