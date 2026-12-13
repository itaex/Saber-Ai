"""Saber's speaking voice: text-to-speech for her replies.

Engines
  windows : the voices built into Windows (works right away, no download)
  clone   : Chatterbox (local, MIT). Clones the voice in a short sample you add. Needs
            setup-voice-clone.cmd once; runs in its own Python so Saber stays light.
"""
import ctypes
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
VOICES = DATA / 'voices'
SPOKEN = DATA / 'tts'
ENV_PY = ROOT / 'tools' / 'voice-clone' / 'env' / 'Scripts' / 'python.exe'
PORT = 8765
ALIAS = 'saber_voice'
DEFAULTS = {'tts_on': False, 'tts_engine': 'windows', 'tts_windows_voice': '', 'tts_rate': 0, 'tts_voice_file': '',
            'tts_consent': False, 'tts_exaggeration': 0.5, 'tts_cfg': 0.5, 'tts_device': 'cuda', 'tts_speak_comments': False,
            'tts_to_mic': False, 'tts_cable_device': '', 'tts_mic_device': '', 'tts_passthrough': True, 'tts_speakers': True, 'tts_volume': 0.9, 'tts_language': 'auto'}


def speakable(text):
    """Strip what should not be read aloud: emoji, *actions*, links, code, markdown."""
    text = re.sub(r'```.*?```', ' ', text, flags=re.S)
    text = re.sub(r'https?://\S+', ' link ', text)
    text = re.sub(r'\*[^*\n]{1,80}\*', ' ', text)
    text = re.sub(r'[`#>_~|]', ' ', text)
    text = ''.join(ch for ch in text if ord(ch) < 0x2190 or 0x0600 <= ord(ch) <= 0x06FF or 0xFB50 <= ord(ch) <= 0xFEFF)
    return re.sub(r'\s+', ' ', text).strip()


def chunks(text, limit=240):
    """Sentence-sized pieces so the first one starts playing quickly."""
    parts, current = [], ''
    for sentence in re.split(r'(?<=[.!?؟،])\s+', text):
        if len(current) + len(sentence) + 1 <= limit:
            current = (current + ' ' + sentence).strip()
        else:
            if current:
                parts.append(current)
            while len(sentence) > limit:
                cut = sentence.rfind(' ', 0, limit)
                cut = cut if cut > 40 else limit
                parts.append(sentence[:cut]); sentence = sentence[cut:].strip()
            current = sentence
    if current:
        parts.append(current)
    return parts


def language_of(text):
    return 'ar' if re.search(r'[؀-ۿ]', text) else 'en'


def windows_voices():
    try:
        import comtypes.client
        voice = comtypes.client.CreateObject('SAPI.SpVoice')
        tokens = voice.GetVoices()
        return [tokens.Item(i).GetDescription() for i in range(tokens.Count)]
    except Exception:
        return []


def windows_speak_to_file(text, path, name, rate):
    import comtypes
    import comtypes.client
    comtypes.CoInitialize()
    try:
        voice = comtypes.client.CreateObject('SAPI.SpVoice')
        if name:
            tokens = voice.GetVoices()
            for i in range(tokens.Count):
                if tokens.Item(i).GetDescription() == name:
                    voice.Voice = tokens.Item(i)
                    break
        voice.Rate = max(-10, min(10, int(rate)))
        stream = comtypes.client.CreateObject('SAPI.SpFileStream')
        stream.Open(str(path), 3, False)
        voice.AudioOutputStream = stream
        voice.Speak(text, 0)
        stream.Close()
    finally:
        comtypes.CoUninitialize()


