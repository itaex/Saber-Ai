"""Run with pythonw saber.py, or double-click Start Saber.cmd."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'python_vendor'))
# The Tools app ships comtypes / numpy / av built for this PC's Python; use them when Saber's own copy is missing.
if (ROOT / 'Tools' / 'python_vendor').is_dir():
    sys.path.insert(1, str(ROOT / 'Tools' / 'python_vendor'))
# Trust the Windows certificate store, so antivirus/network HTTPS scanning doesn't break cloud models
# ("CERTIFICATE_VERIFY_FAILED: self-signed certificate in certificate chain").
try:
    import truststore
    truststore.inject_into_ssl()
except Exception:
    pass


def install_crash_recorder():
    """Record every failure: native crashes, Tk callback errors and background-thread errors."""
    import faulthandler, threading, traceback, time
    data = ROOT / 'data'
    data.mkdir(exist_ok=True)
    fault = open(data / 'python-fault.log', 'a', encoding='utf-8')
    fault.write(f'\n=== start {time.strftime("%Y-%m-%d %H:%M:%S")} ===\n'); fault.flush()
    faulthandler.enable(fault, all_threads=True)
    def record(kind, text):
        with open(data / 'python-errors.log', 'a', encoding='utf-8') as log:
            log.write(f'\n=== {kind} {time.strftime("%Y-%m-%d %H:%M:%S")} ===\n{text}')
    def thread_error(args):
        record('thread ' + getattr(args.thread, 'name', '?'),
               ''.join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
    threading.excepthook = thread_error
    import tkinter
    def tk_error(self, exc, value, tb):
        record('tk callback', ''.join(traceback.format_exception(exc, value, tb)))
    tkinter.Tk.report_callback_exception = tk_error
    return fault


_PANIC = []      # keeps the C callback alive


def install_panic_recorder(fault):
    """The hard crashes ("Windows fatal exception: code 0x80000003") are Tcl aborting itself. Windowless, its
    reason is lost; this writes the reason to data/python-fault.log, then starts Saber again."""
    import ctypes, os, re, subprocess, time
    try:
        import _tkinter   # noqa: F401  (loads the Tcl DLL)
        try:
            tcl = ctypes.CDLL('tcl86t.dll')
        except OSError:
            tcl = ctypes.CDLL(str(Path(sys.base_prefix) / 'DLLs' / 'tcl86t.dll'))
        proto = ctypes.CFUNCTYPE(None, ctypes.c_char_p, *([ctypes.c_void_p] * 8))
    except Exception:
        return

    def on_panic(fmt, *args):
        try:
            text = (fmt or b'').decode('utf-8', 'replace')
            fault.write(f'\n=== TCL PANIC {time.strftime("%Y-%m-%d %H:%M:%S")} ===\n{text}\n'); fault.flush()
            try:
                stamp = ROOT / 'data' / 'crash-restart.txt'
                recent = stamp.is_file() and time.time() - stamp.stat().st_mtime < 180
                if not recent and '--preview' not in sys.argv:        # never loop: one comeback per 3 minutes
                    stamp.write_text(time.strftime('%Y-%m-%d %H:%M:%S') + '\n' + text, encoding='utf-8')
                    subprocess.Popen([sys.executable, str(ROOT / 'saber.py'), '--skip-startup', '--after-crash'],
                                     cwd=str(ROOT), creationflags=0x00000008 | 0x00000200, close_fds=True)
            except Exception:
                pass
            shown = []
            for spec, value in zip(re.findall(r'%[-0-9.l]*([a-zA-Z])', text), args):
                if spec == 's' and value:
                    shown.append(ctypes.string_at(value)[:300].decode('utf-8', 'replace'))
                else:
                    shown.append(str(value or 0))
            fault.write('args: ' + ' | '.join(shown) + '\n'); fault.flush()
        except Exception:
            pass
        finally:
            os._exit(3)          # leave at once so the new copy can take over

    callback = proto(on_panic)
    _PANIC.append(callback)
    try:
        tcl.Tcl_SetPanicProc.argtypes, tcl.Tcl_SetPanicProc.restype = [proto], None
        tcl.Tcl_SetPanicProc(callback)
        fault.write('tcl panic recorder on\n'); fault.flush()
    except Exception:
        pass


def main():
    fault = install_crash_recorder()
    install_panic_recorder(fault)
    import ctypes
    from ctypes import wintypes
    import hashlib
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateMutexW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR]
    kernel.CreateMutexW.restype=wintypes.HANDLE
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    name='Local\\SaberPython-'+hashlib.sha256(str(ROOT).lower().encode()).hexdigest()[:16]
    mutex=kernel.CreateMutexW(None,False,name)
    if not mutex:
        raise OSError('Could not create the companion instance lock.')
    if '--after-crash' in sys.argv:           # the crashed copy needs a moment to let go of the lock
        import time
        for _ in range(30):
            if ctypes.get_last_error()!=183:
                break
            kernel.CloseHandle(mutex)
            time.sleep(0.5)
            mutex=kernel.CreateMutexW(None,False,name)
    if ctypes.get_last_error()==183:
        user=ctypes.windll.user32
        user.FindWindowW.argtypes=[wintypes.LPCWSTR,wintypes.LPCWSTR]
        user.FindWindowW.restype=wintypes.HWND
        user.ShowWindow.argtypes=[wintypes.HWND,ctypes.c_int]
        user.SetForegroundWindow.argtypes=[wintypes.HWND]
        hwnd=user.FindWindowW(None,'Saber Companion')
        if hwnd:
            user.ShowWindow(hwnd,9)
            user.SetForegroundWindow(hwnd)
        kernel.CloseHandle(mutex)
        return
    try:   # no "Bad Image" boxes when Windows refuses to load a helper program's DLL; the app reports it itself
        kernel.SetErrorMode(0x0001)
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Saber.Companion.Desktop')
    from companion import first_run      # first launch on this PC: ask the user's name before anything uses it
    if first_run.needed() and '--preview' not in sys.argv:
        if not first_run.ask():
            kernel.CloseHandle(mutex)
            return
    if '--preview' not in sys.argv and '--skip-startup' not in sys.argv:
        from companion.startup import welcome
        if not welcome():
            kernel.CloseHandle(mutex)
            return
    # Apply a staged model change only after the previous instance has exited,
    # so its periodic settings saves cannot overwrite the new selection.
    from companion.backend import DATA, load_json, save_json, settings_load
    pending=DATA/'model-next-start.json'
    if pending.is_file() and '--preview' not in sys.argv:
        choice=load_json(pending,{})
        from companion.models import model_choices
        if choice.get('ollama_model') in model_choices():
            settings=settings_load()
            settings['ollama_model']=choice['ollama_model']
            save_json(DATA/'python-settings.json',settings)
            pending.unlink()
    # Tk objects must only be freed on the UI thread. Automatic garbage collection
    # can fire on any background thread and crash Tcl, so collect on the UI thread only.
    import gc
    gc.collect()
    gc.disable()
    try:   # Arabic interface: translate fixed UI text before any window is built
        if settings_load().get('app_language')=='ar':
            from companion.lang import install
            install()
    except Exception:
        pass
    from companion.ui import Companion
    app = Companion(preview='--preview' in sys.argv)
    def collect():
        try:
            gc.collect()
        finally:
            app.root.after(3000, collect)
    app.root.after(3000, collect)
    try:
        app.run()
    finally:
        try:
            import time
            with open(ROOT/'data'/'python-errors.log','a',encoding='utf-8') as log:
                log.write(f'\n=== window closed normally {time.strftime("%Y-%m-%d %H:%M:%S")} ===\n')
        except OSError:
            pass
        app.close()
        kernel.CloseHandle(mutex)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        import traceback
        (ROOT/'data').mkdir(exist_ok=True)
        (ROOT/'data/python-crash.log').write_text(traceback.format_exc(),encoding='utf-8')
        try:
            from tkinter import messagebox
            messagebox.showerror('Saber could not start','See data/python-crash.log.\n\n'+traceback.format_exc()[-1200:])
        except Exception:
            pass
        raise
