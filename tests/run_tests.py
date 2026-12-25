"""离线自测；仅在临时目录生成模拟模板，不访问 ESP/NVRAM/Windows 注册表。"""
from pathlib import Path
import os
import hashlib
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"windows/boot"))
import prepare_local as p

def run(folder, pattern, extra=()):
    env=os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"]="1"
    env["PYTHONPATH"]=os.pathsep.join(map(str,extra))
    subprocess.run([sys.executable,"-m","unittest","discover","-s",str(folder),"-p",pattern,"-v"],env=env,check=True)

def main():
    with tempfile.TemporaryDirectory() as td:
        out=Path(td)/"trial"
        dummy=b"offline test fixture - not EFI"
        digest=hashlib.sha256(dummy).hexdigest()
        p.render("trial",{"EFI_SHA256":digest,"EFI_TAG":digest[:8].upper()},out)
        (out/"40HX-DP-DEVID-UNTESTED.efi").write_bytes(dummy)
        for pattern in ("test_trial.py","test_trace_option.py","test_esp_lookup.py"):
            run(ROOT/"tests",pattern,[out])
        auto_out=Path(td)/"auto"
        p.render("auto",{"EFI_SHA256":digest,"EFI_TAG":digest[:8].upper(),"ESP_GUID":"12345678-1234-1234-1234-123456789abc",
                        "GPU_INSTANCE":r"PCI\VEN_10DE&DEV_1F07&SUBSYS_88041043&REV_A1\EXAMPLE&0&1",
                        "V19_SHA256":"b"*64,"BOOT_SLOT":4},auto_out)
        run(ROOT/"tests","test_auto.py",[auto_out])
    run(ROOT/"tests","test_release.py")
    run(ROOT/"tests","test_wizard.py")
    for name in ("pcie","dxr"): run(ROOT/"diagnostics"/name,"test_*.py")
    print("离线自测通过；不代表实机安装认证。")

if __name__=="__main__":main()