class Voice:
    def __init__(self, app):
        self.app = app
        self.server = None
        self.generation = 0
        self.ready = queue.Queue()
        self.playing = False
        self.lock = threading.Lock()
        self.bridge = None
        app.root.after(200, self.pump)
        app.root.after(1500, self.apply_bridge)

    # ---------- her voice through the microphone ----------
    def apply_bridge(self):
        """Start/stop the virtual-mic mix to match Settings → Voice."""
        if self.bridge:
            self.bridge.stop()
            self.bridge = None
        if not self.get('tts_to_mic'):
            return
        try:
            from .mic_bridge import MicBridge, devices
            inputs, outputs = devices()
            def pick(table, name):
                return next((i for label, i in table.items() if name and label.split(': ', 1)[-1] == name.split(': ', 1)[-1]), None)
            chosen = pick(outputs, self.get('tts_cable_device'))
            if chosen is not None and 'cable' not in self.get('tts_cable_device').casefold():
                chosen = None   # speakers/headphones picked by mistake: Discord would never hear her
            # every VB-Cable playback entry, the chosen one first, then plain "CABLE Input" on MME (the most forgiving)
            def rank(item):
                label = item[0].casefold()
                return (item[1] != chosen, 'cable input' not in label, '(mme)' not in label, '16ch' in label)
            cables = [i for label, i in sorted(outputs.items(), key=rank) if 'cable' in label.casefold()]
            if not cables:
                raise RuntimeError('No virtual cable found. Install VB-CABLE (free, vb-audio.com), restart the PC, then pick "CABLE Input".')
            mic = pick(inputs, self.get('tts_mic_device'))
            if mic is None or 'cable' in self.get('tts_mic_device').casefold():
                # never the cable itself, a "Sound Mapper"/"Primary" alias (those follow the Windows default, which
                # VB-CABLE often hijacks) or Stereo Mix: pick a real microphone by name, MME first
                def real(label):
                    low = label.casefold()
                    return not any(w in low for w in ('cable', 'mapper', 'primary', 'stereo mix', 'what u hear', 'voicemeeter'))
                def score(label):
                    low = label.casefold()
                    return ('microphone array' not in low, 'microphone' not in low and 'mic' not in low, '(mme)' not in low)
                real_mics = sorted((label for label in inputs if real(label)), key=score)
                mic = inputs[real_mics[0]] if real_mics else None
                if real_mics:
                    self.notice('Voice to mic: mixing in your microphone ' + real_mics[0].split(': ', 1)[-1] + '.')
            last = None
            for cable in cables:
                bridge = MicBridge()
                try:
                    bridge.start(cable, mic, passthrough=self.get('tts_passthrough') and mic is not None)
                except Exception as error:
                    last = error
                    continue
                self.bridge = bridge
                names = {i: label for label, i in outputs.items()}
                mics = {i: label for label, i in inputs.items()}
                self.bridge_log(f'started: cable={names.get(cable)} mic={mics.get(mic)} mic_rate={bridge.mic_rate} passthrough={bridge.passthrough}')
                self.app.root.after(5000, self.bridge_meter)
                if cable != chosen:
                    used = next(label for label, i in outputs.items() if i == cable)
                    self.notice('Voice to mic: that cable would not open, so I am using ' + used.split(': ', 1)[-1] + ' instead.')
                return
            self.bridge_log('failed on every cable: ' + str(last))
            raise RuntimeError(str(last))
        except Exception as error:
            self.notice('Voice to mic: ' + str(error)[:180])

    # ---------- settings ----------
    def get(self, key):
        return self.app.settings.get(key, DEFAULTS[key])

    # ---------- public ----------
    def say(self, text, force=False):
        try:
            from .ui import crumb
            crumb('voice say', bool(force or self.get('tts_on')), (text or '')[:40])
        except Exception:
            pass
        if not (force or self.get('tts_on')):
            return
        text = speakable(text or '')
        if not text:
            return
        self.stop()
        generation = self.generation
        threading.Thread(target=self.produce, args=(text, generation), daemon=True).start()

    def bridge_log(self, text):
        try:
            with open(DATA / 'voice-bridge.log', 'a', encoding='utf-8') as file:
                file.write(time.strftime('%H:%M:%S ') + text + '\n')
        except OSError:
            pass

    def bridge_meter(self):
        """Every 5 s while running: how loud the mic and the cable signal were (0 = silence)."""
        bridge = self.bridge
        if not bridge or getattr(bridge, 'meter_count', 0) >= 24:   # log only the first 2 minutes
            return
        bridge.meter_count = getattr(bridge, 'meter_count', 0) + 1
        self.bridge_log(f'levels: mic={bridge.peak_mic:.3f} into_cable={bridge.peak_voice:.3f} mic_blocks={len(bridge.mic)}')
        bridge.peak_mic = bridge.peak_voice = 0.0
        try:
            self.app.root.after(5000, self.bridge_meter)
        except Exception:
            pass

    def stop(self):
        self.generation += 1
        while not self.ready.empty():
            try:
                self.ready.get_nowait()
            except queue.Empty:
                break
        if self.playing:
            ctypes.windll.winmm.mciSendStringW(f'close {ALIAS}', None, 0, None)
            self.playing = False
        if self.bridge:
            self.bridge.silence()

    def shutdown(self, keep_bridge=False):
        self.stop()
        if self.bridge and not keep_bridge:
            self.bridge.stop()
            self.bridge = None
        self.quit_server()

    def quit_server(self):
        """Fully close the voice-clone engine so its ~2 GB of RAM (and VRAM) is given back.

        The env's python.exe is only a small launcher; the real (big) Python is its child, so terminating
        the launcher alone can leave the model loaded. Ask the server itself to exit first.
        """
        try:
            request = urllib.request.Request(f'http://127.0.0.1:{PORT}/quit', data=b'{}', headers={'Content-Type': 'application/json'})
            urllib.request.urlopen(request, timeout=2).read()
        except Exception:
            pass
        server, self.server = self.server, None
        if server and server.poll() is None:
            try:
                server.terminate()
            except Exception:
                pass

    def power(self, on):
        """Her whole voice on/off. Off = stop talking AND close the voice engine to free its memory."""
        self.app.settings['tts_on'] = bool(on)
        if on:
            self.notice('Voice on.' + (' The voice model loads the first time she speaks.' if self.get('tts_engine') == 'clone' else ''))
            return
        self.stop()
        threading.Thread(target=self.quit_server, daemon=True).start()
        self.notice('Voice off · voice engine closed, its memory is freed.')

    # ---------- producing audio ----------
    def notice(self, text):
        try:
            from .ui import crumb
            crumb('voice notice', text[:60])
        except Exception:
            pass
        from .uithread import post
        post(lambda: self.app.notice.set(text))      # notice() is called from the voice threads

    def produce(self, text, generation):
        SPOKEN.mkdir(parents=True, exist_ok=True)
        for old in SPOKEN.glob('*.wav'):
            if time.time() - old.stat().st_mtime > 600:
                try:old.unlink()
                except OSError:pass
        try:
            for index, part in enumerate(chunks(text)):
                if generation != self.generation:
                    return
                out = SPOKEN / f'say-{generation}-{index}-{int(time.time()*1000)}.wav'
                if self.get('tts_engine') == 'clone':
                    self.clone_to_file(part, out)
                else:
                    name = self.get('tts_windows_voice')
                    if (self.get('tts_language') == 'ar' or (self.get('tts_language') == 'auto' and language_of(part) == 'ar')):
                        arabic = next((v for v in windows_voices() if 'arab' in v.casefold() or 'hoda' in v.casefold() or 'naayf' in v.casefold()), None)
                        name = arabic or name
                    windows_speak_to_file(part, out, name, self.get('tts_rate'))
                if generation == self.generation:
                    self.ready.put((generation, out))
        except Exception as error:
            if generation == self.generation:
                self.notice('Voice: ' + str(error)[:160])

    def ensure_server(self):
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/health', timeout=2) as response:
                return json.loads(response.read())
        except Exception:
            pass
        if not ENV_PY.is_file():
            raise RuntimeError('Voice cloning is not installed yet. Run setup-voice-clone.cmd in the Saber folder once.')
        with self.lock:
            if not (self.server and self.server.poll() is None):
                log = open(DATA / 'voice-server.log', 'a', encoding='utf-8')
                self.server_device = self.get('tts_device')
                self.server = subprocess.Popen([str(ENV_PY), str(Path(__file__).with_name('voice_server.py')), str(PORT), self.get('tts_device')],
                                               cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT, creationflags=0x08000000)
        for _ in range(120):
            time.sleep(0.5)
            if self.server.poll() is not None:
                raise RuntimeError('The voice server stopped. See data/voice-server.log.')
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/health', timeout=2) as response:
                    return json.loads(response.read())
            except Exception:
                continue
        raise RuntimeError('The voice server did not start in time.')

    def clone_to_file(self, text, out):
        ref = self.get('tts_voice_file')
        if ref and not os.path.isfile(ref):          # project folder moved: look for the same sample in data/voices
            local = Path(__file__).resolve().parents[1] / 'data' / 'voices' / os.path.basename(ref)
            if local.is_file():
                ref = str(local)
        if ref and not self.get('tts_consent'):
            raise RuntimeError('Tick the permission box in Settings → Voice before using a cloned voice.')
        if ref and not os.path.isfile(ref):
            raise RuntimeError('The voice sample file is missing. Add it again in Settings → Voice.')
        health = self.ensure_server()
        forced = self.get('tts_language')
        language = forced if forced in ('ar', 'en') else language_of(text)
        kind = 'mtl' if language != 'en' else ('turbo' if ref else 'en')
        if kind not in health.get('loaded', []):
            self.notice('Loading the voice model… the very first time it downloads (about 1–3 GB), so this can take a few minutes.')
        body = json.dumps({'text': text, 'out': str(out), 'ref': ref or None, 'language': language,
                           'exaggeration': self.get('tts_exaggeration'), 'cfg': self.get('tts_cfg')}).encode()
        request = urllib.request.Request(f'http://127.0.0.1:{PORT}/tts', data=body, headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=1800) as response:
                result = json.loads(response.read())
        except urllib.error.HTTPError as error:
            raise RuntimeError(json.loads(error.read() or b'{}').get('error', str(error)))
        if not result.get('ok'):
            raise RuntimeError(result.get('error', 'voice failed'))
        self.notice('')

    # ---------- playing (UI thread) ----------
    def pump(self):
        try:
            winmm = ctypes.windll.winmm
            if self.playing:
                mode = ctypes.create_unicode_buffer(64)
                winmm.mciSendStringW(f'status {ALIAS} mode', mode, 64, None)
                if mode.value != 'playing':
                    winmm.mciSendStringW(f'close {ALIAS}', None, 0, None)
                    self.playing = False
            if not self.playing and not self.ready.empty():
                generation, path = self.ready.get_nowait()
                if generation == self.generation and path.is_file():
                    try:
                        self.app.pause_wake()
                        self.app.wake_resume = time.monotonic() + 2
                    except Exception:
                        pass
                    winmm.mciSendStringW(f'close {ALIAS}', None, 0, None)
                    if not winmm.mciSendStringW(f'open "{path}" type mpegvideo alias {ALIAS}', None, 0, None):
                        to_speakers = self.get('tts_speakers') or not self.bridge
                        level = int(max(0.0, min(1.0, float(self.get('tts_volume')))) * 1000) if to_speakers else 0   # own volume, separate from voice clips
                        winmm.mciSendStringW(f'setaudio {ALIAS} volume to {level}', None, 0, None)   # silent copy still paces the chunks
                        if self.bridge:
                            try:
                                self.bridge.say(path)
                            except Exception as error:
                                self.app.notice.set('Voice to mic: ' + str(error)[:120])
                        winmm.mciSendStringW(f'play {ALIAS}', None, 0, None)
                        self.playing = True
                        try:
                            self.app.pose, self.app.pose_until = 5, time.monotonic() + 2
                        except Exception:
                            pass
        except Exception:
            pass
        try:
            self.app.root.after(120, self.pump)
        except Exception:
            pass


