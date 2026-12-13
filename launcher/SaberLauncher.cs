using System;
using System.IO;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Windows.Forms;

class SaberLauncher {
  [StructLayout(LayoutKind.Sequential)] struct PropertyKey { public Guid fmtid; public uint pid; public PropertyKey(uint id) {fmtid=new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3");pid=id;} }
  [StructLayout(LayoutKind.Explicit)] struct PropVariant { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr value; }
  [ComImport,Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IPropertyStore {
    uint GetCount(); void GetAt(uint i,out PropertyKey key); void GetValue(ref PropertyKey key,out PropVariant value);
    void SetValue(ref PropertyKey key,ref PropVariant value); void Commit();
  }
  [DllImport("shell32.dll")] static extern int SHGetPropertyStoreForWindow(IntPtr hwnd,ref Guid iid,[MarshalAs(UnmanagedType.Interface)]out IPropertyStore store);
  static void Set(IPropertyStore store,uint id,string text) {
    PropertyKey key=new PropertyKey(id);PropVariant value=new PropVariant();value.vt=31;value.value=Marshal.StringToCoTaskMemUni(text);
    try {store.SetValue(ref key,ref value);} finally {Marshal.FreeCoTaskMem(value.value);}
  }
  [STAThread] static void Main(string[] args) {
    string root=AppDomain.CurrentDomain.BaseDirectory;
    try {
      if(args.Length==2 && args[0]=="--register-window") {
        Guid iid=new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99");IPropertyStore store;
        Marshal.ThrowExceptionForHR(SHGetPropertyStoreForWindow(new IntPtr(long.Parse(args[1])),ref iid,out store));
        try {Set(store,5,"Saber.Companion.Desktop");Set(store,2,"\""+Path.Combine(root,"Saber.exe")+"\"");Set(store,3,Path.Combine(root,@"animations\saber-portrait.ico"));Set(store,4,"Saber Companion");store.Commit();}finally{Marshal.ReleaseComObject(store);}return;
      }
      string python=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),@"Programs\Python\Python311\pythonw.exe");
      if(!File.Exists(python))throw new Exception("Python 3.11 is missing. Run setup-python.cmd first.");
      string extra="";foreach(string arg in args)if(arg=="--preview" || arg=="--skip-startup")extra+=" "+arg;
      ProcessStartInfo info=new ProcessStartInfo(python,"\""+Path.Combine(root,"saber.py")+"\""+extra);
      info.WorkingDirectory=root;info.UseShellExecute=false;info.CreateNoWindow=true;
      Process.Start(info);
    } catch(Exception ex) {MessageBox.Show(ex.Message,"Saber Companion",MessageBoxButtons.OK,MessageBoxIcon.Error);}
  }
}
