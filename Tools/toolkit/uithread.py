"""Run a function on the UI thread from any thread.

Tkinter is not thread-safe: calling ANY widget or window method (even `.after`) from a background thread can
kill the whole app with no Python error (Windows fatal exception 0x80000003 in mainloop). Background threads
must call `post(function)` instead; the UI thread runs it a few milliseconds later.
"""
import queue
import sys

_calls = queue.SimpleQueue()


def post(call):
    """Safe from any thread: run `call()` on the UI thread soon."""
    _calls.put(call)


def install(root, every=25):
    """Called once by the main window: start draining posted calls on the UI thread."""
    def drain():
        try:
            root.after(every, drain)          # re-arm first, so a dialog opened by a call cannot stall the queue
        except Exception:
            return                            # window destroyed
        for _ in range(200):
            try:
                call = _calls.get_nowait()
            except queue.Empty:
                break
            try:
                call()
            except Exception:
                try:
                    root.report_callback_exception(*sys.exc_info())
                except Exception:
                    pass
    root.after(every, drain)
