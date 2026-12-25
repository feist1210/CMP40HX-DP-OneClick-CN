"""Installer for a guarded, rearm-on-success BootNext scheduled task."""
import ctypes
import os
from pathlib import Path
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

import daily
import trial as t

HERE = Path(__file__).resolve().parent
TASK = r"\CMP40HX Verified DP BootNext __EFI_TAG__"
NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
ESP_GUID = "__ESP_GUID__"
SUBDIR = "CMP40HX_BootNext___EFI_TAG__"

def need(cond, msg):
    if not cond:
        raise RuntimeError(msg)

def sysdir():
    buf = ctypes.create_unicode_buffer(32768)
    n = ctypes.windll.kernel32.GetSystemDirectoryW(buf, len(buf))
    need(0 < n < len(buf), "Cannot find Windows System32")
    return Path(buf.value)

def program_files():
    # Use the OS known folder, not an environment override.
    buf = ctypes.create_unicode_buffer(32768)
    hr = ctypes.windll.shell32.SHGetFolderPathW(None, 0x0026, None, 0, buf)
    need(hr == 0 and buf.value, "Cannot find Program Files")
    return Path(buf.value)

def windows_dir():
    buf = ctypes.create_unicode_buffer(32768)
    n = ctypes.windll.kernel32.GetWindowsDirectoryW(buf, len(buf))
    need(0 < n < len(buf), "Cannot locate Windows")
    return Path(buf.value)

def installed():
    return program_files() / SUBDIR

def check_normal_dir(path):
    attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
    need(attrs != -1 and attrs != 0xFFFFFFFF and attrs & 16 and not attrs & 1024,
         "Directory missing or reparse point: "+str(path))

def run(args, check=True, timeout=90):
    p = subprocess.run([str(x) for x in args], stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=timeout, cwd=str(sysdir()))
    raw=p.stdout
    if raw.startswith((b"\xff\xfe",b"\xfe\xff")):
        output=raw.decode("utf-16",errors="replace")
    elif raw and raw.count(b"\0")>len(raw)//5:
        output=raw.decode("utf-16le",errors="replace")
    else:
        output=raw.decode("oem" if os.name=="nt" else "utf-8",errors="replace")
    if check and p.returncode:
        raise RuntimeError(str(args[0])+" failed ("+str(p.returncode)+"): "+output.strip())
    return p.returncode,output

def sch(*args,check=True):
    return run([sysdir()/"schtasks.exe",*args],check=check)

def xml_for(exe,root):
    # SYSTEM executes a native helper in a newly created, restricted Program Files folder.
    # No Downloads/Python/PowerShell execution under SYSTEM.
    return f'''<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="{NS["t"]}">
  <RegistrationInfo><Description>Rearm the verified CMP40HX Trace BootNext only after an active display is confirmed. Never writes BootOrder.</Description></RegistrationInfo>
  <Triggers>
    <BootTrigger><Enabled>true</Enabled><Delay>PT1M</Delay></BootTrigger>
    <LogonTrigger><Enabled>true</Enabled><Delay>PT30S</Delay></LogonTrigger>
  </Triggers>
  <Principals><Principal id="System"><UserId>S-1-5-18</UserId><RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><AllowHardTerminate>true</AllowHardTerminate><StartWhenAvailable>true</StartWhenAvailable><RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable><AllowStartOnDemand>true</AllowStartOnDemand><Enabled>true</Enabled><Hidden>false</Hidden><ExecutionTimeLimit>PT3M</ExecutionTimeLimit></Settings>
  <Actions Context="System"><Exec><Command>{escape(str(exe))}</Command><Arguments>auto</Arguments><WorkingDirectory>{escape(str(root))}</WorkingDirectory></Exec></Actions>
</Task>'''

def task_xml():
    # Query errors are not interpreted as proof of task absence except for install precheck.
    rc, out = sch("/Query","/TN",TASK,"/XML",check=False)
    if rc: return None
    start=out.find("<Task")
    need(start>=0,"Cannot parse scheduled task XML")
    # Start at root instead of XML encoding declaration to parse decoded text safely.
    return ET.fromstring(out[start:])

