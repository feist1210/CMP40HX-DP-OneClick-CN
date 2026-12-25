"""Read-only Windows storage queries for the mounted EFI System Partition.
No raw disk reads/writes, no partition edits, no firmware writes.
"""
import ctypes
import struct
import uuid

# winioctl.h: CTL_CODE(FILE_DEVICE_DISK, 0x12/0x14, METHOD_BUFFERED, FILE_ANY_ACCESS)
IOCTL_DISK_GET_PARTITION_INFO_EX = 0x00070048
IOCTL_DISK_GET_DRIVE_LAYOUT_EX = 0x00070050
IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS = 0x00560000
GPT = 1
ESP_TYPE = uuid.UUID("c12a7328-f81f-11d2-ba4b-00a0c93ec93b")
PARTITION_SIZE = 144
LAYOUT_HEADER_SIZE = 48


def parse_partition(data):
    if len(data) < PARTITION_SIZE:
        raise ValueError("Partition metadata truncated.")
    style, offset, length, number = struct.unpack_from("<I4xqqI", data)
    if style != GPT:
        raise ValueError("Mounted partition is not GPT.")
    if offset < 0 or length <= 0 or not number:
        raise ValueError("Invalid GPT partition geometry.")
    kind = uuid.UUID(bytes_le=data[32:48])
    guid = uuid.UUID(bytes_le=data[48:64])
    if kind.int == 0 or guid.int == 0:
        raise ValueError("Missing GPT metadata.")
    return (guid, kind, offset, length)


def parse_extent(data):
    if len(data) < 32:
        raise ValueError("Volume extent metadata truncated.")
    count, disk, offset, length = struct.unpack_from("<I4xI4xqq", data)
    if count != 1 or offset < 0 or length <= 0:
        raise ValueError("Expected precisely one physical disk extent.")
    return disk, offset, length


def find_partition(data, offset, length):
    if len(data) < LAYOUT_HEADER_SIZE:
        raise ValueError("Drive layout metadata truncated.")
    style, count = struct.unpack_from("<II", data)
    if style != GPT or not 0 < count <= (len(data)-LAYOUT_HEADER_SIZE)//PARTITION_SIZE:
        raise ValueError("Drive layout is not valid GPT metadata.")
    matches = []
    for n in range(count):
        start = LAYOUT_HEADER_SIZE + n * PARTITION_SIZE
        p = data[start:start+PARTITION_SIZE]
        if struct.unpack_from("<qq", p, 8) == (offset, length):
            matches.append(parse_partition(p))
    if len(matches) != 1:
        raise ValueError("Volume extent cannot be uniquely matched to a GPT partition.")
    return matches[0]


def ioctl(path, code, size):
    # These APIs are called only on Windows. Request no data read/write permissions.
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    control = kernel.DeviceIoControl
    control.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                        wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    control.restype = wintypes.BOOL
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    # OPEN_EXISTING=3, FILE_SHARE_READ|FILE_SHARE_WRITE=3, dwDesiredAccess=0
    handle = create(path, 0, 3, None, 3, 0, None)
    if handle == ctypes.c_void_p(-1).value or handle is None:
        error = ctypes.get_last_error()
        raise OSError(error, "CreateFileW " + path + ": " + ctypes.FormatError(error))
    try:
        buf = ctypes.create_string_buffer(size)
        returned = wintypes.DWORD()
        if not control(handle, code, None, 0, buf, len(buf), ctypes.byref(returned), None):
            error = ctypes.get_last_error()
            raise OSError(error, f"DeviceIoControl {path} 0x{code:08X}: " + ctypes.FormatError(error))
        if returned.value > size:
            raise RuntimeError("Invalid response length.")
        return buf.raw[:returned.value]
    finally:
        close(handle)


def identify_drive(letter, query=ioctl):
    if len(letter) != 2 or not letter[0].isascii() or not letter[0].isalpha() or letter[1] != ":":
        raise ValueError("Invalid drive letter.")
    path = "\\\\.\\" + letter.upper()
    errors = []
    try:
        guid, kind, _, _ = parse_partition(query(path, IOCTL_DISK_GET_PARTITION_INFO_EX, 4096))
        if kind != ESP_TYPE:
            raise RuntimeError("S: is not an EFI System Partition; refusing all writes.")
        return guid, "direct partition metadata"
    except (OSError, ValueError) as e:
        errors.append(str(e))
        print("Direct ESP metadata unavailable:", e)
    # If volume-level partition info is unsupported, match the volume's single
    # exact physical extent to a unique GPT entry on the identified disk.
    try:
        disk, offset, length = parse_extent(query(path, IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS, 4096))
        layout = query("\\\\.\\PhysicalDrive" + str(disk), IOCTL_DISK_GET_DRIVE_LAYOUT_EX, 1024*1024)
        guid, kind, _, _ = find_partition(layout, offset, length)
        if kind != ESP_TYPE:
            raise RuntimeError("S: maps to a non-ESP partition; refusing all writes.")
        return guid, "single physical extent + exact GPT entry"
    except (OSError, ValueError) as e:
        errors.append(str(e))
        raise RuntimeError("Read-only ESP lookup failed: " + " | ".join(errors)) from e
