using System;
using System.IO;
using System.Diagnostics;
using System.Threading;
using System.Windows.Forms;
using System.Runtime.InteropServices;
using Microsoft.Win32;

static class Launcher {
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    static extern IntPtr FindWindow(string name, string title);
    [DllImport("user32.dll")]
    static extern bool PostMessage(IntPtr window, uint message, IntPtr w, IntPtr l);
    [DllImport("user32.dll")]
    static extern uint GetWindowThreadProcessId(IntPtr window, out uint pid);
    [DllImport("user32.dll")]
    static extern bool AllowSetForegroundWindow(uint pid);
    static string Python(){
        foreach(var root in new[]{Registry.CurrentUser, Registry.LocalMachine}){
            using(var key=root.OpenSubKey(@"Software\Python\PythonCore")){
                if(key==null)continue;
                foreach(string v in key.GetSubKeyNames()){
                    Version version;
                    if(!Version.TryParse(v,out version) || version.Major!=3 || version.Minor<10) continue;
                    using(var sub=key.OpenSubKey(v+@"\InstallPath")){
                        if(sub==null)continue;
                        string exe=Path.Combine((string)sub.GetValue("", ""), "pythonw.exe");
                        if(Path.IsPathRooted(exe) && File.Exists(exe))return exe;
                    }
                }
            }
        }
        throw new FileNotFoundException("Python 3.10 or newer with Tk was not found.");
    }
    static bool VendorRunning(){
        return Process.GetProcessesByName("SmartNAV").Length>0;
    }
    [STAThread]
    static int Main(string[] args){
        bool first;
        using(var single=new Mutex(true,@"Local\HugaMus.Control",out first)){
            if(!first){
                if(args.Length>0 && args[0]=="--login")return 0;
                for(int i=0;i<30;i++){
                    var window=FindWindow("HugaMus.Notification.1",null);
                    if(window!=IntPtr.Zero){
                        uint pid;
                        GetWindowThreadProcessId(window,out pid);
                        AllowSetForegroundWindow(pid);
                        if(PostMessage(window,0x8002,IntPtr.Zero,IntPtr.Zero))return 0;
                    }
                    Thread.Sleep(100);
                }
                MessageBox.Show("Huga Mouse is running. Check the taskbar or system tray.","Huga Mouse");
                return 0;
            }
            bool restore=VendorRunning();
            string dir=AppDomain.CurrentDomain.BaseDirectory;
            try{
                string mode=args.Length>0 && args[0]=="--preview" ? " --preview" :
                            args.Length>0 && args[0]=="--login" ? " --login" :
                            args.Length>0 && args[0]=="--click-test" ? " --click-test" :
                            args.Length>0 && args[0]=="--trial" ? " --trial" :
                            args.Length>0 && args[0]=="--start" ? " --start" : "";
                string localPython=Path.Combine(dir,@".venv\Scripts\pythonw.exe");
                var start=new ProcessStartInfo(File.Exists(localPython) ? localPython : Python(),
                    "-B -E \""+Path.Combine(dir,"hugamus.py")+"\""+mode);
                start.WorkingDirectory=dir;
                start.UseShellExecute=false;
                using(var app=Process.Start(start)){
                    app.WaitForExit();
                    return app.ExitCode;
                }
            }catch(Exception e){
                MessageBox.Show(e.Message,"Huga Mouse");
                return 1;
            }finally{
                // The worker's stdin closes on UI process death. Give the device time to close.
                if(restore && !VendorRunning()){
                    Thread.Sleep(1600);
                    string sn=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),
                                           @"NaturalPoint\SmartNav\SmartNAV.exe");
                    if(!VendorRunning() && File.Exists(sn))
                        Process.Start(new ProcessStartInfo(sn){WorkingDirectory=Path.GetDirectoryName(sn),UseShellExecute=true});
                }
            }
        }
    }
}