def ensure_task(root):
    el=task_xml()
    need(el is not None,"Scheduled task missing or query failed")
    actions=el.findall("t:Actions/*",NS)
    need(len(actions)==1 and actions[0].tag.endswith("}Exec"),"Task action mismatch")
    def get(node, tag):
        return node.findtext(tag, default="", namespaces=NS)
    need(Path(get(actions[0],"t:Command"))==root/"BootNextRunner.exe"
         and get(actions[0],"t:Arguments").strip()=="auto"
         and Path(get(actions[0],"t:WorkingDirectory"))==root,"Task command mismatch")
    user=get(el,"t:Principals/t:Principal/t:UserId").casefold()
    need(user in ("s-1-5-18","system",r"nt authority\system"),"Task account mismatch")
    triggers=el.findall("t:Triggers/*",NS)
    need(sorted(x.tag.split("}")[-1] for x in triggers)==["BootTrigger","LogonTrigger"],"Task trigger mismatch")
    need(get(el,"t:Settings/t:MultipleInstancesPolicy")=="IgnoreNew","Task concurrency policy mismatch")
    return el

def preflight(h):
    need(str(t.mount_esp()).lower()==ESP_GUID,"Unexpected ESP GPT identity")
    raw,order,option,slot=daily.verify_efi(h)
    nextv=h.read_var("BootNext")
    target=struct.pack("<H",slot)
    print("Verified existing Trace:",daily.slot_name(slot))
    print("BootOrder:",raw.hex(),"BootNext:",nextv.hex() if nextv else "none")
    return raw,option,slot,nextv

def runner(root, mode, check=True):
    rc,out=run([root/"BootNextRunner.exe",mode],check=False,timeout=150)
    print(out.rstrip())
    if check: need(rc==0,"Native runner failed; no automatic restart")
    return rc

def install(h):
    root=installed()
    check_normal_dir(root.parent)
    need(not root.exists() and not root.is_symlink(),"Installation folder already exists. Run STATUS or DISABLE; no overwrite.")
    need(task_xml() is None,"Existing task already present. No overwrite.")
    raw, option, slot, nextv=preflight(h)
    daily.verify_active()
    target=struct.pack("<H",slot)
    need(nextv is None or nextv==target,"Another BootNext is pending. No changes.")
    print("将创建 Windows 自动启动任务，保留永久 BootOrder 和原 EFI 文件。")
    print("先安排一次启动；之后每次仅在 V19 和活动显示验证通过时自动安排。")
    print("Windows 必须正常启动，且任务运行成功后才能进行下一次重启。")
    print("须具备已测试的 Windows 恢复路线；如启用设备加密请准备恢复密钥。")
    print("不会自动重启，无法恢复时不要继续。")
    need(input("输入大写 READY 安装任务并安排一次启动：").strip()=="READY","Canceled before installation")
    csc=windows_dir()/"Microsoft.NET"/"Framework64"/"v4.0.30319"/"csc.exe"
    need(csc.is_file(),"64-bit Windows .NET Framework C# compiler missing. No installation.")
    need(h.read_var("BootOrder")==raw and h.read_var("BootNext")==nextv
         and h.read_var(daily.slot_name(slot))==option,"Firmware changed during confirmation")
    # Create a fresh folder under protected Program Files, then restrict inheritance and ownership.
    root.mkdir()
    check_normal_dir(root)
    icacls=sysdir()/"icacls.exe"
    run([icacls,root,"/inheritance:r","/grant:r","*S-1-5-18:(OI)(CI)F","*S-1-5-32-544:(OI)(CI)F"])
    run([icacls,root,"/setowner","*S-1-5-32-544"])
    # No existing privileged files are overwritten. Only locally compiled code is run.
    (root/"target.bin").write_bytes(target)
    (root/"expected.bin").write_bytes(option)
    (root/"source.cs").write_bytes((HERE/"Runner.cs").read_bytes())
    exe=root/"BootNextRunner.exe"
    _,out=run([csc,"/nologo","/target:exe","/platform:x64","/optimize+","/out:"+str(exe),root/"source.cs"],timeout=120)
    print(out.rstrip())
    need(exe.is_file(),"Compiler did not produce executable")
    runner(root,"check")
    xml=root/"task.xml"
    xml.write_text(xml_for(exe,root),encoding="utf-16")
    registered=False
    try:
        # No /F: never intentionally replace a task with the same name.
        sch("/Create","/TN",TASK,"/XML",str(xml),"/RU","SYSTEM")
        registered=True
        ensure_task(root)
        need(h.read_var("BootOrder")==raw and h.read_var("BootNext")==nextv
             and h.read_var(daily.slot_name(slot))==option,"Firmware changed before first arm")
        runner(root,"initial")
        need(h.read_var("BootNext")==target and h.read_var("BootOrder")==raw,"Final firmware verification failed")
        print("INSTALLED + ARMED: "+daily.slot_name(slot)+"; permanent BootOrder untouched.")
        print("验证此消息后才手动重启；Windows 启动后至少等待 2 分钟。")
        print("下次重启前，请使用向导菜单 2 检查任务及下次启动。")
    except Exception:
        if registered:
            try:
                sch("/Change","/TN",TASK,"/DISABLE")
                print("Automatic task disabled after installation failure.")
            except Exception as e:
                print("Could not verify task disabled:",e)
        print("Use 02_STATUS.cmd; do not reboot with unverified BootNext.")
        raise

