"""Isolated, targeted Windows actions. No generated shell commands or C# compilation."""
from .user import USER_NAME, USER_AR, DISCORD_NAME
import base64
import ctypes as C
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlsplit
from .input_support import key_codes

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python_vendor'))
user32 = C.WinDLL('user32', use_last_error=True)
user32.GetForegroundWindow.restype = W.HWND
user32.IsWindow.argtypes = [W.HWND]
user32.IsWindowVisible.argtypes = [W.HWND]
user32.SetForegroundWindow.argtypes = [W.HWND]
user32.ShowWindow.argtypes = [W.HWND, C.c_int]
user32.IsIconic.argtypes = [W.HWND]
user32.GetWindowRect.argtypes = [W.HWND, C.POINTER(W.RECT)]
user32.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, C.c_int]
user32.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]
user32.GetAncestor.argtypes = [W.HWND, W.UINT]
user32.GetAncestor.restype = W.HWND
user32.WindowFromPoint.argtypes = [W.POINT]
user32.WindowFromPoint.restype = W.HWND
user32.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]


class Mouse(C.Structure):
    _fields_ = [('dx', W.LONG), ('dy', W.LONG), ('mouseData', W.DWORD),
                ('flags', W.DWORD), ('time', W.DWORD), ('extra', C.c_size_t)]


class Key(C.Structure):
    _fields_ = [('vk', W.WORD), ('scan', W.WORD), ('flags', W.DWORD),
                ('time', W.DWORD), ('extra', C.c_size_t)]


class InputUnion(C.Union):
    _fields_ = [('mouse', Mouse), ('key', Key)]


class Input(C.Structure):
    _fields_ = [('type', W.DWORD), ('data', InputUnion)]


user32.SendInput.argtypes = [W.UINT, C.POINTER(Input), C.c_int]


def window_info(handle):
    title = C.create_unicode_buffer(1024)
    user32.GetWindowTextW(handle, title, len(title))
    pid = W.DWORD()
    user32.GetWindowThreadProcessId(handle, C.byref(pid))
    return {'handle': int(handle), 'title': title.value, 'pid': pid.value}


def front_app():
    """The window the user is looking at: the foreground window, skipping Saber's own windows. {'title', 'app'}."""
    try:
        u = C.windll.user32
        u.GetForegroundWindow.restype = C.c_void_p
        u.GetWindow.restype, u.GetWindow.argtypes = C.c_void_p, [C.c_void_p, C.c_uint]
        handle = u.GetForegroundWindow()
        for _ in range(200):
            if not handle:
                return {}
            title = C.create_unicode_buffer(512)
            u.GetWindowTextW(C.c_void_p(handle), title, 512)
            visible = u.IsWindowVisible(C.c_void_p(handle)) and not u.IsIconic(C.c_void_p(handle))
            if visible and title.value and not title.value.startswith('Saber Companion') and title.value not in ('Program Manager',):
                pid = W.DWORD()
                u.GetWindowThreadProcessId(C.c_void_p(handle), C.byref(pid))
                app = ''
                k = C.windll.kernel32
                k.OpenProcess.restype = C.c_void_p
                process = k.OpenProcess(0x1000, False, pid.value)          # PROCESS_QUERY_LIMITED_INFORMATION
                if process:
                    name = C.create_unicode_buffer(520)
                    size = W.DWORD(520)
                    if k.QueryFullProcessImageNameW(C.c_void_p(process), 0, name, C.byref(size)):
                        app = os.path.basename(name.value)
                    k.CloseHandle(C.c_void_p(process))
                return {'title': title.value[:200], 'app': app}
            handle = u.GetWindow(C.c_void_p(handle), 2)                    # GW_HWNDNEXT: next window below
    except Exception:
        pass
    return {}


def list_windows():
    windows = []
    callback_type = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)

    @callback_type
    def callback(handle, _):
        if user32.IsWindowVisible(handle):
            info = window_info(handle)
            if info['title'] and not info['title'].startswith('Saber Companion'):
                windows.append(info)
        return True

    user32.EnumWindows(callback, 0)
    return {'windows': windows, 'foreground': int(user32.GetForegroundWindow() or 0)}


