import pathlib
import sys
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"windows/boot"))
import prepare_local as p
from prepare_rom import extract, prepare
import apply_v19

class Release(unittest.TestCase):
    def test_templates(self):
        data = {"EFI_SHA256":"a"*64, "EFI_TAG":"AAAAAAAA", "ESP_GUID":"12345678-1234-1234-1234-123456789abc",
                "GPU_INSTANCE":r"PCI\VEN_10DE&DEV_1F07&SUBSYS_88041043&REV_A1\EXAMPLE&0&1",
                "V19_SHA256":"b"*64,"BOOT_SLOT":4}
        with tempfile.TemporaryDirectory() as td:
            for mode in ("trial","auto"):
                out=pathlib.Path(td)/mode
                p.render(mode,data,out)
                for f in out.glob("*.py"): compile(f.read_text(encoding="utf-8"),str(f),"exec")
                helper=(out/"uefi_boot_helper.py").read_text(encoding="utf-8")
                self.assertNotIn('write_var("BootOrder"',helper)
                self.assertNotIn('--install-daily',helper)
            cs=(pathlib.Path(td)/"auto/Runner.cs").read_text(encoding="utf-8")
            self.assertEqual(cs.count('SetFirmwareEnvironmentVariableExW("BootNext"'),1)
            self.assertNotIn('SetFirmwareEnvironmentVariableExW("BootOrder"',cs)
            self.assertIn('if(auto && !ActiveDisplay())',cs)
    def test_rom_unknown(self):
        with self.assertRaises(ValueError): extract(b"NVGI")
        with self.assertRaises(ValueError): prepare(bytes(327168))
    def test_rm_configuration(self):
        self.assertEqual(apply_v19.RM["RMI2cValidatedPortMask"],0xEE)
        self.assertEqual(apply_v19.RM["RMEnableIMP"],0)
        self.assertEqual(apply_v19.RM["RMPcieLinkSpeed"],5)
        self.assertNotIn("DevicesConnected",apply_v19.RM)
        val=(b"\x01\x02",3)
        self.assertEqual(apply_v19.decode(apply_v19.encode(val)),val)

if __name__=="__main__": unittest.main()
