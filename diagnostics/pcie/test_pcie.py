import unittest
import pcie_check as p
class Test(unittest.TestCase):
    def test_bdf(self):
        self.assertEqual(p.parse_bdf("00000000:05:00.0"),(0,5,0,0))
        self.assertEqual(p.parse_bdf("0000:05:00.0"),(0,5,0,0))
        with self.assertRaises(RuntimeError):p.parse_bdf("05")
    def test_buckets(self):
        self.assertIn("Strong evidence",p.result_label(12,11))
        self.assertIn("ruled out",p.result_label(7,6))
        self.assertIn("no independent",p.result_label(3.7,3.6))
    def test_measure_uses_decimal_GB_and_sync(self):
        times=iter([10,10.5,11,11.5])
        calls=[]; syncs=[]
        v=p.measure(lambda:calls.append(1),lambda:syncs.append(1),100000000,5,2,lambda:next(times))
        self.assertEqual(v,[1.,1.])
        self.assertEqual(len(calls),10)
        self.assertEqual(len(syncs),4)
    def test_nonpositive_elapsed(self):
        with self.assertRaises(RuntimeError):p.measure(lambda:None,lambda:None,1,1,1,lambda:0)
if __name__=="__main__":unittest.main()