def spotify_window(exe='spotify.exe'):
    """Find an app's main window by its process name (Spotify's title is the playing song)."""
    kernel32=C.windll.kernel32
    for window in list_windows().get('windows',[]):
        process=kernel32.OpenProcess(0x1000,False,window['pid'])
        if not process:continue
        try:
            size=W.DWORD(1024);buffer=C.create_unicode_buffer(1024)
            if kernel32.QueryFullProcessImageNameW(process,0,buffer,C.byref(size)) and buffer.value.lower().endswith(exe):
                return window
        finally:kernel32.CloseHandle(process)
    return None


def target(args):
    handle = args.get('handle')
    if type(handle) is not int or not user32.IsWindow(handle):
        raise ValueError('The target window no longer exists. List windows again.')
    info = window_info(handle)
    if info['title'].startswith('Saber Companion'):
        raise ValueError('Computer actions cannot target Saber herself.')
    if args.get('_expected_pid') is not None and info['pid'] != args['_expected_pid']:
        raise ValueError('The target window changed. List windows again.')
    if args.get('_expected_bounds') is not None:
        rect=W.RECT()
        user32.GetWindowRect(handle,C.byref(rect))
        if [rect.left,rect.top,rect.right,rect.bottom]!=args['_expected_bounds']:
            raise ValueError('The window moved or resized since the screenshot. Capture it again before clicking.')
    return handle


def focus(handle):
    if user32.IsIconic(handle):
        user32.ShowWindow(handle, 9)
    kernel32 = C.windll.kernel32
    for attempt in range(3):
        if user32.GetForegroundWindow() == handle:
            break
        front = user32.GetForegroundWindow()
        theirs = user32.GetWindowThreadProcessId(front, None) if front else 0
        mine = kernel32.GetCurrentThreadId()
        attached = bool(theirs) and theirs != mine and user32.AttachThreadInput(theirs, mine, True)
        try:
            # A harmless Alt tap tells Windows this process may change the foreground window.
            user32.keybd_event.argtypes = [W.BYTE, W.BYTE, W.DWORD, C.c_size_t]
            user32.keybd_event(0x12, 0, 0, 0)
            user32.keybd_event(0x12, 0, 2, 0)
            user32.BringWindowToTop(handle)
            user32.SetForegroundWindow(handle)
        finally:
            if attached:
                user32.AttachThreadInput(theirs, mine, False)
        time.sleep(.15 + attempt * .1)
    if user32.GetForegroundWindow() != handle:
        raise RuntimeError(f'Windows could not focus {window_info(handle)["title"]!r}; foreground is {window_info(user32.GetForegroundWindow())["title"]!r}. Select the target app, then retry.')


def require_focus(handle):
    if user32.GetForegroundWindow() != handle:
        raise RuntimeError('Focus changed. Input stopped.')


def send(events):
    array = (Input * len(events))(*events)
    if user32.SendInput(len(array), array, C.sizeof(Input)) != len(array):
        raise RuntimeError('Windows blocked the input.')


def keys(handle, codes):
    require_focus(handle)
    events = [Input(type=1, data=InputUnion(key=Key(vk=k))) for k in codes]
    events += [Input(type=1, data=InputUnion(key=Key(vk=k, flags=2))) for k in reversed(codes)]
    send(events)


def type_unicode(handle, text, chat=False):
    encoded = text.replace('\r\n', '\n').encode('utf-16-le')
    for offset in range(0, len(encoded), 2):
        require_focus(handle)
        unit = int.from_bytes(encoded[offset:offset + 2], 'little')
        if unit == 10:
            keys(handle, [16,13] if chat else [13])
        else:
            send([Input(type=1, data=InputUnion(key=Key(scan=unit, flags=4))),
                  Input(type=1, data=InputUnion(key=Key(scan=unit, flags=6)))])


