using System;
using System.IO;
using System.Diagnostics;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Threading;
using System.Text;

// A separate, disposable x86 process owns all camera handles. No mouse injection here.
static class Camera {
    const string Library = "cameradll.dll";
    const string Sha = "DEA6430364543B38383AD92D6F7E3C3A76AB84378F65C40BFAFD7F47EA803989";
    const CallingConvention Method = CallingConvention.ThisCall;
    [DllImport("kernel32", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern IntPtr LoadLibraryEx(string name, IntPtr file, uint flags);
    [DllImport("winmm.dll")] static extern uint timeBeginPeriod(uint ms);
    [DllImport("winmm.dll")] static extern uint timeEndPeriod(uint ms);
    [StructLayout(LayoutKind.Sequential)]
    struct PowerState { public uint Version, ControlMask, StateMask; }
    [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
    [DllImport("kernel32.dll")] static extern bool GetProcessInformation(IntPtr process, int kind, ref PowerState state, int size);
    [DllImport("kernel32.dll")] static extern bool SetProcessInformation(IntPtr process, int kind, ref PowerState state, int size);
    [DllImport(Library, EntryPoint="??0CameraSystem@NaturalPoint@@QAE@H@Z", CallingConvention=Method, ExactSpelling=true)]
    static extern IntPtr Create(IntPtr self, int id);
    [DllImport(Library, EntryPoint="??1CameraSystem@NaturalPoint@@QAE@XZ", CallingConvention=Method, ExactSpelling=true)]
    static extern void Destroy(IntPtr self);
    [DllImport(Library, EntryPoint="?ProbeForDevices@CameraSystem@NaturalPoint@@QAEXXZ", CallingConvention=Method, ExactSpelling=true)]
    static extern void Probe(IntPtr self);
    [DllImport(Library, EntryPoint="?Start@CameraSystem@NaturalPoint@@QAE_N_N0@Z", CallingConvention=Method, ExactSpelling=true)]
    static extern byte Start(IntPtr self, int frames, int tracking);
    [DllImport(Library, EntryPoint="?Stop@CameraSystem@NaturalPoint@@QAEXXZ", CallingConvention=Method, ExactSpelling=true)]
    static extern void Stop(IntPtr self);
    [DllImport(Library, EntryPoint="?SetWantEmptyFrames@CameraSystem@NaturalPoint@@QAEX_N@Z", CallingConvention=Method, ExactSpelling=true)]
    static extern void Empty(IntPtr self, int enabled);
    [DllImport(Library, EntryPoint="?IlluminationLedOn@CameraSystem@NaturalPoint@@QAEXXZ", CallingConvention=Method, ExactSpelling=true)]
    static extern void IrOn(IntPtr self);
    [DllImport(Library, EntryPoint="?IlluminationLedOff@CameraSystem@NaturalPoint@@QAEXXZ", CallingConvention=Method, ExactSpelling=true)]
    static extern void IrOff(IntPtr self);
    [DllImport(Library, EntryPoint="?StatusGreenOn@CameraSystem@NaturalPoint@@QAEXXZ", CallingConvention=Method, ExactSpelling=true)]
    static extern void Green(IntPtr self);
    [DllImport(Library, EntryPoint="?StatusGreenOff@CameraSystem@NaturalPoint@@QAEXXZ", CallingConvention=Method, ExactSpelling=true)]
    static extern void Dark(IntPtr self);
    [DllImport(Library, EntryPoint="?SetCameraOptions@CameraSystem@NaturalPoint@@QAEXH_N0@Z", CallingConvention=Method, ExactSpelling=true)]
    static extern void Options(IntPtr self,int threshold,int a,int b);
    [DllImport(Library, EntryPoint="?GetCamera@CameraSystem@NaturalPoint@@QAEAAVCamera@2@XZ", CallingConvention=Method, ExactSpelling=true)]
    static extern IntPtr GetCamera(IntPtr self);
    [DllImport(Library, EntryPoint="?GetSwitchState@Camera@NaturalPoint@@QBEHXZ", CallingConvention=Method, ExactSpelling=true)]
    static extern int Switches(IntPtr self);
    [DllImport(Library, EntryPoint="?GetFrameBuffer@CameraSystem@NaturalPoint@@QAEQAV?$DoubleBuffer@VFrame@CameraPacketProcessor@NaturalPoint@@@2@XZ", CallingConvention=Method, ExactSpelling=true)]
    static extern IntPtr Buffer(IntPtr self);
    [DllImport(Library, EntryPoint="?AcquireCameraBuffer@@YAPAXPAX@Z", CallingConvention=CallingConvention.Cdecl, ExactSpelling=true)]
    static extern IntPtr Acquire(IntPtr queue);
    [DllImport(Library, EntryPoint="?ReleaseCameraBuffer@@YAXPAX0@Z", CallingConvention=CallingConvention.Cdecl, ExactSpelling=true)]
    static extern void Release(IntPtr queue,IntPtr frame);
    [DllImport(Library, EntryPoint="?GetX@ObjectGeometry@NaturalPoint@@QBENXZ", CallingConvention=Method, ExactSpelling=true)]
    static extern double X(IntPtr obj);
    [DllImport(Library, EntryPoint="?GetY@ObjectGeometry@NaturalPoint@@QBENXZ", CallingConvention=Method, ExactSpelling=true)]
    static extern double Y(IntPtr obj);
    [DllImport(Library, EntryPoint="?GetArea@ObjectGeometry@NaturalPoint@@QBEMXZ", CallingConvention=Method, ExactSpelling=true)]
    static extern float Area(IntPtr obj);

    static volatile bool quit, ir=true;
    static volatile int threshold;
    static void Commands(){
        string line;
        while ((line=Console.ReadLine())!=null && line!="stop"){
            if(line=="off")ir=false;
            if(line=="on")ir=true;
            int value;
            if(int.TryParse(line,out value) && value>=30 && value<=253) threshold=value;
        }
        quit=true;
    }
    static void HonorCaptureTimer(){
        // Windows can ignore a background process's timer request. A 15.6 ms
        // polling interval batches frames from this 100 Hz camera in pairs.
        const int ProcessPowerThrottling=4;
        const uint IgnoreTimerResolution=0x4;
        var state=new PowerState{Version=1};
        int size=Marshal.SizeOf(typeof(PowerState));
        IntPtr process=GetCurrentProcess();
        try{
            if(!GetProcessInformation(process,ProcessPowerThrottling,ref state,size))return;
            state.ControlMask|=IgnoreTimerResolution;
            state.StateMask&=state.ControlMask & ~IgnoreTimerResolution;
            // Best effort, local to this bridge. Leave CPU policy alone.
            SetProcessInformation(process,ProcessPowerThrottling,ref state,size);
        }catch(EntryPointNotFoundException){} // Older Windows versions.
    }
    static void ReadFrames(IntPtr self){
        IntPtr queue=Buffer(self), camera=GetCamera(self);
        if(queue==IntPtr.Zero || camera==IntPtr.Zero)throw new IOException("Missing frame queue");
        bool lit=false,active=false;
        int level=0;
        var line=new StringBuilder(256);
        while(!quit){
            if(ir!=lit){lit=ir;if(lit)IrOn(self);else IrOff(self);}
            if(level!=threshold){level=threshold;Options(self,level,0,0);}
            IntPtr frame=Acquire(queue);
            if(frame==IntPtr.Zero){Thread.Sleep(1);continue;}
            bool found=false;
            try{
                // CameraPacketProcessor::Frame in 3.3.0039 x86: pointer, count, ...
                IntPtr array=Marshal.ReadIntPtr(frame);
                int count=Marshal.ReadInt32(frame,4);
                if(count<0 || count>4096 || (count!=0 && array==IntPtr.Zero))throw new InvalidDataException();
                line.Length=0;
                line.Append(Switches(camera));
                for(int i=0;i<Math.Min(64,count);i++){
                    IntPtr obj=IntPtr.Add(array,i*96);
                    line.AppendFormat(" {0:F4} {1:F4} {2:F2}",X(obj),Y(obj),Area(obj));
                }
                found=count>0;
            }finally{Release(queue,frame);}
            if(found!=active){active=found;if(active)Green(self);else Dark(self);}
            Console.WriteLine(line.ToString());
        }
    }
    static int Main(string[] args){
        Thread.CurrentThread.CurrentCulture=CultureInfo.InvariantCulture;
        try{
            string dll=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),
                                    @"NaturalPoint\SmartNav",Library);
            using(var file=File.OpenRead(dll))
            using(var hash=SHA256.Create()){
                if(BitConverter.ToString(hash.ComputeHash(file)).Replace("-","")!=Sha)throw new IOException("Unknown camera DLL version");
                if(LoadLibraryEx(dll,IntPtr.Zero,0x900)==IntPtr.Zero)throw new System.ComponentModel.Win32Exception();
            }
            if(args.Length>0 && args[0]=="--check"){Console.WriteLine("OK");return 0;}
            if(Process.GetProcessesByName("SmartNAV").Length>0)throw new IOException("SmartNAV is running");
            var input=new Thread(Commands){IsBackground=true};
            input.Start();
            // Opaque in-place CameraSystem (~998 kB). Only use with the exact binary above.
            IntPtr self=Marshal.AllocHGlobal(2*1024*1024);
            Marshal.Copy(new byte[2*1024*1024],0,self,2*1024*1024);
            Create(self,0x400);
            try{
                Probe(self);
                if(Start(self,1,1)==0)throw new IOException("SmartNav 4 startup failed");
                bool timer=timeBeginPeriod(1)==0;
                try{
                    if(timer)HonorCaptureTimer();
                    Empty(self,1);
                    ReadFrames(self);
                }
                finally{if(timer)timeEndPeriod(1);Dark(self);IrOff(self);Stop(self);}
            }finally{Destroy(self);Marshal.FreeHGlobal(self);}
            return 0;
        }catch(Exception e){Console.Error.WriteLine(e.Message);return 1;}
    }
}
