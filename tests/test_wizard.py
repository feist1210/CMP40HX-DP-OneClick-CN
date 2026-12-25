import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch
import importlib.util

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"wizard"))
import launcher_cn as w
import prepare_local as p

STOCK=r"PCI\VEN_10DE&DEV_1F0B&SUBSYS_88041043&REV_A1\EXAMPLE&0&1"
DEVID=STOCK.replace("1F0B","1F07")

class Wizard(unittest.TestCase):
    def test_healthy_default_no_writes(self):
        with patch.object(w,"device",return_value=DEVID),patch.object(w,"read_v19",return_value="known"),patch.object(w,"display_active",return_value=True),patch.object(w,"recovered") as recovery,patch.object(w,"ensure_trial") as trial,patch.object(w,"arm_trial") as arm:
            w.guided()
            recovery.assert_not_called();trial.assert_not_called();arm.assert_not_called()
    def test_stock_prepare_then_arm(self):
        with patch.object(w,"device",return_value=STOCK),patch.object(w,"read_v19",return_value=None),patch.object(w,"display_active",return_value=False),patch.object(w,"recovered"),patch.object(w,"ensure_trial",return_value=("trial","digest")),patch.object(w,"verify_trace",return_value=(False,False)),patch.object(w,"ensure_rom") as rom,patch.object(w,"arm_trial") as arm:
            w.guided()
            rom.assert_called_once();arm.assert_called_once_with("trial")
    def test_pending_not_overwritten(self):
        with patch.object(w,"device",return_value=DEVID),patch.object(w,"read_v19",return_value=None),patch.object(w,"display_active",return_value=False),patch.object(w,"recovered"),patch.object(w,"ensure_trial",return_value=("trial","digest")),patch.object(w,"verify_trace",return_value=(False,True)),patch.object(w,"ensure_rom") as rom,patch.object(w,"arm_trial") as arm:
            w.guided();rom.assert_not_called();arm.assert_not_called()
    def test_v19_no_display_stop(self):
        with patch.object(w,"device",return_value=DEVID),patch.object(w,"read_v19",return_value="known"),patch.object(w,"display_active",return_value=False),patch.object(w,"recovered"),patch.object(w,"ensure_trial",return_value=("trial","digest")),patch.object(w,"verify_trace",return_value=(True,False)),patch.object(w,"one_script") as write,patch.object(w,"arm_trial") as arm:
            w.guided();write.assert_not_called();arm.assert_not_called()
    def test_trace_no_id_abort(self):
        with patch.object(w,"device",return_value=STOCK),patch.object(w,"read_v19",return_value=None),patch.object(w,"display_active",return_value=False),patch.object(w,"recovered"),patch.object(w,"ensure_trial",return_value=("trial","digest")),patch.object(w,"verify_trace",return_value=(True,False)),patch.object(w,"one_script") as write:
            with self.assertRaises(RuntimeError):w.guided()
            write.assert_not_called()
    def test_v19_step_sequence(self):
        with patch.object(w,"device",return_value=DEVID),patch.object(w,"read_v19",return_value=None),patch.object(w,"display_active",return_value=False),patch.object(w,"recovered"),patch.object(w,"ensure_trial",return_value=("trial","digest")),patch.object(w,"verify_trace",return_value=(True,False)),patch.object(w,"ensure_rom"),patch.object(w,"one_script") as write,patch.object(w,"arm_trial") as arm:
            w.guided()
            self.assertEqual(write.call_count,2)
            self.assertEqual(write.call_args_list[-1].args[-1],"--apply")
            arm.assert_called_once_with("trial")
    def test_device_unique_and_board(self):
        with patch.object(w,"capture",return_value=(0,STOCK)):
            self.assertEqual(w.device(),STOCK)
        with patch.object(w,"capture",return_value=(0,STOCK+"\n"+DEVID)):
            with self.assertRaises(RuntimeError):w.device()
        with patch.object(w,"capture",return_value=(0,STOCK.replace("88041043","12341043"))):
            with self.assertRaises(RuntimeError):w.device()
    def test_known_candidate(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d); assets=root/"assets";assets.mkdir()
            f=assets/w.CANDIDATE;f.write_bytes(b"sample")
            with patch.object(w,"ROOT",root),patch.object(p,"TESTED",w.sha(b"sample")):
                self.assertEqual(w.choose_candidate()[0],f)
                f.write_bytes(b"tampered")
                with self.assertRaises(RuntimeError):w.choose_candidate()
    def test_policies_unknown_and_write(self):
        with tempfile.TemporaryDirectory() as d:
            folder=pathlib.Path(d);out=folder/"trial"
            p.render("trial",{"EFI_SHA256":"a"*64,"EFI_TAG":"AAAAAAAA"},out)
            spec=importlib.util.spec_from_file_location("policy_fixture",out/"trial.py")
            t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t)
            target=folder/"mock_esp"
            before=t.policy_snapshot(target)
            self.assertTrue(all(x is None for x in before.values()))
            t.write_policies(target,before)
            self.assertEqual(t.policy_snapshot(target),t.POLICIES)
            (target/"GEN3.CFG").write_bytes(b"unknown")
            with self.assertRaises(RuntimeError):t.policy_snapshot(target)
    def test_no_multiple_2070(self):
        with patch.object(w,"capture",return_value=(0,"0x1f0710de, Enabled\n0x1f0710de, Disabled")):
            self.assertFalse(w.display_active())
        with patch.object(w,"capture",return_value=(0,"0x1f0710de, Enabled")):
            self.assertTrue(w.display_active())
if __name__=="__main__": unittest.main()
