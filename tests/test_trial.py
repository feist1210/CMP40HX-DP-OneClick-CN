import struct
import unittest
import uuid
import trial

class Fake:
    def __init__(self):
        self.data = {"BootOrder": b"\x00\x00\x01\x00", "Boot0000": b"old", "Boot0001": b"windows"}
        self.writes = []
    def read_var(self, name):
        return self.data.get(name)
    def write_var(self, name, value):
        self.writes.append((name, value))
        if value:
            self.data[name] = value
        else:
            self.data.pop(name, None)
    @staticmethod
    def parse_load_option(raw):
        return 1, "test", raw
    @staticmethod
    def extract_hd_node(raw):
        return raw[:42]

class TestGuard(unittest.TestCase):
    def setUp(self):
        self.h = Fake()
        self.prior, self.order = trial.ordered_slots(self.h)
        self.opt = b"new"
    def test_arm_cancel(self):
        n = trial.choose_slot(self.h, self.order, self.opt)
        self.assertEqual(n, 2)
        trial.safe_arm(self.h, self.prior, self.order, n, self.opt)
        self.assertEqual(self.h.data["BootNext"], b"\x02\x00")
        self.assertEqual(self.h.data["BootOrder"], self.prior)
        trial.safe_cancel(self.h, self.opt)
        self.assertNotIn("BootNext", self.h.data)
        self.assertEqual(self.h.data["BootOrder"], self.prior)
        self.assertEqual(self.h.data["Boot0000"], b"old")
        self.assertEqual(self.h.data["Boot0001"], b"windows")
    def test_pending_next(self):
        self.h.data["BootNext"] = b"\x01\x00"
        with self.assertRaises(RuntimeError):
            trial.safe_arm(self.h, self.prior, self.order, 2, self.opt)
        with self.assertRaises(RuntimeError):
            trial.safe_cancel(self.h, self.opt)
        self.assertEqual(self.h.writes, [])
    def test_occupied(self):
        self.h.data["Boot0002"] = b"other"
        with self.assertRaises(RuntimeError):
            trial.safe_arm(self.h, self.prior, self.order, 2, self.opt)
        self.assertEqual(trial.choose_slot(self.h, self.order, self.opt), 3)
        self.assertEqual(self.h.writes, [])
    def test_changed_order(self):
        self.h.data["BootOrder"] = b"\x01\x00"
        with self.assertRaises(RuntimeError):
            trial.safe_arm(self.h, self.prior, self.order, 2, self.opt)
        self.assertEqual(self.h.writes, [])
    def test_wrong_option(self):
        self.h.data["BootNext"] = b"\x02\x00"
        self.h.data["Boot0002"] = b"other"
        with self.assertRaises(RuntimeError):
            trial.safe_cancel(self.h, self.opt)
        self.assertEqual(self.h.writes, [])
    def test_reuse_exact(self):
        self.h.data["Boot0004"] = self.opt
        self.assertEqual(trial.choose_slot(self.h, self.order, self.opt), 4)
        trial.safe_arm(self.h, self.prior, self.order, 4, self.opt)
        self.assertEqual(self.h.writes, [("BootNext", b"\x04\x00")])
    def test_disk_guid(self):
        guid = uuid.uuid4()
        hd = struct.pack("<BBHIQQ", 4,1,42,1,2048,10000)+guid.bytes_le+b"\x02\x02"
        fp = (trial.BOOTMGR+"\0").encode("utf-16le")
        self.h.data["Boot0001"]=hd+struct.pack("<BBH",4,4,4+len(fp))+fp+b"\x7f\xff\x04\x00"
        self.h.data.pop("Boot0000")
        self.assertEqual(trial.matching_hd(self.h, self.order, guid), hd)
        with self.assertRaises(RuntimeError):
            trial.matching_hd(self.h, self.order, uuid.uuid4())
    def test_candidate_integrity(self):
        self.assertEqual(trial.sha(trial.CANDIDATE), trial.EXPECTED)

if __name__ == "__main__":
    unittest.main()