def status(h):
    root=installed()
    raw,option,slot,nextv=preflight(h)
    if not root.exists():
        print("NOT INSTALLED. Read-only status.")
        return
    check_normal_dir(root)
    el=ensure_task(root)
    print("任务启用状态：",el.findtext("t:Settings/t:Enabled",default="unknown",namespaces=NS))
    print("任务查询：")
    print(sch("/Query","/TN",TASK,"/FO","LIST","/V")[1].rstrip())
    log=root/"activity.log"
    if log.is_file():
        print("近期运行日志：")
        print("\n".join(log.read_text(encoding="utf-8-sig",errors="replace").splitlines()[-14:]))
    try: daily.verify_active()
    except Exception as e: print("DISPLAY NOT CONFIRMED:",e)
    if nextv==struct.pack("<H",slot):
        print("READY FOR NEXT BOOT：下次精确 Trace BootNext 已安排。")
    else:
        print("下次 Trace 未安排；不要重启并期待 DP 正常。")
    print("只读状态，未修改启动变量。")

def disable(h):
    root=installed()
    check_normal_dir(root)
    ensure_task(root)
    sch("/Change","/TN",TASK,"/DISABLE")
    el=ensure_task(root)
    need(el.findtext("t:Settings/t:Enabled",default="",namespaces=NS).lower()=="false","Task disable not verified")
    # End any running copy. A return code when no instance exists is harmless;
    # the native global mutex also prevents Cancel racing an active copy.
    sch("/End","/TN",TASK,check=False)
    runner(root,"cancel")
    print("已停用：保留任务用于诊断，EFI 文件及 BootOrder 未变。")
    print("No automatic reboot. See repository recovery guide before re-enabling; no privileged files overwritten.")

def arm_once(h):
    root=installed()
    check_normal_dir(root)
    ensure_task(root)
    raw,option,slot,nextv=preflight(h)
    target=struct.pack("<H",slot)
    need((root/"target.bin").read_bytes()==target and (root/"expected.bin").read_bytes()==option,
         "Installed target differs from verified existing Trace")
    need(nextv is None or nextv==target,"Another BootNext is pending.")
    print("手动单次恢复；不写 BootOrder，不自动重启。")
    print("Have a tested local recovery path and BitLocker key if applicable.")
    need(input("输入大写 READY 安排一次经过验证的 Trace：").strip()=="READY","Canceled")
    runner(root,"initial")
    need(h.read_var("BootNext")==target and h.read_var("BootOrder")==raw,"Final readback failed.")
    print("ARMED: exact Trace; BootOrder unchanged.")

def main():
    need(os.name=="nt","Run on target Windows, not WSL")
    need(ctypes.windll.shell32.IsUserAnAdmin(),"Run CMD as Administrator")
    import uefi_boot_helper as h
    h.enable_sysenv_priv()
    need(len(sys.argv)==2,"Use provided CMD")
    {"install":install,"status":status,"disable":disable,"arm":arm_once}[sys.argv[1]](h)
if __name__=="__main__":
    try: main()
    except Exception as e:
        print("停止：",e)
        print("如果尝试设置 BootNext 但未获得校验结果，请勿重启。")
        sys.exit(1)