# ---------- Settings → Voice page ----------
def settings_panel(frame, app):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    from .ui import NAVY, GOLD, BLUE, WHITE, DEEP, PINK
    s = app.settings
    for key, value in DEFAULTS.items():
        s.setdefault(key, value)
    on = tk.BooleanVar(value=s['tts_on'])
    comments = tk.BooleanVar(value=s['tts_speak_comments'])
    engine = tk.StringVar(value='Clone a voice (Chatterbox)' if s['tts_engine'] == 'clone' else 'Windows voice')
    winvoice = tk.StringVar(value=s['tts_windows_voice'])
    rate = tk.IntVar(value=s['tts_rate'])
    sample = tk.StringVar(value=s['tts_voice_file'])
    consent = tk.BooleanVar(value=s['tts_consent'])
    emotion = tk.DoubleVar(value=s['tts_exaggeration'])
    pace = tk.DoubleVar(value=s['tts_cfg'])
    device = tk.StringVar(value='GPU (fast)' if s['tts_device'] == 'cuda' else 'CPU (slow, saves VRAM)')

    def label(text, colour=GOLD, **kw):
        tk.Label(frame, text=text, bg=NAVY, fg=colour, justify='left', **kw).pack(anchor='w', pady=(10, 2))

    def check(text, var):
        tk.Checkbutton(frame, text=text, variable=var, bg=NAVY, fg=WHITE, selectcolor=DEEP, activebackground=NAVY,
                       activeforeground=WHITE).pack(anchor='w', pady=2)

    check('Speak Saber’s replies out loud', on)
    check('Also speak her live screen comments', comments)
    loud = tk.DoubleVar(value=s['tts_volume'])
    tk.Label(frame, text='Voice volume', bg=NAVY, fg=BLUE).pack(anchor='w', pady=(8, 0))
    tk.Scale(frame, from_=0.0, to=1.0, resolution=0.05, orient='horizontal', variable=loud, bg=NAVY, fg=WHITE,
             troughcolor=DEEP, highlightthickness=0, length=260).pack(anchor='w')
    spoken = tk.StringVar(value={'ar': '\u0627\u0644\u0639\u0631\u0628\u064a\u0629 (Arabic)', 'en': 'English'}.get(s['tts_language'], 'Auto (match each sentence)'))
    label('Voice language')
    ttk.Combobox(frame, textvariable=spoken, values=['Auto (match each sentence)', '\u0627\u0644\u0639\u0631\u0628\u064a\u0629 (Arabic)', 'English'],
                 state='readonly', width=32).pack(anchor='w')
    tk.Label(frame, text='Arabic uses the multilingual voice model (clone engine). For Windows voices, install the Arabic speech pack in Windows Settings \u2192 Time & language \u2192 Speech.',
             bg=NAVY, fg=BLUE, justify='left', wraplength=520).pack(anchor='w', pady=(2, 0))
    label('Voice engine')
    engine_picker = ttk.Combobox(frame, textvariable=engine, values=['Windows voice', 'Clone a voice (Chatterbox)'], state='readonly', width=32)
    engine_picker.pack(anchor='w')

    # windows voice
    win_box = tk.Frame(frame, bg=NAVY)
    tk.Label(win_box, text='Windows voice', bg=NAVY, fg=BLUE).pack(anchor='w', pady=(8, 2))
    voices = windows_voices()
    if voices and not winvoice.get():
        winvoice.set(voices[0])
    ttk.Combobox(win_box, textvariable=winvoice, values=voices, state='readonly', width=46).pack(anchor='w')
    tk.Label(win_box, text='Speed', bg=NAVY, fg=BLUE).pack(anchor='w', pady=(8, 0))
    tk.Scale(win_box, from_=-5, to=5, orient='horizontal', variable=rate, bg=NAVY, fg=WHITE, troughcolor=DEEP,
             highlightthickness=0, length=260).pack(anchor='w')

    # clone voice
    clone_box = tk.Frame(frame, bg=NAVY)
    tk.Label(clone_box, text='Voice sample to clone', bg=NAVY, fg=BLUE).pack(anchor='w', pady=(8, 2))
    row = tk.Frame(clone_box, bg=NAVY); row.pack(anchor='w')
    tk.Entry(row, textvariable=sample, width=44, bg=DEEP, fg=WHITE, insertbackground=GOLD, state='readonly',
             readonlybackground=DEEP).pack(side='left')

    def add_sample():
        path = filedialog.askopenfilename(parent=frame.winfo_toplevel(), title='Choose a clean voice sample (10–20 seconds)',
                                          filetypes=[('Audio', '*.wav *.mp3 *.flac *.ogg *.m4a')])
        if not path:
            return
        VOICES.mkdir(parents=True, exist_ok=True)
        target = VOICES / Path(path).name
        if Path(path).resolve() != target.resolve():
            shutil.copyfile(path, target)
        sample.set(str(target))
        consent.set(False)   # a new voice needs a fresh confirmation
    app.button(row, 'Add voice…', add_sample).pack(side='left', padx=6)
    app.button(row, 'Clear', lambda: sample.set('')).pack(side='left')
    tk.Label(clone_box, text='Best results: 10–20 seconds of one person talking clearly, no music or other voices.\n'
                             'Leave it empty to use Chatterbox’s own default voice. Arabic and English both work.',
             bg=NAVY, fg=BLUE, justify='left').pack(anchor='w', pady=(4, 0))
    tk.Checkbutton(clone_box, text='This is my own voice, or I have permission from the person whose voice it is.',
                   variable=consent, bg=NAVY, fg=PINK, selectcolor=DEEP, activebackground=NAVY, activeforeground=PINK,
                   wraplength=520, justify='left').pack(anchor='w', pady=(6, 2))
    tk.Label(clone_box, text='Emotion (low = calm, high = dramatic)', bg=NAVY, fg=BLUE).pack(anchor='w', pady=(8, 0))
    tk.Scale(clone_box, from_=0.25, to=1.5, resolution=0.05, orient='horizontal', variable=emotion, bg=NAVY, fg=WHITE,
             troughcolor=DEEP, highlightthickness=0, length=260).pack(anchor='w')
    tk.Label(clone_box, text='Pacing (lower = slower, more deliberate)', bg=NAVY, fg=BLUE).pack(anchor='w', pady=(4, 0))
    tk.Scale(clone_box, from_=0.2, to=1.0, resolution=0.05, orient='horizontal', variable=pace, bg=NAVY, fg=WHITE,
             troughcolor=DEEP, highlightthickness=0, length=260).pack(anchor='w')
    tk.Label(clone_box, text='Run voice on', bg=NAVY, fg=BLUE).pack(anchor='w', pady=(6, 2))
    ttk.Combobox(clone_box, textvariable=device, values=['GPU (fast)', 'CPU (slow, saves VRAM)'], state='readonly', width=24).pack(anchor='w')
    installed = ENV_PY.is_file()
    tk.Label(clone_box, text=('✔ Voice cloning is installed.' if installed else
                              '⚠ Not installed yet: run setup-voice-clone.cmd in the Saber folder once (downloads about 3 GB).'),
             bg=NAVY, fg=GOLD if installed else PINK, justify='left', wraplength=520).pack(anchor='w', pady=(8, 0))

    # her voice through your microphone
    tk.Label(frame, text='Speak through my microphone', bg=NAVY, fg=GOLD).pack(anchor='w', pady=(16, 2))
    to_mic = tk.BooleanVar(value=s['tts_to_mic'])
    passthrough = tk.BooleanVar(value=s['tts_passthrough'])
    speakers = tk.BooleanVar(value=s['tts_speakers'])
    try:
        from .mic_bridge import devices
        inputs, outputs = devices()
    except Exception:
        inputs, outputs = {}, {}
    cable = tk.StringVar(value=s['tts_cable_device'] or next((l for l in outputs if 'cable input' in l.casefold()), ''))
    real_mic = tk.StringVar(value=s['tts_mic_device'] or next(iter(inputs), ''))
    check('Send Saber’s voice into a virtual mic (people in Discord calls hear her)', to_mic)
    mic_box = tk.Frame(frame, bg=NAVY)
    mic_box.pack(anchor='w', fill='x')
    tk.Label(mic_box, text='Virtual cable (send to)', bg=NAVY, fg=BLUE).pack(anchor='w', pady=(4, 2))
    ttk.Combobox(mic_box, textvariable=cable, values=list(outputs), state='readonly', width=58).pack(anchor='w')
    tk.Label(mic_box, text='Your real microphone (mixed in so they still hear you)', bg=NAVY, fg=BLUE).pack(anchor='w', pady=(6, 2))
    ttk.Combobox(mic_box, textvariable=real_mic, values=list(inputs), state='readonly', width=58).pack(anchor='w')
    tk.Checkbutton(mic_box, text='Mix my real mic in through Saber (friends hear you twice while you screen-share with sound)', variable=passthrough, bg=NAVY, fg=WHITE, selectcolor=DEEP,
                   activebackground=NAVY, activeforeground=WHITE).pack(anchor='w')

    def stream_safe():
        """Let Windows itself put your mic into the cable. Discord's screen-share sound records apps (Saber
        included), but not Windows' own 'Listen to this device', so your voice is no longer doubled."""
        passthrough.set(False)
        save()
        import subprocess
        try:
            subprocess.Popen(['control', 'mmsys.cpl,,1'])   # Sound > Recording tab
        except OSError:
            pass
        messagebox.showinfo('Stream-safe mic', 'Saber no longer mixes your mic in. Let Windows do it instead (one time):\n\n'
                            '1. In the Recording tab that just opened, double-click your microphone '
                            f'({real_mic.get() or "Microphone Array"}).\n'
                            '2. Open the "Listen" tab and tick "Listen to this device".\n'
                            '3. Under "Playback through this device" pick "CABLE Input (VB-Audio Virtual Cable)", then OK.\n\n'
                            'Discord stays on CABLE Output as its input. Your friends hear you once, even while you share your screen.\n\n'
                            'Saber\'s own voice: share a window (a game or app) instead of the whole screen, '
                            'or Discord\'s stream sound will include her too.', parent=frame.winfo_toplevel())
    tk.Button(mic_box, text='Fix: friends hear me twice when I screen-share (stream-safe mic)', command=stream_safe,
              bg=GOLD, fg=DEEP).pack(anchor='w', pady=(6, 0))
    tk.Checkbutton(mic_box, text='Also play her voice on my speakers', variable=speakers, bg=NAVY, fg=WHITE, selectcolor=DEEP,
                   activebackground=NAVY, activeforeground=WHITE).pack(anchor='w')
    has_cable = any('cable' in l.casefold() for l in outputs)
    tk.Label(mic_box, text=('Then in Discord: Settings → Voice & Video → Input device = "CABLE Output (VB-Audio Virtual Cable)".' if has_cable else
                            '⚠ Needs the free VB-CABLE driver: download it from vb-audio.com/Cable, run the installer as admin, restart the PC.\n'
                            'Then in Discord set Input device = "CABLE Output (VB-Audio Virtual Cable)".'),
             bg=NAVY, fg=BLUE if has_cable else PINK, justify='left', wraplength=540).pack(anchor='w', pady=(4, 0))

    def show(_=None):
        clone = engine.get().startswith('Clone')
        (clone_box if clone else win_box).pack(anchor='w', fill='x', after=engine_picker)
        (win_box if clone else clone_box).pack_forget()
    show()
    engine.trace_add('write', lambda *a: show())

    def save():
        s.update({'tts_on': on.get(), 'tts_speak_comments': comments.get(), 'tts_volume': round(loud.get(), 2),
                  'tts_language': 'ar' if spoken.get().startswith('\u0627\u0644\u0639') else 'en' if spoken.get() == 'English' else 'auto',
                  'tts_engine': 'clone' if engine.get().startswith('Clone') else 'windows',
                  'tts_windows_voice': winvoice.get(), 'tts_rate': rate.get(), 'tts_voice_file': sample.get(),
                  'tts_consent': consent.get(), 'tts_exaggeration': round(emotion.get(), 2), 'tts_cfg': round(pace.get(), 2),
                  'tts_device': 'cuda' if device.get().startswith('GPU') else 'cpu',
                  'tts_to_mic': to_mic.get(), 'tts_cable_device': cable.get(), 'tts_mic_device': real_mic.get(),
                  'tts_passthrough': passthrough.get(), 'tts_speakers': speakers.get()})
        voice = getattr(app, 'voice', None)
        if voice:
            app.root.after(100, voice.apply_bridge)
            if not s['tts_on'] or s['tts_engine'] != 'clone':
                threading.Thread(target=voice.quit_server, daemon=True).start()   # not needed: free its RAM

    def preview():
        save()
        if s['tts_engine'] == 'clone' and s['tts_voice_file'] and not s['tts_consent']:
            messagebox.showinfo('Voice', 'Tick the permission box first.', parent=frame.winfo_toplevel())
            return
        voice = getattr(app, 'voice', None)
        if voice:
            if voice.server and voice.server.poll() is None and s['tts_device'] != getattr(voice, 'server_device', s['tts_device']):
                voice.shutdown()
            voice.say('Saber, standing by. Tell me what you need, and it will be done.', force=True)
    app.button(frame, '▶  PREVIEW VOICE', preview, True).pack(anchor='w', pady=14)
    return save
