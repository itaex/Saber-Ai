"""Vibe mode: sound bars around the desktop pet that rise and fall with whatever your PC plays.

A background thread reads what the speakers play (Windows WASAPI loopback, the same way Tools -> RECORD PC does),
in memory only: nothing is recorded, saved or sent anywhere. From it the `Analyser` makes
  * `bars`: 28 frequency bands, 0..1, drawn as the bars,
  * `kind`: 'music', 'speech' or 'quiet', from how the sound behaves over the last 4 seconds
    (speech keeps stopping between words, glides in pitch and sits in 300-3400 Hz; music is continuous,
    holds notes, has bass, stereo spread and a regular beat),
  * `beats`: a counter that goes up on each kick/bass hit (music only).
Music draws the full red-and-bone spectrum and keeps her happy; speech and videos draw a thin bone voice line
and do not count as music. If loopback cannot open, the old volume meter still drives plain bars.
The thread never touches Tk. `BarPainter` draws the bars on the UI thread: in the desktop pet's `Bars` window and
inside the classic mini box (mini.py).
"""
import math
import threading
import time
from collections import deque

import numpy as np

BANDS = 28            # bars drawn around her
FPS = 30              # analysis frames per second


class Analyser:
    """Turns raw speaker audio into bar heights, a beat counter and a music-or-not verdict.

    Pure numpy, no Windows calls: `feed(stereo_float_block)` with blocks of any length; read `bars`,
    `level`, `beats`, `kind` ('music' / 'speech' / 'quiet') and `score` afterwards.
    """

    def __init__(self, rate):
        self.rate = rate
        self.hop = max(1, rate // FPS)
        self.size = 1 << int(round(math.log2(rate * 0.046)))        # ~46 ms window
        self.window = np.hanning(self.size).astype(np.float32)
        self.norm = 2.0 / self.window.sum()                          # a full-scale sine reads 1.0
        freqs = np.fft.rfftfreq(self.size, 1.0 / rate)
        top = min(15000.0, rate / 2 * 0.92)
        edges = np.geomspace(45.0, top, BANDS + 1)
        self.bins = [(int(np.searchsorted(freqs, lo)), max(int(np.searchsorted(freqs, lo)) + 1, int(np.searchsorted(freqs, hi))))
                     for lo, hi in zip(edges[:-1], edges[1:])]
        centres = np.sqrt(edges[:-1] * edges[1:])
        self.tilt = 3.0 * np.log2(np.maximum(centres, 1000.0) / 1000.0)   # +3 dB/octave above 1 kHz (music is darker up there)
        self.low = np.searchsorted(freqs, 150.0)
        self.mid_lo, self.mid_hi = np.searchsorted(freqs, 300.0), np.searchsorted(freqs, 3400.0)
        self.high = np.searchsorted(freqs, 5000.0)
        self.buffer = np.zeros((self.size, 2), np.float32)
        self.pending = 0
        self.bars = np.zeros(BANDS, np.float32)
        self.level = 0.0
        self.boost = 1.0
        self.peak_track = 0.3
        self.prev_spec = None
        self.prev_peaks = np.zeros(0, np.int64)
        self.tone_lo, self.tone_hi = None, None
        self.flux_avg = 0.0
        self.beats = 0
        self.last_beat_frame = -99
        self.frame = 0
        self.history = deque(maxlen=FPS * 4)                         # 4 s of features
        self.score = 0.0
        self.kind = 'quiet'
        self.kind_votes = 0.0

    # -------------------------------------------------------------------------------------------
    def feed(self, block):
        if block.ndim == 1:
            block = np.stack([block, block], 1)
        block = block[:, :2].astype(np.float32, copy=False)
        pos = 0
        while pos < len(block):
            take = min(self.hop - self.pending, len(block) - pos)
            chunk = block[pos:pos + take]
            self.buffer = np.roll(self.buffer, -take, axis=0)
            self.buffer[-take:] = chunk
            self.pending += take
            pos += take
            if self.pending >= self.hop:
                self.pending = 0
                self._analyse()

    def silence(self, seconds):
        """Windows sends nothing while nothing plays: let the bars fall and the verdict decay."""
        for _ in range(int(seconds * FPS)):
            self.buffer[:] = 0
            self._analyse()

    # -------------------------------------------------------------------------------------------
    def _analyse(self):
        self.frame += 1
        mid = (self.buffer[:, 0] + self.buffer[:, 1]) * 0.5
        side = (self.buffer[:, 0] - self.buffer[:, 1]) * 0.5
        rms = float(np.sqrt(np.mean(mid * mid)) + 1e-9)
        side_rms = float(np.sqrt(np.mean(side * side)))
        spec = np.abs(np.fft.rfft(mid * self.window)) * self.norm
        power = spec * spec
        total = float(power.sum()) + 1e-12

        # bars: band power in dBFS, mapped -66..-16 dB -> 0..1, with a gentle auto-gain for quiet sources
        band_db = np.array([10 * math.log10(float(power[a:b].mean()) + 1e-12) for a, b in self.bins]) + self.tilt
        raw = np.clip((band_db + 66.0) / 50.0, 0, 1)
        top = float(np.percentile(raw, 85))
        if rms > 0.003:
            self.peak_track = self.peak_track * 0.995 + top * 0.005
            self.boost = float(np.clip(0.62 / max(self.peak_track, 0.05), 1.0, 1.7))
        target = np.clip(raw * self.boost, 0, 1)
        fall = 0.82
        self.bars = np.where(target > self.bars, target, self.bars * fall + target * (1 - fall)).astype(np.float32)
        loud = min(1.0, max(0.0, (20 * math.log10(rms) + 60) / 50))
        self.level = max(loud, self.level * 0.85)

        # beats: spectral flux in the low end (kick / bass) well above its running mean
        logspec = np.log1p(spec[:self.mid_lo] * 200)
        flux = 0.0 if self.prev_spec is None else float(np.maximum(logspec - self.prev_spec, 0).sum())
        self.prev_spec = logspec
        self.flux_avg = self.flux_avg * 0.93 + flux * 0.07
        if self.kind == 'music' and flux > self.flux_avg * 1.6 + 0.5 and self.frame - self.last_beat_frame > FPS * 0.28:
            self.last_beat_frame = self.frame
            self.beats += 1

        # tonal persistence: strong spectral peaks that stay on the same pitch from frame to frame.
        # Held notes and chords do; speech glides (pitch and formants move every few milliseconds).
        if self.tone_lo is None:
            freqs = np.fft.rfftfreq(self.size, 1.0 / self.rate)
            self.tone_lo, self.tone_hi = int(np.searchsorted(freqs, 70.0)), int(np.searchsorted(freqs, 4000.0))
        seg = 20 * np.log10(spec[self.tone_lo:self.tone_hi] + 1e-9)
        floor = float(np.median(seg))
        is_peak = (seg[1:-1] > seg[:-2]) & (seg[1:-1] >= seg[2:]) & (seg[1:-1] > floor + 18) & (seg[1:-1] > -70)
        peaks = np.nonzero(is_peak)[0] + 1
        if len(peaks) and len(self.prev_peaks):
            near = np.abs(peaks[:, None] - self.prev_peaks[None, :]).min(axis=1) <= 0
            persist = float(near.mean())
        else:
            persist = 0.0
        self.prev_peaks = peaks

        # features for music-or-speech
        bass = float(power[1:self.low].sum()) / total
        voice_band = float(power[self.mid_lo:self.mid_hi].sum()) / total
        treble = float(power[self.high:].sum()) / total
        self.history.append((rms, side_rms / rms, bass, voice_band, treble, persist, flux))
        if self.frame % 6 == 0:
            self._classify()

    def _classify(self):
        h = np.array(self.history, np.float32)
        if len(h) < FPS * 2:
            return
        rms = h[:, 0]
        loud = rms > 0.004                               # about -48 dBFS
        if loud.mean() < 0.25:
            self._vote('quiet', 1.0)
            return
        on = h[loud]
        db = 20 * np.log10(rms + 1e-9)
        gaps = float((db < np.percentile(db, 90) - 20).mean())       # deep dips between words / phrases
        low_energy = float((rms < 0.5 * rms[loud].mean()).mean())
        width = float(np.median(on[:, 1]))
        bass = float(np.median(on[:, 2]))
        voice_band = float(np.median(on[:, 3]))
        treble = float(np.median(on[:, 4]))
        steady = 1.0 - float(np.std(db[loud]) / 12.0)
        persist = float(np.mean(on[:, 5]))
        onset = h[:, 6] - h[:, 6].mean()
        ac = np.correlate(onset, onset, 'full')[len(onset) - 1:]
        lags = slice(int(FPS * 0.3), int(FPS * 1.1))
        rhythm = float(ac[lags].max() / (ac[0] + 1e-9)) if ac[0] > 0 else 0.0

        score = 0.0
        score += 1.6 * (0.38 - low_energy) / 0.2          # music rarely drops below half its loudness
        score += 1.2 * (0.22 - gaps) / 0.15               # speech keeps stopping
        score += 1.0 * np.clip(width / 0.12, 0, 1.5)      # real stereo spread
        score += 1.0 * (bass - 0.10) / 0.12               # kick / bass under 150 Hz
        score += 0.8 * (0.70 - voice_band) / 0.2          # speech lives in 300-3400 Hz
        score += 0.6 * (treble - 0.01) / 0.03             # cymbals / air
        score += 0.6 * steady
        score += 2.0 * (persist - 0.35) / 0.2              # held notes
        score += 1.2 * (rhythm - 0.25) / 0.2               # a regular beat
        self.score = float(score)
        self.detail = dict(low_energy=round(low_energy, 2), gaps=round(gaps, 2), width=round(width, 3), bass=round(bass, 2),
                           voice=round(voice_band, 2), treble=round(treble, 3), steady=round(steady, 2), persist=round(persist, 2), rhythm=round(rhythm, 2))
        self._vote('music' if score > 2.5 else 'speech', min(1.0, abs(score - 2.5) / 2))

    def _vote(self, kind, weight):
        """Change the verdict only after ~1.5 s of agreeing evidence (no flicker between songs and talking)."""
        if kind == self.kind:
            self.kind_votes = 0.0
            return
        self.kind_votes += 0.25 + 0.75 * weight
        if self.kind_votes >= (2.0 if kind != 'quiet' else 3.0):
            self.kind, self.kind_votes = kind, 0.0


# =================================================================================================
# speaker capture (background thread)
# =================================================================================================
def _com_types():
    import ctypes as C
    from ctypes import POINTER, c_int, c_uint, c_ulong, c_ulonglong, c_longlong, c_ushort, c_void_p, c_float
    from comtypes import GUID, IUnknown, COMMETHOD, HRESULT

    class WAVEFORMATEX(C.Structure):
        _fields_ = [('wFormatTag', c_ushort), ('nChannels', c_ushort), ('nSamplesPerSec', c_ulong),
                    ('nAvgBytesPerSec', c_ulong), ('nBlockAlign', c_ushort), ('wBitsPerSample', c_ushort), ('cbSize', c_ushort)]

    class IAudioCaptureClient(IUnknown):
        _iid_ = GUID('{C8ADBD64-E71E-48A0-A4DE-185C395CD317}')
        _methods_ = [
            COMMETHOD([], HRESULT, 'GetBuffer', (['out'], POINTER(c_void_p), 'data'), (['out'], POINTER(c_uint), 'frames'),
                      (['out'], POINTER(c_ulong), 'flags'), (['out'], POINTER(c_ulonglong), 'position'),
                      (['out'], POINTER(c_ulonglong), 'qpc')),
            COMMETHOD([], HRESULT, 'ReleaseBuffer', (['in'], c_uint, 'frames')),
            COMMETHOD([], HRESULT, 'GetNextPacketSize', (['out'], POINTER(c_uint), 'frames')),
        ]

    class IAudioClient(IUnknown):
        _iid_ = GUID('{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}')
        _methods_ = [
            COMMETHOD([], HRESULT, 'Initialize', (['in'], c_int, 'mode'), (['in'], c_ulong, 'flags'), (['in'], c_longlong, 'duration'),
                      (['in'], c_longlong, 'period'), (['in'], POINTER(WAVEFORMATEX), 'format'), (['in'], POINTER(GUID), 'session')),
            COMMETHOD([], HRESULT, 'GetBufferSize', (['out'], POINTER(c_uint), 'frames')),
            COMMETHOD([], HRESULT, 'GetStreamLatency', (['out'], POINTER(c_longlong), 'latency')),
            COMMETHOD([], HRESULT, 'GetCurrentPadding', (['out'], POINTER(c_uint), 'padding')),
            COMMETHOD([], HRESULT, 'IsFormatSupported', (['in'], c_int, 'mode'), (['in'], POINTER(WAVEFORMATEX), 'format'),
                      (['out'], POINTER(POINTER(WAVEFORMATEX)), 'closest')),
            COMMETHOD([], HRESULT, 'GetMixFormat', (['out'], POINTER(POINTER(WAVEFORMATEX)), 'format')),
            COMMETHOD([], HRESULT, 'GetDevicePeriod', (['out'], POINTER(c_longlong), 'default'), (['out'], POINTER(c_longlong), 'minimum')),
            COMMETHOD([], HRESULT, 'Start'),
            COMMETHOD([], HRESULT, 'Stop'),
            COMMETHOD([], HRESULT, 'Reset'),
            COMMETHOD([], HRESULT, 'SetEventHandle', (['in'], c_void_p, 'handle')),
            COMMETHOD([], HRESULT, 'GetService', (['in'], POINTER(GUID), 'iid'), (['out'], POINTER(POINTER(IUnknown)), 'service')),
        ]

    class IAudioMeterInformation(IUnknown):
        _iid_ = GUID('{C02216F6-8C67-4B5B-9D00-D008E73E0064}')
        _methods_ = [COMMETHOD([], HRESULT, 'GetPeakValue', (['out'], POINTER(c_float), 'peak'))]

    class IMMDevice(IUnknown):
        _iid_ = GUID('{D666063F-1587-4E43-81F1-B948E807363F}')
        _methods_ = [COMMETHOD([], HRESULT, 'Activate', (['in'], POINTER(GUID), 'iid'), (['in'], c_uint, 'context'),
                               (['in'], c_void_p, 'params'), (['out'], POINTER(POINTER(IUnknown)), 'interface'))]

    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID('{A95664D2-9614-4F35-A746-DE8DB63617E6}')
        _methods_ = [
            COMMETHOD([], HRESULT, 'EnumAudioEndpoints', (['in'], c_int, 'flow'), (['in'], c_uint, 'mask'), (['out'], POINTER(c_void_p), 'devices')),
            COMMETHOD([], HRESULT, 'GetDefaultAudioEndpoint', (['in'], c_int, 'flow'), (['in'], c_int, 'role'),
                      (['out'], POINTER(POINTER(IMMDevice)), 'device')),
        ]
    return dict(WAVEFORMATEX=WAVEFORMATEX, IAudioCaptureClient=IAudioCaptureClient, IAudioClient=IAudioClient,
                IAudioMeterInformation=IAudioMeterInformation, IMMDevice=IMMDevice, IMMDeviceEnumerator=IMMDeviceEnumerator)


def _default_speakers(T):
    from comtypes import GUID, CoCreateInstance, CLSCTX_ALL
    enumerator = CoCreateInstance(GUID('{BCDE0395-E52F-467C-8E3D-C4579291692E}'), T['IMMDeviceEnumerator'], CLSCTX_ALL)
    return enumerator.GetDefaultAudioEndpoint(0, 1)               # render, multimedia (music / videos)


class _Loopback:
    """What the default speakers play, as float32 stereo blocks."""
    def __init__(self, T):
        import ctypes as C
        from comtypes import CLSCTX_ALL
        self.C = C
        device = _default_speakers(T)
        self.client = device.Activate(C.byref(T['IAudioClient']._iid_), CLSCTX_ALL, None).QueryInterface(T['IAudioClient'])
        fmt = self.client.GetMixFormat().contents
        self.channels, self.rate, self.bits, self.block = fmt.nChannels, fmt.nSamplesPerSec, fmt.wBitsPerSample, fmt.nBlockAlign
        self.is_float = fmt.wFormatTag == 3 or (fmt.wFormatTag == 0xFFFE and self.bits == 32)
        self.client.Initialize(0, 0x00020000, 2_000_000, 0, self.client.GetMixFormat(), None)   # shared, LOOPBACK, 200 ms
        self.capture = self.client.GetService(C.byref(T['IAudioCaptureClient']._iid_)).QueryInterface(T['IAudioCaptureClient'])
        self.client.Start()

    def read(self):
        """All waiting audio (may be empty: Windows sends nothing while nothing plays)."""
        C, parts = self.C, []
        waiting = self.capture.GetNextPacketSize()
        while waiting:
            data, frames, flags, _p, _q = self.capture.GetBuffer()
            if flags & 0x2 or not data:
                samples = np.zeros((frames, self.channels), np.float32)
            else:
                raw = C.string_at(data, frames * self.block)
                if self.is_float:
                    samples = np.frombuffer(raw, np.float32).reshape(-1, self.channels).copy()
                elif self.bits == 16:
                    samples = np.frombuffer(raw, np.int16).reshape(-1, self.channels).astype(np.float32) / 32768
                else:
                    samples = np.frombuffer(raw, np.int32).reshape(-1, self.channels).astype(np.float32) / 2147483648
            self.capture.ReleaseBuffer(frames)
            parts.append(samples[:, :2] if self.channels >= 2 else np.repeat(samples, 2, axis=1))
            waiting = self.capture.GetNextPacketSize()
        return np.concatenate(parts) if parts else None

    def close(self):
        try:
            self.client.Stop()
        except Exception:
            pass


class Vibe:
    """Owns the capture thread. Read-only from the UI: active, sound, kind, bars, level, beats, since."""
    def __init__(self, app):
        self.app = app
        self.active = False           # music is playing (she reacts, mood rewards)
        self.sound = False            # anything audible is playing (bars visible)
        self.kind = 'quiet'
        self.bars = np.zeros(BANDS, np.float32)
        self.level = 0.0
        self.beats = 0
        self.since = 0.0
        self.error = ''
        self.source = ''
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name='saber-vibe')
        self.thread.start()

    def _wanted(self):
        app = self.app
        if not app.settings.get('pet_vibe', True):
            return False
        mini = getattr(app, 'mini', None)
        pet = getattr(mini, 'pet', None)
        return bool(mini is not None and getattr(mini, 'visible', False) and getattr(pet, 'visible', True))

    def _publish(self, analyser):
        was = self.active
        self.kind = analyser.kind
        self.bars = analyser.bars.copy()
        self.level = analyser.level
        self.beats = analyser.beats
        self.sound = analyser.level > 0.06 or float(analyser.bars.max()) > 0.12
        gaming = getattr(getattr(self.app, 'chest', None), 'on', False)
        self.active = self.kind == 'music' and not gaming       # bars still show while gaming; no music mood rewards
        if self.active and not was:
            self.since = time.monotonic()

    def _crumb(self, *parts):
        try:
            from .ui import crumb
            crumb(*parts)
        except Exception:
            pass

    def _idle(self):
        self.active = self.sound = False
        self.kind, self.level = 'quiet', 0.0
        self.bars = np.zeros(BANDS, np.float32)

    def _run(self):
        try:
            import comtypes
            comtypes.CoInitialize()
            T = _com_types()
        except Exception as error:
            self.error = f'vibe off: {error}'
            return
        failures = 0
        while not self.stop.is_set():
            if not self._wanted():
                self._idle()
                time.sleep(0.6)
                continue
            try:
                self._loopback(T)
                failures = 0
            except Exception as error:
                failures += 1
                self.error = 'loopback: ' + str(error)[:180]
                self._crumb('vibe loopback failed', self.error)
                try:
                    self._meter_only(T, seconds=20)
                except Exception as error2:
                    self.error += ' | meter: ' + str(error2)[:120]
                    self._idle()
                    time.sleep(min(30, 2 * failures))

    def _own_voice(self):
        voice = getattr(self.app, 'voice', None)
        return voice is not None and getattr(voice, 'playing', False)

    def _loopback(self, T):
        """Runs until vibe is not wanted, the device changes, or 20 s of silence (then re-opens: follows a new default device)."""
        stream = _Loopback(T)
        self.source = f'loopback {stream.rate} Hz'
        self._crumb('vibe listening', self.source)
        analyser = Analyser(stream.rate)
        last_data = self._opened = time.monotonic()
        try:
            while not self.stop.is_set() and self._wanted():
                time.sleep(1 / 60)
                block = stream.read()
                now = time.monotonic()
                if block is not None and len(block):
                    if self._own_voice():
                        block = np.zeros_like(block)               # her own voice is not music
                    analyser.feed(block)
                    last_data = now
                elif now - last_data > 0.05:
                    analyser.silence(now - last_data)
                    last_data = now
                    if analyser.kind == 'quiet' and float(analyser.bars.max()) < 0.01 and now - self._opened > 20:
                        break                                       # quiet for a while: re-open on the current default device
                self._publish(analyser)
        finally:
            stream.close()

    def _meter_only(self, T, seconds):
        """Fallback: Windows' peak meter. No spectrum, so the bars are shaped by loudness and it never counts as music."""
        import ctypes as C
        from comtypes import CLSCTX_ALL
        meter = _default_speakers(T).Activate(C.byref(T['IAudioMeterInformation']._iid_), CLSCTX_ALL, None)
        meter = meter.QueryInterface(T['IAudioMeterInformation'])
        self.source = 'volume meter'
        shape = 0.55 + 0.45 * np.sin(np.linspace(0.2, 2.9, BANDS))
        end = time.monotonic() + seconds
        while not self.stop.is_set() and self._wanted() and time.monotonic() < end:
            peak = 0.0 if self._own_voice() else float(meter.GetPeakValue())
            self.level = max(peak, self.level * 0.85)
            jitter = np.random.default_rng().uniform(0.75, 1.0, BANDS)
            self.bars = np.maximum(self.bars * 0.82, np.clip(shape * jitter * self.level * 1.4, 0, 1)).astype(np.float32)
            self.sound, self.active, self.kind = self.level > 0.04, False, 'speech' if self.level > 0.04 else 'quiet'
            time.sleep(1 / 30)