class Accessibility:
    def __init__(self):
        import comtypes.client
        self.module = comtypes.client.GetModule('UIAutomationCore.dll')
        self.api = comtypes.client.CreateObject(self.module.CUIAutomation, interface=self.module.IUIAutomation)

    def pattern(self, element, name):
        identifier = getattr(self.module, f'UIA_{name}PatternId')
        interface = getattr(self.module, f'IUIAutomation{name}Pattern')
        try:
            pattern = element.GetCurrentPattern(identifier)
            return pattern.QueryInterface(interface) if pattern else None
        except Exception:
            return None

    def elements(self, handle):
        root = self.api.ElementFromHandle(handle)
        return root.FindAll(4, self.api.CreateTrueCondition())

    def at(self, handle, args):
        index = args.get('control_index')
        elements = self.elements(handle)
        if type(index) is not int or index < 0:
            raise ValueError('Control index is stale. Inspect again.')
        element = elements.GetElement(index) if index < elements.Length else None
        expected = args.get('_runtime_id')
        if element is None or expected is None or list(element.GetRuntimeId()) != expected:
            element = None
            if expected is not None:
                for i in range(min(elements.Length, 5000)):
                    candidate = elements.GetElement(i)
                    if list(candidate.GetRuntimeId()) == expected:
                        element = candidate
                        break
            if element is None:
                raise ValueError('The control changed since inspection. Inspect again.')
        if element.CurrentIsPassword:
            raise ValueError('Password fields are excluded.')
        if element.CurrentIsOffscreen or not element.CurrentIsEnabled:
            raise ValueError('This control is hidden or disabled.')
        return element

    def inspect(self, handle, query=None):
        elements = self.elements(handle)
        controls = []
        for index in range(min(elements.Length, 5000)):
            try:
                element = elements.GetElement(index)
                if element.CurrentIsOffscreen:
                    continue
                rect = element.CurrentBoundingRectangle
                if rect.right <= rect.left or rect.bottom <= rect.top:
                    continue
                control_type = element.CurrentControlType
                if control_type in (50025, 50026, 50033) and not element.CurrentName:
                    continue
                # Unnamed static text/images/groups/panes/customs are noise for the model.
                if control_type in (50020, 50006, 50026, 50033, 50025, 50034, 50038) and not element.CurrentName.strip():
                    continue
                entry = {'index': index, 'name': element.CurrentName[:300],
                         'is_editable': control_type == 50004,
                         'type': element.CurrentLocalizedControlType,
                         'runtime_id': list(element.GetRuntimeId()),
                         'bounds': {'x': rect.left, 'y': rect.top,
                                    'width': rect.right - rect.left, 'height': rect.bottom - rect.top},
                         'password': bool(element.CurrentIsPassword)}
                for attribute,key in (('CurrentHelpText','help'),('CurrentAutomationId','automation_id'),('CurrentAriaProperties','aria')):
                    try:
                        extra=getattr(element,attribute)
                        if extra:entry[key]=str(extra)[:300]
                    except Exception:pass
                if not entry['password']:
                    pattern = self.pattern(element, 'Value')
                    if pattern:
                        entry['read_only']=bool(pattern.CurrentIsReadOnly)
                        from .control_search import editable_control
                        entry['is_editable']=editable_control(control_type,True,entry['read_only'])
                        entry['value'] = pattern.CurrentValue[:1600]
                    else:
                        pattern = self.pattern(element, 'Text')
                        if pattern:
                            entry['value'] = pattern.DocumentRange.GetText(1600)
                controls.append(entry)
            except Exception:
                continue
        # Editable fields and actionable widgets precede decorative text/container nodes.
        priorities={'edit':0,'combo box':0,'button':1,'menu item':1,'check box':1,'tab item':2,'document':3,'link':4}
        controls.sort(key=lambda c: -1 if c.get('is_editable') and not c.get('read_only') else priorities.get(c['type'].lower(),5))
        from .control_search import select_controls
        controls,note=select_controls(controls,query)
        return {**window_info(handle), 'controls': controls[:250], 'truncated': elements.Length > 5000 or len(controls)>250,
                **({'search_note':note} if note else {})}


