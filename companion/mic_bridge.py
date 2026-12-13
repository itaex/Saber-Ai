"""Mic bridge: Saber's voice through your microphone.

Windows apps cannot share a real microphone with extra audio, so this uses a free virtual cable
(VB-Audio "CABLE Input"/"CABLE Output"). Saber keeps writing your real mic into CABLE Input and mixes
her spoken replies on top. In Discord (or any app) pick "CABLE Output" as the microphone: people hear
you and Saber together.
"""
import collections
import threading
import wave

import numpy as np

RATE = 48000


def devices():
    """(inputs, outputs) as {label: index}; outputs list the virtual cable first."""
    import sounddevice as sd
    inputs, outputs = {}, {}
    for index, info in enumerate(sd.query_devices()):
        api = sd.query_hostapis(info['hostapi'])['name']
        if 'WDM-KS' in api:
            continue   # kernel-streaming duplicates fail to open in shared mode
        label = f'{index}: {info["name"]} ({api})'
        if info['max_input_channels'] > 0:
            inputs[label] = index
        if info['max_output_channels'] > 0:
            outputs[label] = index
    outputs = dict(sorted(outputs.items(), key=lambda kv: 'cable input' not in kv[0].casefold()))
    return inputs, outputs


def find_cable():
    _, outputs = devices()
    return next((index for label, index in outputs.items() if 'cable input' in label.casefold()), None)


def load_wav(path, rate=RATE):
    """WAV file -> float32 mono at `rate`."""
    with wave.open(str(path), 'rb') as file:
        channels, width, source_rate = file.getnchannels(), file.getsampwidth(), file.getframerate()
        raw = file.readframes(file.getnframes())
    kind = {1: np.uint8, 2: np.int16, 4: np.int32}[width]
    audio = np.frombuffer(raw, dtype=kind).astype(np.float32)
    audio = (audio - 128) / 128 if width == 1 else audio / float(np.iinfo(kind).max)
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    if source_rate != rate and len(audio):
        positions = np.linspace(0, len(audio) - 1, int(len(audio) * rate / source_rate))
        audio = np.interp(positions, np.arange(len(audio)), audio).astype(np.float32)
    return audio


class MicBridge:
    def __init__(self):
        self.streams = []
        self.voice = collections.deque()      # chunks of Saber's speech waiting to be mixed in
        self.mic = collections.deque(maxlen=64)
        self.lock = threading.Lock()
        self.gain_voice, self.gain_mic = 1.0, 1.0
        self.error = None
        self.mic_rate = RATE
        self.peak_mic = self.peak_voice = 0.0

    def running(self):
        return bool(self.streams)

    def start(self, cable, mic=None, passthrough=True, voice_gain=1.0):
        import sounddevice as sd
        self.stop()
        self.gain_voice = float(voice_gain)
        self.passthrough = passthrough and mic is not None
        try:
            out = sd.OutputStream(device=cable, samplerate=RATE, channels=1, dtype='float32', blocksize=960,
                                  latency='low', callback=self._play)
            self.streams.append(out)
            if self.passthrough:
                try:
                    inp = sd.InputStream(device=mic, samplerate=RATE, channels=1, dtype='float32', blocksize=960,
                                         latency='low', callback=self._listen)
                except Exception:
                    # this mic only runs at its own rate (often 44.1 kHz): record at that and convert
                    self.mic_rate = int(sd.query_devices(mic)['default_samplerate'])
                    inp = sd.InputStream(device=mic, samplerate=self.mic_rate, channels=1, dtype='float32',
                                         blocksize=int(self.mic_rate / 50), latency='low', callback=self._listen)
                self.streams.append(inp)
            for stream in self.streams:
                stream.start()
            self.error = None
        except Exception as error:
            self.stop()
            self.error = str(error)
            raise RuntimeError('Could not open the audio devices: ' + str(error)[:160])

    def stop(self):
        for stream in self.streams:
            try:
                stream.stop(); stream.close()
            except Exception:
                pass
        self.streams = []
        with self.lock:
            self.voice.clear(); self.mic.clear()

    def say(self, path):
        audio = load_wav(path)
        with self.lock:
            self.voice.append(audio)

    def silence(self):
        with self.lock:
            self.voice.clear()

    def _listen(self, data, frames, time_info, status):
        block = data[:, 0].copy()
        if self.mic_rate != RATE and len(block):
            positions = np.linspace(0, len(block) - 1, int(len(block) * RATE / self.mic_rate))
            block = np.interp(positions, np.arange(len(block)), block).astype(np.float32)
        self.peak_mic = max(self.peak_mic, float(np.abs(block).max()) if len(block) else 0.0)
        self.mic.append(block)

    def _play(self, out, frames, time_info, status):
        mix = np.zeros(frames, dtype=np.float32)
        if self.passthrough and self.mic:
            # keep latency low: if the mic runs ahead, drop old blocks
            while len(self.mic) > 4:
                self.mic.popleft()
            block = self.mic.popleft()
            n = min(frames, len(block))
            mix[:n] += block[:n] * self.gain_mic
        with self.lock:
            filled = 0
            while filled < frames and self.voice:
                chunk = self.voice[0]
                take = min(frames - filled, len(chunk))
                mix[filled:filled + take] += chunk[:take] * self.gain_voice
                if take == len(chunk):
                    self.voice.popleft()
                else:
                    self.voice[0] = chunk[take:]
                filled += take
        out[:, 0] = np.clip(mix, -1.0, 1.0)
        self.peak_voice = max(self.peak_voice, float(np.abs(mix).max()))
