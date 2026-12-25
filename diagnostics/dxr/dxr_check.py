"""Query DirectX raytracing support on the exact CMP40HX-as-RTX2070 adapter.
No GPU rendering workload or persistent configuration changes.
"""
import ctypes as C
import datetime
import os
from pathlib import Path
import struct
import sys
import uuid

I32=C.c_int32
U32=C.c_uint32
P=C.c_void_p
SIZE=C.c_size_t
PP=C.POINTER(P)
DXGI_ERROR_NOT_FOUND=0x887A0002
IID_IDXGIFactory1="770aae78-f26f-4dba-a829-253c83d1b387"
IID_ID3D12Device="189819f1-1db6-4b57-be54-1821339b85f7"
IID_ID3D12Device5="8b4f173b-2fea-4b80-8f58-4307191ab95d"
VENDOR=0x10DE
DEVICE=0x1F07
SUBSYSTEM=0x88041043

class GUID(C.Structure):
    _fields_=[("Data1",U32),("Data2",C.c_uint16),("Data3",C.c_uint16),("Data4",C.c_ubyte*8)]

def guid(s):
    return GUID.from_buffer_copy(uuid.UUID(s).bytes_le)

class LUID(C.Structure):
    _fields_=[("LowPart",U32),("HighPart",I32)]

class AdapterDesc1(C.Structure):
    _fields_=[("Description",C.c_uint16*128),("VendorId",U32),("DeviceId",U32),
        ("SubSysId",U32),("Revision",U32),("DedicatedVideoMemory",SIZE),
        ("DedicatedSystemMemory",SIZE),("SharedSystemMemory",SIZE),
        ("AdapterLuid",LUID),("Flags",U32)]

class Options5(C.Structure):
    _fields_=[("SRVOnlyTiledResourceTier3",I32),("RenderPassesTier",I32),("RaytracingTier",I32)]

class ShaderModel(C.Structure):
    _fields_=[("HighestShaderModel",I32)]

def check(hr,why):
    if hr<0:
        raise RuntimeError(f"{why}: HRESULT 0x{hr&0xffffffff:08X}")

def description(d):
    return bytes(d.Description).decode("utf-16le",errors="replace").split("\0",1)[0]

def match(d):
    return d.VendorId==VENDOR and d.DeviceId==DEVICE and d.SubSysId==SUBSYSTEM and not d.Flags&2

def tier_name(n):
    return {0:"NOT SUPPORTED",10:"Tier 1.0",11:"Tier 1.1",12:"Tier 1.2"}.get(n,f"Unknown numeric tier {n}")

def method(ptr,index,restype,*argtypes):
    if not ptr.value:
        raise RuntimeError("Null COM pointer")
    vtbl=C.cast(ptr,C.POINTER(C.POINTER(P))).contents
    addr=vtbl[index]
    if not addr:
        raise RuntimeError("Null COM method")
    return C.WINFUNCTYPE(restype,P,*argtypes)(addr)

def release(ptr):
    if ptr and ptr.value:
        method(ptr,2,U32)(ptr)
        ptr.value=None

def system_dir():
    kernel=C.WinDLL("kernel32",use_last_error=True)
    kernel.GetSystemDirectoryW.argtypes=[C.c_wchar_p,U32]
    kernel.GetSystemDirectoryW.restype=U32
    buf=C.create_unicode_buffer(32768)
    n=kernel.GetSystemDirectoryW(buf,len(buf))
    if not 0<n<len(buf):
        raise RuntimeError("Could not locate system DLL directory")
    return Path(buf.value)

def probe():
    if os.name!="nt" or struct.calcsize("P")!=8:
        raise RuntimeError("Run using 64-bit Python on Windows.")
    folder=system_dir()
    dxgi=C.WinDLL(str(folder/"dxgi.dll"))
    d3d=C.WinDLL(str(folder/"d3d12.dll"))
    create_factory=dxgi.CreateDXGIFactory1
    create_factory.argtypes=[C.POINTER(GUID),PP]
    create_factory.restype=I32
    create_device=d3d.D3D12CreateDevice
    create_device.argtypes=[P,I32,C.POINTER(GUID),PP]
    create_device.restype=I32
    factory=P(); device=P(); device5=P()
    matched=[]
    try:
        check(create_factory(C.byref(guid(IID_IDXGIFactory1)),C.byref(factory)),"CreateDXGIFactory1")
        enum=method(factory,12,I32,U32,PP)
        for i in range(32):
            adapter=P()
            hr=enum(factory,i,C.byref(adapter))
            if hr&0xffffffff==DXGI_ERROR_NOT_FOUND:
                break
            check(hr,"EnumAdapters1")
            keep=False
            try:
                d=AdapterDesc1()
                check(method(adapter,10,I32,C.POINTER(AdapterDesc1))(adapter,C.byref(d)),"GetDesc1")
                print(f"Adapter {i}: {description(d)} | VEN={d.VendorId:04X} DEV={d.DeviceId:04X} SUBSYS={d.SubSysId:08X} VRAM={d.DedicatedVideoMemory/1024**3:.2f} GiB flags={d.Flags:X}")
                if match(d):
                    matched.append(adapter)
                    keep=True
            finally:
                if not keep:release(adapter)
        else:
            raise RuntimeError("Unexpected number of DXGI adapters")
        if len(matched)!=1:
            raise RuntimeError("Exact NVIDIA 10DE:1F07 ASUS 88041043 adapter not uniquely found. No generic/WARP fallback.")
        # Require an actual hardware adapter, D3D12 feature level 12.0 or higher.
        check(create_device(matched[0],0xC000,C.byref(guid(IID_ID3D12Device)),C.byref(device)),"D3D12CreateDevice FL12_0")
        print("D3D12 hardware device: PASS")
        feature=method(device,13,I32,I32,P,U32)
        options=Options5()
        check(feature(device,27,C.byref(options),C.sizeof(options)),"D3D12_FEATURE_D3D12_OPTIONS5")
        print(f"DXR RaytracingTier: {options.RaytracingTier} ({tier_name(options.RaytracingTier)})")
        print(f"Render passes tier: {options.RenderPassesTier}")
        for requested in range(0x67,0x5f,-1):
            sm=ShaderModel(requested)
            if feature(device,7,C.byref(sm),C.sizeof(sm))>=0:
                print(f"Shader model: {sm.HighestShaderModel>>4}.{sm.HighestShaderModel&15}")
                break
        qi=method(device,0,I32,C.POINTER(GUID),PP)
        hr=qi(device,C.byref(guid(IID_ID3D12Device5)),C.byref(device5))
        print(f"ID3D12Device5 (DXR device interface): {'PASS' if hr>=0 and device5.value else 'UNAVAILABLE'} (0x{hr&0xffffffff:08X})")
        if options.RaytracingTier>=10 and hr>=0 and device5.value:
            print("DXR API EXPOSURE: PASS. Driver exposes DirectX raytracing on the exact hardware adapter.")
            print("Note: this is a feature/interface query, not a ray tracing rendering or performance benchmark.")
        else:
            print("DXR API EXPOSURE: NOT CONFIRMED. Do not modify working settings based on this result alone.")
        print("COMPLETE. No restart needed.")
    finally:
        release(device5);release(device)
        for a in matched:release(a)
        release(factory)

if __name__=="__main__":
    print("CMP40HX DirectX Raytracing check",datetime.datetime.now().isoformat(timespec="seconds"))
    print("Read-only capability query. No BIOS/EFI/driver/registry/task changes.")
    try:probe()
    except Exception as e:
        print("STOP:",e)
        sys.exit(1)
