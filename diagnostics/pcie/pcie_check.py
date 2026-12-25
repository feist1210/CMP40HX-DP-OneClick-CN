"""Read-only CUDA PCIe transfer test, using the installed NVIDIA driver.
No changes to EFI, registry, tasks, driver, PCI configuration or GPU firmware.
"""
import ctypes as C
import datetime
import hashlib
import os
from pathlib import Path
import re
import statistics
import struct
import subprocess
import sys
import time

EXPECTED_BDF = None  # optional --bdf, otherwise require unique RTX 2070
MIB = 1024 * 1024
SIZE = 128 * MIB
COPIES = 16
ROUNDS = 3

def require(ok, why):
    if not ok:
        raise RuntimeError(why)

def parse_bdf(text):
    m = re.fullmatch(r"([0-9a-fA-F]{1,8}):([0-9a-fA-F]{2}):([0-9a-fA-F]{2})\.([0-7])", text.strip())
    require(m is not None, "Unexpected PCI bus ID: "+text)
    return tuple(int(x,16) for x in m.groups())

def result_label(h2d,d2h):
    best=max(h2d,d2h)
    if best>8.5:
        return "Strong evidence of actual Gen3 x16-class throughput: above the Gen2 x16 theoretical ceiling."
    if best>4.5:
        return "Gen1 x16 is ruled out by transfer speed; Gen3 not conclusively established by this test alone."
    return "Low throughput: no independent confirmation of Gen3. Investigate actual link and transfer limitations."

def measure(call,sync,bytes_per_copy=SIZE,n=COPIES,rounds=ROUNDS,clock=time.perf_counter):
    require(bytes_per_copy>0 and n>0 and rounds>0,"Invalid test size")
    results=[]
    for index in range(rounds):
        sync()
        start=clock()
        for _ in range(n):
            call()
        sync()
        elapsed=clock()-start
        require(elapsed>0,"Non-positive timing")
        results.append(bytes_per_copy*n/elapsed/1e9)
    return results

class Driver:
    def __init__(self):
        require(os.name=="nt" and struct.calcsize("P")==8,"Requires 64-bit Python on Windows.")
        buf=C.create_unicode_buffer(32768)
        k=C.WinDLL("kernel32",use_last_error=True)
        k.GetSystemDirectoryW.argtypes=[C.c_wchar_p,C.c_uint]
        k.GetSystemDirectoryW.restype=C.c_uint
        n=k.GetSystemDirectoryW(buf,len(buf))
        require(0<n<len(buf),"Windows system directory unavailable")
        self.system=Path(buf.value)
        dll=self.system/"nvcuda.dll"
        require(dll.is_file(),"NVIDIA CUDA driver DLL not found in System32.")
        self.lib=C.WinDLL(str(dll))
        I=C.c_int; U=C.c_uint; P=C.c_void_p; Z=C.c_size_t; D=C.c_uint64
        PP=C.POINTER(P)
        self.bind("cuInit",[U])
        self.bind("cuDriverGetVersion",[C.POINTER(I)])
        self.bind("cuDeviceGetCount",[C.POINTER(I)])
        self.bind("cuDeviceGet",[C.POINTER(I),I])
        self.bind("cuDeviceGetName",[P,I,I])
        self.bind("cuDeviceGetPCIBusId",[P,I,I])
        self.bind("cuDeviceGetAttribute",[C.POINTER(I),I,I])
        self.bind("cuCtxCreate_v2",[PP,U,I])
        self.bind("cuCtxDestroy_v2",[P])
        self.bind("cuCtxSynchronize",[])
        self.bind("cuMemAlloc_v2",[C.POINTER(D),Z])
        self.bind("cuMemFree_v2",[D])
        self.bind("cuMemAllocHost_v2",[PP,Z])
        self.bind("cuMemFreeHost",[P])
        self.bind("cuMemcpyHtoD_v2",[D,P,Z])
        self.bind("cuMemcpyDtoH_v2",[P,D,Z])
        self.bind("cuGetErrorName",[I,C.POINTER(C.c_char_p)])
    def bind(self,name,signature):
        try:
            fn=getattr(self.lib,name)
        except AttributeError:
            raise RuntimeError("Installed CUDA driver lacks "+name)
        fn.argtypes=signature
        fn.restype=C.c_int
    def call(self,name,*args):
        rc=getattr(self.lib,name)(*args)
        if rc!=0:
            error=C.c_char_p()
            getattr(self.lib,"cuGetErrorName")(rc,C.byref(error))
            label=error.value.decode("ascii","replace") if error.value else "unknown"
            raise RuntimeError(f"{name}: CUDA error {rc} ({label})")
    def integer(self,name,*args):
        val=C.c_int()
        self.call(name,C.byref(val),*args)
        return val.value
    def identify(self):
        self.call("cuInit",0)
        ver=self.integer("cuDriverGetVersion")
        print("CUDA driver version:",ver)
        count=self.integer("cuDeviceGetCount")
        require(0<count<=32,"No CUDA device or unexpected device count.")
        matches=[]
        for i in range(count):
            dev=self.integer("cuDeviceGet",i)
            name=C.create_string_buffer(256)
            bdf=C.create_string_buffer(32)
            self.call("cuDeviceGetName",name,len(name),dev)
            self.call("cuDeviceGetPCIBusId",bdf,len(bdf),dev)
            text=name.value.decode("utf-8","replace")
            addr=bdf.value.decode("ascii","replace")
            print(f"CUDA device {i}: {text} @ {addr}")
            if (EXPECTED_BDF is None or parse_bdf(addr)==EXPECTED_BDF) and "RTX 2070" in text.upper():
                matches.append(dev)
        require(len(matches)==1,"RTX 2070 not uniquely found; select exact BDF with --bdf. No test.")
        dev=matches[0]
        sm=self.integer("cuDeviceGetAttribute",16,dev)
        major=self.integer("cuDeviceGetAttribute",75,dev)
        minor=self.integer("cuDeviceGetAttribute",76,dev)
        print(f"CUDA SM count: {sm}; compute capability: {major}.{minor}")
        if (major,minor)==(7,5):
            print(f"Turing CUDA core count implied by reported SMs: {sm*64}")
        return dev