KEYS = {'ENTER': [13], 'TAB': [9], 'ESC': [27], 'BACKSPACE': [8], 'DELETE': [46],
        'CTRL+A': [17, 65], 'CTRL+C': [17, 67], 'CTRL+V': [17, 86],
        'CTRL+S': [17, 83], 'CTRL+Z': [17, 90], 'ALT+F4': [18, 115],
        'LEFT': [37], 'UP': [38], 'RIGHT': [39], 'DOWN': [40]}


def endpoint_volume():
    """Windows master volume (Core Audio IAudioEndpointVolume) through comtypes."""
    from ctypes import POINTER, c_float, c_int, c_uint, c_void_p
    from comtypes import GUID, IUnknown, COMMETHOD, HRESULT, CoCreateInstance, CLSCTX_ALL
    class IAudioEndpointVolume(IUnknown):
        _iid_ = GUID('{5CDF2C82-841E-4546-9722-0CF74078229A}')
        _methods_ = [
            COMMETHOD([], HRESULT, 'RegisterControlChangeNotify', (['in'], c_void_p, 'notify')),
            COMMETHOD([], HRESULT, 'UnregisterControlChangeNotify', (['in'], c_void_p, 'notify')),
            COMMETHOD([], HRESULT, 'GetChannelCount', (['out'], POINTER(c_uint), 'count')),
            COMMETHOD([], HRESULT, 'SetMasterVolumeLevel', (['in'], c_float, 'level'), (['in'], POINTER(GUID), 'context')),
            COMMETHOD([], HRESULT, 'SetMasterVolumeLevelScalar', (['in'], c_float, 'level'), (['in'], POINTER(GUID), 'context')),
            COMMETHOD([], HRESULT, 'GetMasterVolumeLevel', (['out'], POINTER(c_float), 'level')),
            COMMETHOD([], HRESULT, 'GetMasterVolumeLevelScalar', (['out'], POINTER(c_float), 'level')),
            COMMETHOD([], HRESULT, 'SetChannelVolumeLevel', (['in'], c_uint, 'channel'), (['in'], c_float, 'level'), (['in'], POINTER(GUID), 'context')),
            COMMETHOD([], HRESULT, 'SetChannelVolumeLevelScalar', (['in'], c_uint, 'channel'), (['in'], c_float, 'level'), (['in'], POINTER(GUID), 'context')),
            COMMETHOD([], HRESULT, 'GetChannelVolumeLevel', (['in'], c_uint, 'channel'), (['out'], POINTER(c_float), 'level')),
            COMMETHOD([], HRESULT, 'GetChannelVolumeLevelScalar', (['in'], c_uint, 'channel'), (['out'], POINTER(c_float), 'level')),
            COMMETHOD([], HRESULT, 'SetMute', (['in'], c_int, 'mute'), (['in'], POINTER(GUID), 'context')),
            COMMETHOD([], HRESULT, 'GetMute', (['out'], POINTER(c_int), 'mute')),
        ]
    class IMMDevice(IUnknown):
        _iid_ = GUID('{D666063F-1587-4E43-81F1-B948E807363F}')
        _methods_ = [COMMETHOD([], HRESULT, 'Activate', (['in'], POINTER(GUID), 'iid'), (['in'], c_uint, 'context'),
                               (['in'], c_void_p, 'params'), (['out'], POINTER(POINTER(IUnknown)), 'interface'))]
    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID('{A95664D2-9614-4F35-A746-DE8DB63617E6}')
        _methods_ = [
            COMMETHOD([], HRESULT, 'EnumAudioEndpoints', (['in'], c_int, 'flow'), (['in'], c_uint, 'mask'), (['out'], POINTER(c_void_p), 'devices')),
            COMMETHOD([], HRESULT, 'GetDefaultAudioEndpoint', (['in'], c_int, 'flow'), (['in'], c_int, 'role'), (['out'], POINTER(POINTER(IMMDevice)), 'device')),
        ]
    enumerator = CoCreateInstance(GUID('{BCDE0395-E52F-467C-8E3D-C4579291692E}'), IMMDeviceEnumerator, CLSCTX_ALL)
    device = enumerator.GetDefaultAudioEndpoint(0, 1)   # speakers/headphones, multimedia role
    iid = IAudioEndpointVolume._iid_
    return device.Activate(C.byref(iid), CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume)


