import struct
import unittest
import uuid
import esp_lookup as e

GUID = uuid.UUID("01234567-89ab-cdef-0123-456789abcdef")
OFFSET = 1048576
LENGTH = 300*1024*1024
def partition(kind=e.ESP_TYPE, guid=GUID, offset=OFFSET, length=LENGTH):
    buf = bytearray(144)
    struct.pack_into("<I4xqqI", buf, 0, 1, offset, length, 1)
    buf[32:48] = kind.bytes_le
    buf[48:64] = guid.bytes_le
    return bytes(buf)
def extent():
    return struct.pack("<I4xI4xqq", 1, 3, OFFSET, LENGTH)
def layout(*parts):
    header = bytearray(48)
    struct.pack_into("<II", header, 0, 1, len(parts))
    return bytes(header)+b"".join(parts)

class TestESP(unittest.TestCase):
    def test_direct(self):
        def query(path, code, size):
            self.assertEqual(path, r"\\.\S:")
            self.assertEqual(code, e.IOCTL_DISK_GET_PARTITION_INFO_EX)
            return partition()
        self.assertEqual(e.identify_drive("S:", query)[0], GUID)
    def test_fallback(self):
        def query(path, code, size):
            if code == e.IOCTL_DISK_GET_PARTITION_INFO_EX:
                raise OSError("mock not supported")
            if code == e.IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS:
                return extent()
            self.assertEqual(path, r"\\.\PhysicalDrive3")
            self.assertEqual(code, e.IOCTL_DISK_GET_DRIVE_LAYOUT_EX)
            return layout(partition(offset=OFFSET+LENGTH), partition())
        self.assertEqual(e.identify_drive("S:", query)[0], GUID)
    def test_non_esp(self):
        calls=[]
        def query(path, code, size):
            calls.append(code)
            return partition(kind=uuid.UUID("ebd0a0a2-b9e5-4433-87c0-68b6b72699c7"))
        with self.assertRaises(RuntimeError):
            e.identify_drive("S:", query)
        self.assertEqual(len(calls),1)
    def test_wrong_extent(self):
        with self.assertRaises(ValueError):
            e.find_partition(layout(partition()), OFFSET+512, LENGTH)
    def test_ambiguous_extent(self):
        with self.assertRaises(ValueError):
            e.find_partition(layout(partition(),partition()), OFFSET, LENGTH)
    def test_truncated(self):
        for data in [b"", b"\0"*143]:
            with self.assertRaises(ValueError):
                e.parse_partition(data)
    def test_multiple_extents(self):
        data = struct.pack("<I4xI4xqq", 2,3,OFFSET,LENGTH)
        with self.assertRaises(ValueError):
            e.parse_extent(data)
    def test_layout_truncated(self):
        with self.assertRaises(ValueError):
            e.find_partition(layout(partition())[:-1], OFFSET, LENGTH)
    def test_zero_guid(self):
        with self.assertRaises(ValueError):
            e.parse_partition(partition(guid=uuid.UUID(int=0)))
    def test_invalid_letter(self):
        with self.assertRaises(ValueError):
            e.identify_drive("C:\\", lambda *a: None)
if __name__ == "__main__":
    unittest.main()