# =================================================================================================
# the bars (UI thread only)
# =================================================================================================
class BarPainter:
    """Draws the sound bars into any Tk canvas, inside the box (x, y, w, h). Items are made once, then only moved.

    music  -> full spectrum, bone bars with red tips and falling peak caps; the base line flashes on each beat
              (bass at the two edges, highs in the middle)
    speech -> a thin bone voice line, mirrored around a centre line (no dancing for talk)
    """
    BONE, RED, ASH, WHITE = '#f2ede4', '#ff2a3c', '#8b8792', '#ffffff'

    def __init__(self, canvas, tag='soundbars'):
        self.c, self.tag = canvas, tag
        self.box = None
        self.items = []
        self.alpha = 0.0
        self.shown_bars = np.zeros(BANDS, np.float32)
        self.caps = np.zeros(BANDS, np.float32)
        self.cap_speed = np.zeros(BANDS, np.float32)
        self.seen_beats = 0
        self.flash = 0.0
        self.mode = None
        self.visible = True

    def _build(self, box):
        self.box = box
        self.c.delete(self.tag)
        self.items = []
        for _ in range(BANDS):
            body = self.c.create_rectangle(0, 0, 0, 0, fill=self.BONE, outline='', tags=self.tag)
            tip = self.c.create_rectangle(0, 0, 0, 0, fill=self.RED, outline='', tags=self.tag)
            cap = self.c.create_rectangle(0, 0, 0, 0, fill=self.RED, outline='', tags=self.tag)
            low = self.c.create_rectangle(0, 0, 0, 0, fill=self.BONE, outline='', tags=self.tag)
            self.items.append((body, tip, cap, low))
        self.base = self.c.create_line(0, 0, 1, 1, fill=self.RED, width=2, tags=self.tag)
        self.mode = None

    def set_visible(self, on):
        if on != self.visible:
            self.visible = on
            self.c.itemconfigure(self.tag, state='normal' if on else 'hidden')
            if on:
                self.mode = None            # re-apply per-mode visibility

    def paint(self, vibe, box):
        """Advance one frame. Returns False when there is nothing to show (fully faded out)."""
        want = vibe is not None and vibe.sound
        self.alpha = min(1.0, self.alpha + 0.12) if want else max(0.0, self.alpha - 0.05)
        if self.alpha <= 0.0:
            self.shown_bars[:] = 0
            self.caps[:] = 0
            if self.items:
                self.set_visible(False)
            return False
        box = tuple(int(v) for v in box)
        if box != self.box:
            self._build(box)
        self.set_visible(True)
        bx, by, w, h = box
        target = vibe.bars if want else np.zeros(BANDS, np.float32)
        self.shown_bars += (target - self.shown_bars) * np.where(target > self.shown_bars, 0.65, 0.25)
        music = vibe is not None and vibe.kind == 'music'
        mode = 'music' if music else 'speech'
        beats = vibe.beats if vibe is not None else 0
        if beats != self.seen_beats:
            self.seen_beats = beats
            self.flash = 1.0
        self.flash *= 0.85
        gap = w / BANDS
        thick = max(2.0, gap * (0.62 if music else 0.34))
        c = self.c
        if mode != self.mode:
            self.mode = mode
            for body, tip, cap, low in self.items:
                c.itemconfigure(tip, state='normal' if music else 'hidden')
                c.itemconfigure(cap, state='normal' if music else 'hidden')
                c.itemconfigure(low, state='hidden' if music else 'normal')
        floor = by + h - 4
        mid = by + h * 0.70
        for i, (body, tip, cap, low) in enumerate(self.items):
            order = 2 * i if i < BANDS // 2 else 2 * (BANDS - 1 - i) + 1
            v = float(self.shown_bars[max(0, min(BANDS - 1, order))]) * self.alpha
            cx = bx + gap * (i + 0.5)
            x0, x1 = cx - thick / 2, cx + thick / 2
            if music:
                top = floor - v * (h - 10)
                c.coords(body, x0, top, x1, floor)
                c.coords(tip, x0, top, x1, min(floor, top + max(2, v * 9)))
                if v > self.caps[i]:
                    self.caps[i], self.cap_speed[i] = v, 0.0
                else:
                    self.cap_speed[i] += 0.0025
                    self.caps[i] = max(0.0, self.caps[i] - self.cap_speed[i])
                cap_y = floor - self.caps[i] * (h - 10) - 5
                c.coords(cap, x0, cap_y, x1, cap_y + 3)
            else:
                half = v * h * 0.30
                c.coords(body, x0, mid - half - 1, x1, mid)
                c.coords(low, x0, mid, x1, mid + half * 0.55 + 1)
        base_y = by + h - 2 if music else mid
        c.coords(self.base, bx + gap * 0.3, base_y, bx + w - gap * 0.3, base_y)
        c.itemconfigure(self.base, fill=self.WHITE if self.flash > 0.5 else (self.RED if music else self.ASH),
                        width=3 if self.flash > 0.5 else (2 if music else 1))
        return True