def execute(name, args):
    if name=='system_volume':
        volume=endpoint_volume()
        if args.get('mute') is not None:
            volume.SetMute(1 if args['mute'] else 0, None)
        if args.get('percent') is not None or args.get('change') is not None:
            current=round(volume.GetMasterVolumeLevelScalar()*100)
            level=int(args['percent']) if args.get('percent') is not None else current+int(args['change'])
            level=max(0,min(100,level))
            volume.SetMasterVolumeLevelScalar(level/100,None)
            if level>0 and args.get('mute') is None:volume.SetMute(0,None)
        return {'volume':round(volume.GetMasterVolumeLevelScalar()*100),'muted':bool(volume.GetMute())}
    if name=='media_control':
        codes={'play_pause':0xB3,'next_track':0xB0,'previous_track':0xB1,'volume_down':0xAE,'volume_up':0xAF,'mute':0xAD}
        action=args.get('control')
        if action not in codes:raise ValueError('Unsupported media control.')
        user32.keybd_event.argtypes=[W.BYTE,W.BYTE,W.DWORD,C.c_size_t]
        user32.keybd_event(codes[action],0,0,0)
        user32.keybd_event(codes[action],0,2,0)
        return {'requested':action,'note':'One Windows media key sent; playback state is not verified.'}
    if name=='desktop_overview':
        from .capture import capture
        x,y,w,h=(user32.GetSystemMetrics(i) for i in (76,77,78,79))
        png,size=capture(x,y,w,h,max_edge=1280)
        return {'origin':[x,y],'original_size':[w,h],'image_size':size,'front':front_app(),
                'capture_method':'visible whole-desktop overview, all monitors',
                'note':'Overview only. Small text may be unreadable; obscured windows are not visible. List windows and inspect or capture the intended window before acting. This overview cannot be used with click_image.',
                'image_base64':base64.b64encode(png).decode()}
    if name=='app_window':
        exe=str(args.get('exe','')).lower()
        if not exe.endswith('.exe'):raise ValueError('Give an .exe name.')
        found=spotify_window(exe)
        if not found:raise ValueError('That app has no open window.')
        return found
    if name=='scan_frame':
        # Capture only the scanner-frame area, from the app window under it.
        x,y,w,h=[int(v) for v in args.get('_region',[0,0,0,0])]
        if w<40 or h<40:raise ValueError(f'The scanner frame is not set. Ask {USER_NAME} to place it.')
        user32.WindowFromPoint.restype=C.c_void_p
        user32.GetAncestor.restype=C.c_void_p
        user32.GetAncestor.argtypes=[C.c_void_p,C.c_uint]
        hit=user32.WindowFromPoint(W.POINT(x+w//2,y+h//2))
        handle=user32.GetAncestor(hit,2) if hit else None
        if not handle:raise ValueError('No app window is under the scanner frame.')
        info=window_info(handle)
        if info['title'].startswith('Saber Companion'):raise ValueError('Only Saber is under the scanner frame. Move it over an app.')
        rect=W.RECT();user32.GetWindowRect(C.c_void_p(handle),C.byref(rect))
        left,top=max(x,rect.left),max(y,rect.top)
        right,bottom=min(x+w,rect.right),min(y+h,rect.bottom)
        if right-left<20 or bottom-top<20:raise ValueError('The scanner frame does not overlap an app window.')
        from .capture import capture_window
        png,metadata=capture_window(handle,(left,top,right-left,bottom-top))
        return {**info,**metadata,'scan_region':[left,top,right-left,bottom-top],
                'image_base64':base64.b64encode(png).decode(),
                'note':f'This is ONLY the scanner-frame area {USER_NAME} marked. Use click_image with this image_id to act inside it.'}
    if name=='screen_context':
        return execute('desktop_overview', {})
    if name == 'list_windows':
        return list_windows()
    if name == 'open_app':
        executable = args.get('_executable')
        if not executable:
            raise ValueError('App alias is not configured.')
        if str(args.get('app', '')).lower() in ('chrome', 'google chrome', 'browser'):
            # Launching chrome.exe while Chrome is running opens a NEW window (often the profile picker).
            running = [w for w in list_windows().get('windows', []) if w['title'] == 'Google Chrome' or w['title'].endswith(' - Google Chrome')]
            if running:
                return {'already_open': 'chrome', 'handle': running[0]['handle'],
                        'next': 'Chrome is already open; do not launch it again. To open a website use open_url.'}
        process = subprocess.Popen([executable], shell=False)
        time.sleep(.7)
        return {'launched': args['app'], 'pid': process.pid, 'next': 'List windows to verify launch.'}
    if name == 'spotify_search':
        from urllib.parse import quote
        query=str(args.get('query','')).strip()
        if not query or len(query)>200:raise ValueError('Search text must be 1-200 characters.')
        os.startfile('spotify:search:'+quote(query))
        found=None
        for _ in range(16):
            time.sleep(.5)
            found=spotify_window()
            if found:break
        if not found:raise ValueError('Spotify did not open a window.')
        return found
    if name == 'open_url':
        url = args.get('url', '')
        parts = urlsplit(url)
        if parts.scheme not in ('http', 'https') or not parts.netloc:
            raise ValueError('Only absolute HTTP(S) addresses are supported.')
        os.startfile(url)
        return {'requested_url': url, 'next': 'Inspect the browser to verify.'}
    handle = target(args)
    if name=='navigate_browser':
        url=args.get('url','');parts=urlsplit(url)
        if parts.scheme not in ('http','https') or not parts.netloc:
            raise ValueError('Only HTTP(S) navigation is supported.')
        if not window_info(handle)['title'].endswith(' - Google Chrome'):
            raise ValueError('Target is not an observed Chrome browsing window.')
        focus(handle)
        keys(handle,[17,84])  # New tab in this existing profile/window.
        time.sleep(.2)
        require_focus(handle)
        type_unicode(handle,url)
        keys(handle,[13])
        return {'requested_url':url,'next':'Navigation requested once in the existing browser window. Verify the page; do not launch another browser.'}
    if name == 'close_window':
        C.set_last_error(0)
        if not user32.PostMessageW(handle, 0x0010, 0, 0):
            error=C.get_last_error()
            raise RuntimeError(f'Windows rejected closing this window (error {error}). '+
                               ('Access denied: the app may be elevated; ordinary Saber cannot control elevated apps.' if error==5 else 'Inspect the window and try its Close button or ALT+F4.'))
        for _ in range(20):
            if not user32.IsWindow(handle) or not user32.IsWindowVisible(handle):
                return {'closed': True, 'note': 'Window closed or hidden; tray apps may remain running.'}
            time.sleep(.1)
        return {'closed': False, 'next': 'The window remains open, possibly awaiting a save prompt. Inspect it; do not discard unsaved work.'}
    if name == 'inspect_window':
        return Accessibility().inspect(handle,args.get('query'))
    if name == 'find_input':
        from .control_search import input_candidates
        result=Accessibility().inspect(handle)
        result['controls']=input_candidates(result['controls'],args['purpose'])
        result['next']=('These are editable candidates, not buttons. Confirm the label and intended recipient before typing. '
                        'Unknown input_kind=text is ambiguous; use the screenshot if necessary.')
        if not result['controls'] or (args['purpose']!='text' and not any(c['purpose_match'] for c in result['controls'])):
            result['next']='No clearly identified input for this purpose. Use visual inspection to locate the field; do not click unrelated buttons or assume an unlabeled field is the composer.'
            if args.get('_screen_access'):
                from .capture import capture_window
                png,metadata=capture_window(handle)
                result.update(metadata,image_base64=base64.b64encode(png).decode())
            else:
                result['next']+=' Screen reading is disabled; ask the user to enable it or focus the field.'
        return result
    if name in ('screenshot','screenshot_region'):
        from .capture import capture_window
        region=tuple(args[k] for k in ('x','y','width','height')) if name=='screenshot_region' else None
        png,metadata=capture_window(handle,region)
        return {**window_info(handle),**metadata,'image_base64':base64.b64encode(png).decode(),
                'note':'Map image coordinates to desktop: desktop_x=origin_x+image_x*original_width/image_width (same for y). Small or uncertain text requires screenshot_region or inspect_window.'}
    if name not in ('type_text', 'send_message', 'click_control', 'click', 'move_mouse'):
        focus(handle)
    if name == 'focus_window':
        return {'focused': handle}
    if name == 'type_keys':
        text=args.get('text')
        if not isinstance(text,str) or len(text)>12000:
            raise ValueError('Text must contain at most 12000 characters.')
        try:
            element=Accessibility().api.GetFocusedElement()
            password=bool(element.CurrentIsPassword)
        except Exception:
            password=False
        if password:
            raise ValueError('Password fields are excluded.')
        type_unicode(handle,text)
        return {'written':len(text),'verified':False,'next':'Read back the field or screenshot to verify; input delivery alone does not prove success.'}
    if name in ('type_text','send_message'):
        text = args.get('text')
        if not isinstance(text, str) or len(text) > 12000:
            raise ValueError('Text must contain at most 12000 characters.')
        accessibility = Accessibility()
        chat_entry=name=='send_message' or 'discord' in window_info(handle)['title'].lower()
        if 'control_index' in args:
            element = accessibility.at(handle, args)
            pattern = accessibility.pattern(element, 'Value')
            # Chromium/Electron SetValue can change the accessibility value
            # without dispatching the input events used by the actual app.
            framework=str(getattr(element,'CurrentFrameworkId','')).casefold()
            keyboard_entry=chat_entry or framework in ('chrome','chromium')
            if pattern and not pattern.CurrentIsReadOnly and not keyboard_entry:
                pattern.SetValue(text)
                return {'written': len(text), 'verified': pattern.CurrentValue == text}
            if element.CurrentControlType not in (50003, 50004, 50030):
                raise ValueError('This control is not an editable text surface.')
            focus(handle)
            element.SetFocus()
            time.sleep(.1)
            keys(handle, [17, 65])
        else:
            focus(handle)
            element = accessibility.api.GetFocusedElement()
            if element.CurrentIsPassword:
                raise ValueError('Password fields are excluded.')
            if element.CurrentControlType not in (50003, 50004, 50030):
                raise ValueError('Focus an editable text surface first.')
        type_unicode(handle, text, chat=chat_entry)
        if name=='send_message':
            if not text.strip():raise ValueError('Cannot send an empty message.')
            def read_editor():
                current=accessibility.at(handle,args)
                value=accessibility.pattern(current,'Value')
                if value:return value.CurrentValue
                value=accessibility.pattern(current,'Text')
                return value.DocumentRange.GetText(12000) if value else None
            import re as _re, unicodedata as _ud
            def normalize(value):
                # Chat apps rewrite emoji (images, :shortcodes:, variation selectors) and spacing,
                # so compare the words only. Different wording still blocks sending.
                if not isinstance(value,str):return None
                value=_re.sub(r':[a-z0-9_+\-]{2,32}:','',value)
                value=''.join(ch for ch in value if not (ord(ch)>0xFFFF or _ud.category(ch) in ('So','Cf','Mn','Cs','Co')))
                return ' '.join(value.split()).casefold()
            matched=False
            for _ in range(12):
                if normalize(read_editor())==normalize(text):matched=True;break
                time.sleep(.1)
            if not matched:
                # Clear the failed draft so a retry doesn't stack text in the composer.
                try:
                    require_focus(handle)
                    keys(handle,[17,65]);time.sleep(.05);keys(handle,[8])
                except Exception:
                    pass
                return {'submitted':False,'error':'Draft read-back did not match, so Enter was NOT pressed. The composer was cleared. Retry send_message ONCE with the same text on the same composer; do not rewrite the message.'}
            require_focus(handle)
            keys(handle,[13])
            time.sleep(.3)
            return {'submitted':True,'verified':False,'next':'Enter was pressed once after exact draft read-back. Inspect the conversation to verify the message appeared for the intended recipient. Do not send another copy merely because verification is uncertain.'}
        return {'written': len(text), 'verified': False, 'next': 'Inspect the window to verify text.'}
    if name == 'click_control':
        accessibility = Accessibility()
        element = accessibility.at(handle, args)
        for pattern_name, method in [('Invoke', 'Invoke'), ('SelectionItem', 'Select'), ('Toggle', 'Toggle')]:
            pattern = accessibility.pattern(element, pattern_name)
            if pattern:
                getattr(pattern, method)()
                return {'invoked': args['control_index'], 'next': 'Inspect the result.'}
        raise ValueError('This control has no supported action. Inspect its bounds before a coordinate click.')
    if name in ('click', 'move_mouse', 'scroll'):
        rect = W.RECT()
        user32.GetWindowRect(handle, C.byref(rect))
        x, y = (args.get('x'), args.get('y')) if name != 'scroll' else ((rect.left + rect.right)//2, (rect.top + rect.bottom)//2)
        if type(x) is not int or type(y) is not int or not (rect.left <= x < rect.right and rect.top <= y < rect.bottom):
            raise ValueError('Coordinates must be inside the chosen window.')
        hit = user32.WindowFromPoint(W.POINT(x, y))
        if user32.GetAncestor(hit, 2) != handle:
            raise ValueError('Another window covers this point. Move it aside and inspect again.')
        user32.SetCursorPos(x, y)
        if name=='scroll':
            require_focus(handle)
        if name == 'click':
            button=args.get('button','left')
            count=args.get('count',1)
            if button not in ('left','right','middle') or type(count) is not int or count not in (1,2):
                raise ValueError('Use left/right/middle and count 1 or 2.')
            down,up={'left':(2,4),'right':(8,16),'middle':(32,64)}[button]
            for _ in range(count):
                if user32.GetAncestor(user32.WindowFromPoint(W.POINT(x,y)),2)!=handle:
                    raise ValueError('Target became covered. Inspect again.')
                send([Input(data=InputUnion(mouse=Mouse(flags=down))), Input(data=InputUnion(mouse=Mouse(flags=up)))])
                time.sleep(.06)
        elif name == 'scroll':
            steps = max(-10, min(10, int(args.get('steps', 0))))
            send([Input(data=InputUnion(mouse=Mouse(flags=0x800, mouseData=(steps*120) & 0xffffffff)))])
        return {'dispatched': name, 'next': 'Inspect the result.'}
    if name == 'hold_key':
        key = str(args.get('key', '')).upper()
        ms = args.get('milliseconds')
        if type(ms) is not int or not 100 <= ms <= 5000:
            raise ValueError('Hold time must be 100-5000 milliseconds.')
        codes = key_codes(key)
        require_focus(handle)
        user32.keybd_event.argtypes = [W.BYTE, W.BYTE, W.DWORD, C.c_size_t]
        for code in codes:
            user32.keybd_event(code, 0, 0, 0)
        try:
            time.sleep(ms / 1000)
        finally:
            for code in reversed(codes):
                user32.keybd_event(code, 0, 2, 0)
        return {'held': key, 'milliseconds': ms, 'next': 'Check the result with a screenshot.'}
    if name == 'key':
        key = str(args.get('key', '')).upper()
        keys(handle, key_codes(key))
        return {'sent': key, 'next': 'Inspect the result.'}
    raise ValueError('Unknown action.')


def helper_main():
    try:
        user32.SetProcessDPIAware()
        request = json.loads(sys.stdin.buffer.readline().decode('utf-8'))
        result = execute(request['action'], request.get('args', {}))
    except Exception as error:
        result = {'error': str(error)}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode('utf-8'))
    sys.stdout.buffer.flush()


def serve_main():
    """Long-lived helper: one JSON request per line in, one JSON result per line out."""
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass
    for raw in sys.stdin.buffer:
        if not raw.strip():
            continue
        try:
            request = json.loads(raw.decode('utf-8'))
            result = execute(request['action'], request.get('args', {}))
        except Exception as error:
            result = {'error': str(error)}
        sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode('utf-8') + b'\n')
        sys.stdout.buffer.flush()


if __name__ == '__main__':
    if '--serve' in sys.argv:
        serve_main()
    else:
        helper_main()
