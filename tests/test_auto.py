import unittest
from pathlib import Path
import xml.etree.ElementTree as ET
from unittest.mock import patch
import auto

class Fake:
    def __init__(self,vars):
        self.vars=vars
    def read_var(self,name):
        return self.vars.get(name)

class AutoTests(unittest.TestCase):
    def test_exact_pinned(self):
        h=Fake({"Boot0003":b"same","Boot0004":b"same"})
        self.assertEqual(auto.daily.get_slot(h,(0,3),b"same"),4)
    def test_refuse_duplicate_fallback(self):
        h=Fake({"Boot0003":b"same","Boot0004":b"wrong"})
        with self.assertRaises(RuntimeError):
            auto.daily.get_slot(h,(0,3),b"same")
    def test_task_config(self):
        root=Path("C:/Program Files")/auto.SUBDIR
        el=ET.fromstring(auto.xml_for(root/"BootNextRunner.exe",root))
        with patch.object(auto,"task_xml",return_value=el):
            self.assertIs(auto.ensure_task(root),el)
        self.assertEqual(el.findtext("t:Triggers/t:BootTrigger/t:Delay",namespaces=auto.NS),"PT1M")
        self.assertEqual(el.findtext("t:Triggers/t:LogonTrigger/t:Delay",namespaces=auto.NS),"PT30S")
        self.assertEqual(el.findtext("t:Principals/t:Principal/t:UserId",namespaces=auto.NS),"S-1-5-18")
    def test_wrong_task(self):
        root=Path("C:/Program Files")/auto.SUBDIR
        el=ET.fromstring(auto.xml_for(root/"unrelated.exe",root))
        with patch.object(auto,"task_xml",return_value=el),self.assertRaises(RuntimeError):
            auto.ensure_task(root)
if __name__=="__main__": unittest.main()
