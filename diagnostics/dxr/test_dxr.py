import ctypes as C
import unittest
import uuid
import dxr_check as d
class Test(unittest.TestCase):
 def test_guid(self):
  self.assertEqual(bytes(d.guid(d.IID_ID3D12Device)),uuid.UUID(d.IID_ID3D12Device).bytes_le)
  self.assertEqual(C.sizeof(d.GUID),16)
 def test_structure(self):
  self.assertEqual(C.sizeof(d.Options5),12)
  self.assertEqual(d.AdapterDesc1.VendorId.offset,256)
  if C.sizeof(C.c_void_p)==8:
   self.assertEqual(C.sizeof(d.AdapterDesc1),312)
   self.assertEqual(d.AdapterDesc1.Flags.offset,304)
 def test_exact_identity(self):
  a=d.AdapterDesc1();a.VendorId=d.VENDOR;a.DeviceId=d.DEVICE;a.SubSysId=d.SUBSYSTEM
  self.assertTrue(d.match(a))
  a.Flags=2;self.assertFalse(d.match(a))
  a.Flags=0;a.SubSysId=0;self.assertFalse(d.match(a))
 def test_tiers(self):
  self.assertEqual(d.tier_name(0),"NOT SUPPORTED")
  self.assertEqual(d.tier_name(10),"Tier 1.0")
  self.assertEqual(d.tier_name(11),"Tier 1.1")
  self.assertEqual(d.tier_name(12),"Tier 1.2")
if __name__=="__main__":unittest.main()
