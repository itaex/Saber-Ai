"""Validated keyboard chords and microphone format selection."""
def key_codes(chord):
    names={'CTRL':17,'CONTROL':17,'ALT':18,'SHIFT':16,'WIN':91,
           'ENTER':13,'RETURN':13,'TAB':9,'ESC':27,'ESCAPE':27,'SPACE':32,
           'BACKSPACE':8,'DELETE':46,'INSERT':45,'HOME':36,'END':35,
           'PAGEUP':33,'PAGEDOWN':34,'LEFT':37,'UP':38,'RIGHT':39,'DOWN':40}
    names.update({chr(k):k for k in range(65,91)})
    names.update({str(k):48+k for k in range(10)})
    names.update({f'F{k}':111+k for k in range(1,25)})
    parts=chord.upper().replace(' ','').split('+')
    if not 1<=len(parts)<=4 or any(p not in names for p in parts):
        raise ValueError('Use a key or chord such as CTRL+L, CTRL+SHIFT+T, ALT+F4, WIN+E, or F5.')
    codes=[names[p] for p in parts]
    if len(set(codes))!=len(codes) or any(k not in (16,17,18,91) for k in codes[:-1]):
        raise ValueError('A chord must contain modifiers followed by one key.')
    return codes


def microphone_options(sd, requested, source='microphone'):
    devices=sd.query_devices()
    def desktop_input(info):
        name=info.get('name','').lower()
        return any(word in name for word in ('stereo mix','what u hear','loopback','wave out','cable output','voicemeeter output','monitor of'))
    if source not in ('microphone','desktop'):raise ValueError('Unknown audio source.')
    if requested is not None:
        candidates=[requested]
    elif source=='desktop':
        candidates=[i for i,info in enumerate(devices) if desktop_input(info)]
    else:
        candidates=[sd.default.device[0]]
    for index in candidates:
        if not isinstance(index,int) or not 0<=index<len(devices):continue
        info=devices[index]
        if info['max_input_channels']<1:
            continue
        if desktop_input(info)!=(source=='desktop'):continue
        for rate in dict.fromkeys((16000,int(info['default_samplerate']))):
            for channels in dict.fromkeys((1,min(2,info['max_input_channels']))):
                try:
                    sd.check_input_settings(device=index,samplerate=rate,channels=channels,dtype='float32')
                    return dict(device=index,samplerate=rate,channels=channels,dtype='float32',blocksize=rate//10)
                except Exception:
                    pass
    raise RuntimeError('No usable '+source+' input selected. Choose the correct device in Settings → Microphone. No fallback to another source was attempted. Desktop and Both modes need a Windows Stereo Mix or loopback input.')


def audio_16k(audio, rate):
    import numpy as np
    if rate==16000:
        return audio
    return np.interp(np.arange(round(len(audio)*16000/rate))*rate/16000,
                     np.arange(len(audio)),audio).astype(np.float32)


class AudioSource:
    """Mono 16 kHz audio chunks from the microphone, the desktop (loopback), or both mixed."""
    RATE = 16000
    BLOCK = 1600  # 0.1 s

    def __init__(self, sd, requested, source='microphone'):
        if source not in ('microphone', 'desktop', 'both'):
            raise ValueError('Unknown audio source.')
        self.sd = sd
        self.source = source
        if source == 'both':
            self.parts = [microphone_options(sd, requested, 'microphone'), microphone_options(sd, None, 'desktop')]
        else:
            self.parts = [microphone_options(sd, requested, source)]
        self.streams = []
        self.samplerate = self.RATE
        self.blocksize = self.BLOCK

    def __enter__(self):
        import queue
        self.queues = []
        for options in self.parts:
            q = queue.Queue(maxsize=400)
            def callback(data, frames, timing, status, q=q, options=options):
                try:
                    q.put_nowait(audio_16k(data.mean(axis=1).astype('float32'), options['samplerate']))
                except queue.Full:
                    pass
            stream = self._open(options, callback)
            self.streams.append(stream)
            self.queues.append(q)
        self.buffers = [[] for _ in self.queues]
        return self

    def _open(self, options, callback):
        """Open the device; if its driver (often WDM-KS) refuses, retry the same device through
        WASAPI, MME or DirectSound, then the Windows default input."""
        errors = []
        for candidate in [options] + self._alternatives(options):
            try:
                stream = self.sd.InputStream(**candidate, callback=callback)
                stream.start()
                options.update(candidate)
                return stream
            except Exception as error:
                errors.append(str(error)[:120])
        raise RuntimeError('Could not open the audio input. Pick another entry for the same microphone in '
                           'Settings → Microphone (MME or WASAPI versions work best). Details: ' + errors[0])

    def _alternatives(self, options):
        sd = self.sd
        devices = sd.query_devices()
        apis = sd.query_hostapis()
        try:
            name = devices[options['device']]['name'].lower()
        except Exception:
            name = ''
        key = name.split('(')[0].strip()[:24]
        preference = {'windows wasapi': 0, 'mme': 1, 'windows directsound': 2}
        found = []
        for index, info in enumerate(devices):
            if index == options['device'] or info['max_input_channels'] < 1:
                continue
            api = apis[info['hostapi']]['name'].lower()
            if api not in preference or (key and key not in info['name'].lower()[:len(key) + 8]):
                continue
            found.append((preference[api], index, info))
        if self.source != 'desktop':
            try:
                default = sd.default.device[0]
                if isinstance(default, int) and default >= 0 and default != options['device']:
                    found.append((9, default, devices[default]))
            except Exception:
                pass
        result = []
        for _, index, info in sorted(found, key=lambda x: x[0]):
            for rate in dict.fromkeys((16000, int(info['default_samplerate']))):
                for channels in dict.fromkeys((1, min(2, info['max_input_channels']))):
                    try:
                        sd.check_input_settings(device=index, samplerate=rate, channels=channels, dtype='float32')
                        result.append(dict(device=index, samplerate=rate, channels=channels, dtype='float32', blocksize=rate // 10))
                        break
                    except Exception:
                        continue
                else:
                    continue
                break
        return result

    def __exit__(self, *exc):
        for stream in self.streams:
            try:
                stream.stop(); stream.close()
            except Exception:
                pass
        self.streams = []
        return False

    def _take(self, index, need, block):
        import numpy as np, queue
        buffer = self.buffers[index]
        have = sum(len(b) for b in buffer)
        while have < need:
            try:
                chunk = self.queues[index].get(timeout=5 if block else 0.02)
            except queue.Empty:
                if block:
                    raise RuntimeError('No audio arrived from the selected input. Check Settings → Microphone.')
                break
            buffer.append(chunk); have += len(chunk)
        data = np.concatenate(buffer) if buffer else np.zeros(0, dtype='float32')
        out, rest = data[:need], data[need:]
        self.buffers[index] = [rest] if len(rest) else []
        if len(out) < need:
            out = np.pad(out, (0, need - len(out)))
        return out

    def drain(self):
        """Drop audio that piled up while the model was busy."""
        import queue
        for q in self.queues:
            while True:
                try:q.get_nowait()
                except queue.Empty:break
        self.buffers=[[] for _ in self.queues]

    def read(self):
        """One 0.1 s mono chunk at 16 kHz. The microphone sets the pace; desktop audio is mixed in."""
        import numpy as np
        mixed = self._take(0, self.BLOCK, True)
        for index in range(1, len(self.queues)):
            mixed = mixed + self._take(index, self.BLOCK, False)
        return np.clip(mixed, -1.0, 1.0).astype('float32')