class Bars:
    """The desktop pet's bars: a click-through window behind her feet, 1.9x her width."""
    KEY = '#010203'

    def __init__(self, root):
        import tkinter as tk
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes('-topmost', True)
        self.win.attributes('-transparentcolor', self.KEY)
        self.win.configure(bg=self.KEY)
        self.canvas = tk.Canvas(self.win, bg=self.KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill='both', expand=True)
        self.painter = BarPainter(self.canvas)
        self.size = (0, 0)
        self.shown = False
        self.win.after(30, self._click_through)

    def _click_through(self):
        try:
            import ctypes
            u = ctypes.windll.user32
            hwnd = u.GetParent(self.win.winfo_id()) or self.win.winfo_id()
            u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x80000 | 0x20 | 0x08000000 | 0x80)
        except Exception:
            pass

    def hide(self):
        if self.shown:
            self.shown = False
            self.win.withdraw()
        self.painter.alpha = 0.0

    def step(self, vibe, pet_x, pet_y, pet_w, pet_h, pet_window, now):
        """Called every pet frame (~60 fps)."""
        w, h = int(pet_w * 1.9), int(pet_h * 0.62)
        if (w, h) != self.size:
            self.size = (w, h)
            self.canvas.configure(width=w, height=h)
        if not self.painter.paint(vibe, (0, 0, w, h)):
            self.hide()
            return
        x = int(pet_x + pet_w / 2 - w / 2)
        y = int(pet_y + pet_h - h + pet_h * 0.04)
        self.win.geometry(f'{w}x{h}+{x}+{y}')
        if not self.shown:
            self.shown = True
            self.win.deiconify()
            try:
                pet_window.lift()                       # she stands in front of her bars
            except Exception:
                pass
