import struct
import unittest
from unittest.mock import patch
import trial
class Fake:
    def build_load_option(self,hd,desc,path):
        d=(desc+'\0').encode('utf-16le')
        dp=b'\x7f\xff\x04\x00'
        return struct.pack('<IH',1,len(dp))+d+dp
class TestTrace(unittest.TestCase):
    def test_only_trace(self):
        self.assertEqual(trial.TRACE_OPTION,b'-\0-\0t\0r\0a\0c\0e\0\0\0')
        self.assertEqual(trial.TRACE_OPTION.decode('utf-16le').rstrip('\0'),'--trace')
    def test_append_optional_data(self):
        h=Fake()
        with patch.object(trial,'mount_esp',return_value='guid'),patch.object(trial,'ordered_slots',return_value=(b'order',(0,1))),patch.object(trial,'matching_hd',return_value=b'hd'):
            order,slots,options=trial.preflight(h)
        self.assertEqual(order,b'order')
        self.assertEqual(slots,(0,1))
        self.assertEqual(options,h.build_load_option(b'hd',trial.DESC,trial.TRIAL_PATH)+trial.TRACE_OPTION)
        length=struct.unpack_from('<H',options,4)[0]
        pos=6
        while options[pos:pos+2]!=b'\0\0':pos+=2
        self.assertEqual(options[pos+2+length:],trial.TRACE_OPTION)
if __name__=='__main__':unittest.main()