def query_nvml(d):
    candidates=[d.system/"nvidia-smi.exe",Path(os.environ.get("ProgramFiles",r"C:\Program Files"))/"NVIDIA Corporation"/"NVSMI"/"nvidia-smi.exe"]
    p=next((x for x in candidates if x.is_file()),None)
    if p is None:
        print("nvidia-smi not found in known paths; CUDA test can still run.")
        return
    try:
        args=["--query-gpu=name,pci.bus_id,pcie.link.gen.current,pcie.link.gen.max,pcie.link.width.current,pcie.link.width.max","--format=csv"]
        result=subprocess.run([str(p),*args],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=15)
        print("NVML snapshot (may reflect different Gen field):")
        print(result.stdout.decode("utf-8","replace").strip())
    except Exception as exc:
        print("NVML snapshot unavailable:",exc)

def test(d,dev):
    context=C.c_void_p()
    host=C.c_void_p()
    device=C.c_uint64()
    # Initial allocation is bounded; use a private CUDA context, released in finally.
    d.call("cuCtxCreate_v2",C.byref(context),0,dev)
    try:
        d.call("cuMemAllocHost_v2",C.byref(host),SIZE)
        d.call("cuMemAlloc_v2",C.byref(device),SIZE)
        require(host.value and device.value,"Allocation returned null")
        # Nonzero random bytes, initialized outside measurement.
        for offset in range(0,SIZE,MIB):
            data=os.urandom(MIB)
            C.memmove(host.value+offset,data,len(data))
        def digest():
            h=hashlib.sha256()
            for off in (0,SIZE//2,SIZE-4096):
                h.update(C.string_at(host.value+off,4096))
            return h.digest()
        initial=digest()
        h2d=lambda:d.call("cuMemcpyHtoD_v2",device,host,SIZE)
        d2h=lambda:d.call("cuMemcpyDtoH_v2",host,device,SIZE)
        sync=lambda:d.call("cuCtxSynchronize")
        for _ in range(3):
            h2d()
            d2h()
        sync()
        print(f"Transfer size: {SIZE//MIB} MiB; {COPIES} transfers per round; {ROUNDS} rounds")
        sent=measure(h2d,sync)
        C.memset(host,0,SIZE)
        received=measure(d2h,sync)
        require(digest()==initial,"Sampled copy-back data integrity mismatch")
        a,b=statistics.median(sent),statistics.median(received)
        print("H2D rounds (GB/s):",", ".join(f"{x:.2f}" for x in sent))
        print("D2H rounds (GB/s):",", ".join(f"{x:.2f}" for x in received))
        print(f"MEDIAN HOST -> GPU: {a:.2f} GB/s")
        print(f"MEDIAN GPU -> HOST: {b:.2f} GB/s")
        print("Sampled copy-back integrity: PASS")
        print("ASSESSMENT:",result_label(a,b))
    finally:
        for name,ptr in (("cuMemFree_v2",device),("cuMemFreeHost",host),("cuCtxDestroy_v2",context)):
            if ptr.value:
                try: d.call(name,ptr)
                except Exception as e: print("Cleanup:",e)

def main():
    import argparse
    global EXPECTED_BDF
    p=argparse.ArgumentParser(description="CUDA transfer benchmark")
    p.add_argument("--bdf", help="PCI bus address, e.g. 0000:01:00.0")
    a=p.parse_args()
    EXPECTED_BDF=parse_bdf(a.bdf) if a.bdf else None
    print("CMP40HX PCIe transfer check",datetime.datetime.now().isoformat(timespec="seconds"))
    print("Read-only performance check: no firmware, boot, driver, registry, or task changes.")
    d=Driver()
    dev=d.identify()
    query_nvml(d)
    test(d,dev)
    query_nvml(d)
    print("COMPLETE. Send the full output; no restart required.")

if __name__=="__main__":
    try: main()
    except Exception as e:
        print("STOP:",e)
        sys.exit(1)
