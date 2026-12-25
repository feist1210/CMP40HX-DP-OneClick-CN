// Local Windows helper: only writes the existing tested Trace BootNext.
// Compiled on the target using the installed .NET Framework C# compiler.
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using Microsoft.Win32;

static class Runner {
    const string GlobalEfi = "{8BE4DF61-93CA-11D2-AA0D-00E098032B8C}";
    const string CandidateHash = "__EFI_SHA256__";
    const string RomHash = "__V19_SHA256__";
    static readonly Guid EspType = new Guid("c12a7328-f81f-11d2-ba4b-00a0c93ec93b");
    static readonly Guid EspGuid = new Guid("__ESP_GUID__");
    static readonly string Root = AppDomain.CurrentDomain.BaseDirectory;
    static readonly string Instance = @"__GPU_INSTANCE__";
    static readonly string ClassGuid = "{4d36e968-e325-11ce-bfc1-08002be10318}";
    static byte[] target, expected;
    static string slotName;
    [StructLayout(LayoutKind.Sequential)] struct Luid { public uint Low; public int High; }
    [StructLayout(LayoutKind.Sequential)] struct Privilege { public uint Count; public Luid Luid; public uint Attr; }
    [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool CloseHandle(IntPtr h);
    [DllImport("advapi32.dll", SetLastError=true)] static extern bool OpenProcessToken(IntPtr process, uint access, out IntPtr token);
    [DllImport("advapi32.dll", CharSet=CharSet.Unicode, ExactSpelling=true, SetLastError=true)] static extern bool LookupPrivilegeValueW(string system, string name, out Luid luid);
    [DllImport("advapi32.dll", SetLastError=true)] static extern bool AdjustTokenPrivileges(IntPtr token, bool disable, ref Privilege state, uint length, IntPtr previous, IntPtr returned);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, ExactSpelling=true, SetLastError=true)] static extern uint GetFirmwareEnvironmentVariableW(string name, string guid, [Out] byte[] data, uint size);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, ExactSpelling=true, SetLastError=true)] static extern bool SetFirmwareEnvironmentVariableExW(string name, string guid, byte[] data, uint size, uint attrs);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, ExactSpelling=true, SetLastError=true)] static extern IntPtr CreateFileW(string path, uint access, uint share, IntPtr sa, uint create, uint flags, IntPtr template);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool DeviceIoControl(IntPtr h, uint code, IntPtr input, uint inSize, [Out] byte[] output, uint outSize, out uint returned, IntPtr overlapped);
    [DllImport("kernel32.dll", SetLastError=true)] static extern uint GetLogicalDrives();
    static void Need(bool ok, string msg) { if (!ok) throw new InvalidOperationException(msg); }
    static Exception WinError(string context) { return new Win32Exception(Marshal.GetLastWin32Error(), context); }
    static bool Eq(byte[] a, byte[] b) { return a == null || b == null ? a == b : a.SequenceEqual(b); }
    static string Hex(byte[] b) { return b == null ? "none" : BitConverter.ToString(b).Replace("-",""); }
    static string Hash(byte[] b) { using (var h=SHA256.Create()) return Hex(h.ComputeHash(b)).ToLowerInvariant(); }
    static void Log(string msg) {
        string line=DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss")+" "+msg;
        Console.WriteLine(line);
        string path=Path.Combine(Root,"activity.log");
        if (File.Exists(path) && new FileInfo(path).Length>1024*1024) {
            string old=Path.Combine(Root,"activity.previous.log");
            if (File.Exists(old)) File.Delete(old);
            File.Move(path,old);
        }
        File.AppendAllText(path,line+Environment.NewLine,Encoding.UTF8);
    }
    static void Enable() {
        IntPtr h;
        if(!OpenProcessToken(GetCurrentProcess(),0x28,out h)) throw WinError("OpenProcessToken");
        try {
            Luid l;
            if(!LookupPrivilegeValueW(null,"SeSystemEnvironmentPrivilege",out l)) throw WinError("LookupPrivilegeValueW");
            Privilege p=new Privilege { Count=1, Luid=l, Attr=2 };
            bool ok=AdjustTokenPrivileges(h,false,ref p,0,IntPtr.Zero,IntPtr.Zero);
            int err=Marshal.GetLastWin32Error();
            if(!ok || err!=0) throw new Win32Exception(err,"AdjustTokenPrivileges");
        } finally { CloseHandle(h); }
    }
    static byte[] ReadVar(string name) {
        byte[] buf=new byte[4096];
        uint n=GetFirmwareEnvironmentVariableW(name,GlobalEfi,buf,(uint)buf.Length);
        if(n==0) {
            int err=Marshal.GetLastWin32Error();
            if(err==203) return null;
            throw new Win32Exception(err,"Get "+name);
        }
        Need(n<=(uint)buf.Length,"Firmware variable length invalid");
        return buf.Take((int)n).ToArray();
    }
    // There is deliberately no API for writing BootOrder, BootXXXX or SecureBoot.
    static void WriteNext(byte[] data) {
        uint length=data==null ? 0 : (uint)data.Length;
        Need(length==0 || length==2,"Invalid BootNext data");
        if(!SetFirmwareEnvironmentVariableExW("BootNext",GlobalEfi,data,length,7)) throw WinError("Set BootNext");
    }
    static byte[] ReadOrder() {
        byte[] b=ReadVar("BootOrder");
        Need(b!=null && b.Length>0 && b.Length%2==0,"Invalid BootOrder");
        var ids=Enumerable.Range(0,b.Length/2).Select(i=>BitConverter.ToUInt16(b,i*2)).ToArray();
        Need(ids.Distinct().Count()==ids.Length,"Duplicate BootOrder entries");
        return b;
    }
    static void ExactSlot() { Need(Eq(ReadVar(slotName),expected),"Existing Trace entry differs or was deleted"); }
    static void ReadConfig() {
        target=File.ReadAllBytes(Path.Combine(Root,"target.bin"));
        expected=File.ReadAllBytes(Path.Combine(Root,"expected.bin"));
        Need(target.Length==2 && expected.Length>100 && expected.Length<4096,"Invalid verified target data");
        slotName="Boot"+BitConverter.ToUInt16(target,0).ToString("X4");
    }
    static byte[] PartitionInfo(string letter) {
        IntPtr h=CreateFileW(@"\\.\"+letter,0,3,IntPtr.Zero,3,0,IntPtr.Zero);
        if(h==new IntPtr(-1) || h==IntPtr.Zero) throw WinError("Open ESP metadata");
        try {
            byte[] data=new byte[4096]; uint n;
            if(!DeviceIoControl(h,0x00070048,IntPtr.Zero,0,data,(uint)data.Length,out n,IntPtr.Zero)) throw WinError("Read ESP metadata");
            Need(n>=144 && n<=data.Length,"Partition metadata truncated");
            return data;
        } finally { CloseHandle(h); }
    }
    static bool IsEsp(string letter) {
        byte[] p=PartitionInfo(letter);
        return BitConverter.ToInt32(p,0)==1 && BitConverter.ToInt64(p,8)>=0 && BitConverter.ToInt64(p,16)>0 &&
          BitConverter.ToUInt32(p,24)>0 && new Guid(p.Skip(32).Take(16).ToArray())==EspType &&
          new Guid(p.Skip(48).Take(16).ToArray())==EspGuid;
    }
    static string SysExe(string file) { return Path.Combine(Environment.SystemDirectory,file); }
    static int Run(string exe,string args,out string output) {
        using(var p=new Process()) {
            p.StartInfo=new ProcessStartInfo(exe,args) { UseShellExecute=false, CreateNoWindow=true, RedirectStandardOutput=true, RedirectStandardError=true, WorkingDirectory=Environment.SystemDirectory };
            var sb=new StringBuilder();
            p.OutputDataReceived+=(s,e)=>{ if(e.Data!=null) lock(sb) sb.AppendLine(e.Data); };
            p.ErrorDataReceived+=(s,e)=>{ if(e.Data!=null) lock(sb) sb.AppendLine(e.Data); };
            Need(p.Start(),"Process start failed");
            p.BeginOutputReadLine(); p.BeginErrorReadLine();
            if(!p.WaitForExit(30000)) { try { p.Kill(); } catch {} throw new TimeoutException("Process timed out: "+exe); }
            p.WaitForExit();
            lock(sb) output=sb.ToString();
            return p.ExitCode;
        }
    }
    static void CheckEsp() {
        string letter=null; bool mounted=false;
        try {
            uint used=GetLogicalDrives();
            Need(used!=0,"Cannot enumerate drive letters");
            if((used&(1u<<('S'-'A')))!=0) {
                try { if(IsEsp("S:")) letter="S:"; } catch {}
            }
            if(letter==null) {
                for(char c='T';c<='Z';c++) if((used&(1u<<(c-'A')))==0) { letter=c+":"; break; }
                Need(letter!=null,"No temporary drive letter");
                string unused;
                Need(Run(SysExe("mountvol.exe"),letter+" /S",out unused)==0,"Cannot mount ESP: "+unused.Trim());
                mounted=true;
            }
            Need(IsEsp(letter),"ESP GPT identity mismatch");
            string basePath=letter+@"\EFI\";
            Need(Hash(File.ReadAllBytes(basePath+@"40HX-DIAG\40HX-DP-__EFI_TAG__.EFI"))==CandidateHash,"Tested EFI SHA256 mismatch");
            Need(File.Exists(basePath+@"Microsoft\Boot\bootmgfw.efi"),"Windows Boot Manager file missing");
            string[] names={"GEN3.CFG","DEVID.CFG","REBAR.CFG"};
            string[] vals={"CMP40HX_GEN3_V1=1\n","CMP40HX_DEVID_SWAP_V1=1\n","CMP40HX_REBAR_V1=0\n"};
            for(int i=0;i<names.Length;i++)
                Need(Eq(File.ReadAllBytes(basePath+@"40HX\"+names[i]),Encoding.ASCII.GetBytes(vals[i])),names[i]+" differs from tested config");
        } finally {
            if(mounted) {
                // Remove only our own mountpoint, and only if its identity is still verified.
                if(IsEsp(letter)) {
                    string msg;
                    Need(Run(SysExe("mountvol.exe"),letter+@"\ /D",out msg)==0,"Cannot remove temporary ESP mount: "+msg.Trim());
                } else throw new InvalidOperationException("Unexpected ESP mount identity; no BootNext write. Inspect temporary drive "+letter);
            }
        }
    }
    static bool ActiveDisplay() {
        // Only re-arm automatically after the exact driver and an active DP display are confirmed.
        string link;
        using(var k=Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Enum\"+Instance)) {
            if(k==null) return false;
            link=k.GetValue("Driver") as string;
        }
        if(link==null || !Regex.IsMatch(link,"^"+Regex.Escape(ClassGuid)+@"\\[0-9]{4}$",RegexOptions.IgnoreCase)) return false;
        using(var k=Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Control\Class\"+link)) {
            if(k==null || !String.Equals(k.GetValue("MatchingDeviceId") as string,@"pci\ven_10de&dev_1f07",StringComparison.OrdinalIgnoreCase)) return false;
            byte[] rom=k.GetValue("vbios") as byte[];
            if(rom==null || rom.Length!=327168 || Hash(rom)!=RomHash) return false;
        }
        string[] paths={SysExe("nvidia-smi.exe"),Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),@"NVIDIA Corporation\NVSMI\nvidia-smi.exe")};
        string exe=paths.FirstOrDefault(File.Exists);
        if(exe==null) { Log("SKIP: nvidia-smi.exe not found in expected system paths"); return false; }
        string output;
        if(Run(exe,"--query-gpu=pci.device_id,display_active --format=csv,noheader",out output)!=0) return false;
        return output.Split(new[]{'\r','\n'},StringSplitOptions.RemoveEmptyEntries).Any(x=>x.Replace(" ","").Trim().Equals("0x1f0710de,enabled",StringComparison.OrdinalIgnoreCase));
    }
    static void Arm(bool auto) {
        Need(Eq(ReadVar("SecureBoot"),new byte[]{0}),"Secure Boot not confirmed off");
        byte[] order=ReadOrder();
        ExactSlot();
        byte[] next=ReadVar("BootNext");
        if(next!=null && !Eq(next,target)) {
            Log("SKIP: another BootNext is pending: "+Hex(next));
            if(!auto) throw new InvalidOperationException("Another BootNext is pending");
            return;
        }
        if(auto && !ActiveDisplay()) { Log("SKIP: verified RTX 2070 V19 and active DP not confirmed; no automatic re-arm"); return; }
        CheckEsp();
        Need(Eq(ReadOrder(),order),"BootOrder changed during checks");
        ExactSlot();
        Need(Eq(ReadVar("BootNext"),next),"BootNext changed during checks");
        if(next==null) WriteNext(target);
        Need(Eq(ReadVar("BootNext"),target) && Eq(ReadOrder(),order),"BootNext readback or BootOrder verification failed");
        ExactSlot();
        Log("VERIFIED: BootNext="+slotName+"; BootOrder unchanged ("+Hex(order)+")"+(next!=null?" (already armed)":""));
    }
    static void Cancel() {
        byte[] order=ReadOrder();
        byte[] next=ReadVar("BootNext");
        if(next==null) { Log("No BootNext pending"); return; }
        if(!Eq(next,target)) { Log("Preserved unrelated BootNext "+Hex(next)); return; }
        ExactSlot();
        Need(Eq(ReadVar("BootNext"),target) && Eq(ReadOrder(),order),"Firmware changed during cancellation");
        WriteNext(null);
        Need(ReadVar("BootNext")==null && Eq(ReadOrder(),order),"Cancellation readback failed");
        Log("VERIFIED: cleared own BootNext only; BootOrder unchanged");
    }
    static int Main(string[] args) {
        try {
            Need(args.Length==1 && new[]{"check","initial","auto","cancel"}.Contains(args[0]),"Invalid mode");
            using(var mutex=new Mutex(false,@"Global\CMP40HX_BootNext___EFI_TAG__")) {
                bool owned=false;
                try {
                    try { owned=mutex.WaitOne(0); } catch(AbandonedMutexException) { owned=true; }
                    Need(owned,"Another helper is running");
                    Enable(); ReadConfig();
                    if(args[0]=="cancel") Cancel();
                    else if(args[0]=="check") {
                        Need(Eq(ReadVar("SecureBoot"),new byte[]{0}),"Secure Boot not confirmed off");
                        ExactSlot(); CheckEsp();
                        Log("CHECK PASS: "+slotName+" BootOrder="+Hex(ReadOrder())+" BootNext="+Hex(ReadVar("BootNext"))+" Current="+Hex(ReadVar("BootCurrent")));
                    } else Arm(args[0]=="auto");
                } finally { if(owned) mutex.ReleaseMutex(); }
            }
            return 0;
        } catch(Exception e) {
            try { Log("STOP: "+e.Message); } catch { Console.WriteLine("STOP: "+e.Message); }
            return 1;
        }
    }
}
