"""Saber's Tools: video downloader (YouTube / TikTok up to 4K), MP4 -> MP3, MP3 merger, desktop-audio recorder,
TikTok-ready export and a (non-AI) video enhancer.

Audio work uses PyAV (FFmpeg, shipped in python_vendor) with its MP3 encoder (libmp3lame). Downloads use the
official yt-dlp release, kept as python_vendor/yt-dlp.zip (pure Python, so nothing extra to install); video and
sound are joined with PyAV, so FFmpeg isn't needed either. Recording uses Windows' own WASAPI loopback via comtypes.
"""
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

BG, CARD, EDGE = '#0b0b0f', '#15151c', '#f2ede4'
GOLD, BLUE, CRIMSON, WHITE, MUTED = '#ff2a3c', '#f2ede4', '#ff2a3c', '#f2ede4', '#8b8792'
MEDIA = [('Video or audio', '*.mp4 *.mov *.mkv *.webm *.avi *.m4a *.mp3 *.wav *.flac *.ogg *.aac *.wma'), ('All files', '*.*')]
AUDIO = [('Audio', '*.mp3 *.m4a *.wav *.flac *.ogg *.aac *.wma *.mp4'), ('All files', '*.*')]


def transcode(inputs, output, bitrate=192, progress=None, cancel=None):
    """Decode the audio of every input in order and write one MP3 (44.1 kHz stereo)."""
    import av
    total = 0.0
    for path in inputs:
        try:
            with av.open(str(path)) as probe:
                total += float(probe.duration or 0) / av.time_base
        except Exception:
            pass
    done = 0.0
    out = av.open(str(output), 'w', format='mp3')
    try:
        stream = out.add_stream('libmp3lame', rate=44100)
        ctx = stream.codec_context
        for attribute, value in (('layout', 'stereo'), ('bit_rate', int(bitrate) * 1000)):
            try:
                setattr(ctx, attribute, value)
            except Exception:
                pass
        sample_format = ctx.format.name if getattr(ctx, 'format', None) else 's16p'
        resampler = av.AudioResampler(format=sample_format, layout='stereo', rate=44100)
        fifo = av.AudioFifo()
        frame_size = ctx.frame_size or 1152

        def encode(frame):
            for packet in stream.encode(frame):
                out.mux(packet)

        def drain(final=False):
            while fifo.samples >= frame_size or (final and fifo.samples):
                chunk = fifo.read(min(frame_size, fifo.samples) if final else frame_size)
                if chunk is None:
                    break
                chunk.pts = None
                encode(chunk)

        for path in inputs:
            with av.open(str(path)) as source:
                audio = next((s for s in source.streams if s.type == 'audio'), None)
                if audio is None:
                    raise ValueError(f'{Path(path).name} has no audio track.')
                for frame in source.decode(audio):
                    if cancel is not None and cancel.is_set():
                        raise RuntimeError('Cancelled.')
                    frame.pts = None
                    for converted in resampler.resample(frame):
                        converted.pts = None
                        fifo.write(converted)
                    drain()
                    if progress and total:
                        seconds = float(frame.time or 0) if frame.time is not None else 0.0
                        progress(min(0.999, (done + seconds) / total))
            try:
                with av.open(str(path)) as probe:
                    done += float(probe.duration or 0) / av.time_base
            except Exception:
                pass
        for converted in resampler.resample(None):
            converted.pts = None
            fifo.write(converted)
        drain(final=True)
        encode(None)
    except Exception:
        out.close()
        try:
            os.remove(output)
        except OSError:
            pass
        raise
    out.close()
    if progress:
        progress(1.0)


# ======================================================================================
# Video downloader (YouTube, TikTok and the other sites yt-dlp supports)
# ======================================================================================
ROOT = Path(__file__).resolve().parents[1]
YTDLP_ZIP = ROOT / 'python_vendor' / 'yt-dlp.zip'      # the official yt-dlp release (pure Python, includes yt-dlp-ejs)


def ytdlp():
    if str(YTDLP_ZIP) not in sys.path:
        sys.path.insert(0, str(YTDLP_ZIP))
    import yt_dlp
    return yt_dlp


YTDLP_URL = 'https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp'   # official release (zipapp)


def fetch_ytdlp(progress=None):
    """Download the official yt-dlp release into python_vendor (only when you press the button)."""
    import urllib.request
    import zipfile
    YTDLP_ZIP.parent.mkdir(parents=True, exist_ok=True)
    part = YTDLP_ZIP.with_suffix('.part')
    request = urllib.request.Request(YTDLP_URL, headers={'User-Agent': 'Saber-Companion'})
    with urllib.request.urlopen(request, timeout=60) as response, open(part, 'wb') as out:
        total = int(response.headers.get('Content-Length') or 0)
        done = 0
        while True:
            chunk = response.read(65536)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
    with zipfile.ZipFile(part) as archive:            # sanity check: it must be the yt-dlp package
        if 'yt_dlp/__init__.py' not in archive.namelist():
            part.unlink(missing_ok=True)
            raise RuntimeError('The download was not the yt-dlp package.')
    part.replace(YTDLP_ZIP)
    return YTDLP_ZIP


def js_runtime():
    """Deno (or Node) lets yt-dlp unlock YouTube's full quality list. Returns yt-dlp's js_runtimes option or None."""
    import shutil
    local = Path(os.environ.get('LOCALAPPDATA', ''))
    candidates = [('deno', shutil.which('deno')), ('deno', str(Path.home() / '.deno/bin/deno.exe')),
                  ('deno', str(local / 'Microsoft/WinGet/Links/deno.exe')), ('node', shutil.which('node')),
                  ('node', str(Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'nodejs/node.exe'))]
    packages = local / 'Microsoft/WinGet/Packages'
    if packages.is_dir():
        candidates += [('deno', str(p)) for p in packages.glob('DenoLand.Deno*/deno.exe')]
    for name, path in candidates:
        if path and Path(path).is_file():
            return {name: {'path': path}}
    return None


def platform_of(url):
    url = url.lower()
    if 'youtu' in url:
        return 'YouTube'
    if 'tiktok' in url:
        return 'TikTok'
    if 'instagram' in url:
        return 'Instagram'
    if 'twitter.com' in url or 'x.com' in url:
        return 'X / Twitter'
    return 'video site' if url.startswith('http') else ''


def safe_name(text):
    import re
    text = re.sub(r'[\\/:*?"<>|\r\n\t]+', ' ', text or 'video').strip().strip('.')
    return (text or 'video')[:120]


def unique(path):
    path = Path(path)
    n = 2
    while path.exists():
        path = path.with_name(f'{path.stem.rsplit(" (", 1)[0]} ({n}){path.suffix}')
        n += 1
    return path


def _first(streams, kind):
    """First stream of a kind, or None (PyAV gives tuples, so [0] on an empty one is 'tuple index out of range')."""
    found = getattr(streams, kind, ())
    return found[0] if len(found) else None


def remux(video, audio, output):
    """Put a video-only and an audio-only download into one file (stream copy, no quality loss)."""
    import av
    vin, ain = av.open(str(video)), av.open(str(audio))
    try:
        # Take the picture from whichever part has one, and the sound likewise. Sites sometimes hand back a part
        # that is not what its format said (a muxed file, or the streams in the other part).
        vs = _first(vin.streams, 'video') or _first(ain.streams, 'video')
        aus = _first(ain.streams, 'audio') or _first(vin.streams, 'audio')
        if vs is None:
            found = ', '.join(f'{s.type}:{getattr(s.codec_context, "name", "?")}' for s in vin.streams) or 'no streams'
            raise RuntimeError(f'The downloaded video has no picture in it ({Path(video).name}, '
                               f'{Path(video).stat().st_size / 1e6:.1f} MB, {vin.format.name}: {found}).')
        out = av.open(str(output), 'w')
        try:
            pairs = [(vs, out.add_stream_from_template(vs))]
            if aus is not None:
                pairs.append((aus, out.add_stream_from_template(aus)))
            owner = lambda s: vin if s in vin.streams else ain
            sources = [(owner(s).demux(s), o, s.time_base) for s, o in pairs]

            def next_packet(source):
                for packet in source[0]:
                    if packet.dts is not None:
                        return packet
                return None
            heads = [next_packet(s) for s in sources]
            while any(h is not None for h in heads):     # interleave by time so nothing piles up in memory
                index = min((i for i, h in enumerate(heads) if h is not None),
                            key=lambda i: float(heads[i].dts * sources[i][2]))
                packet = heads[index]
                packet.stream = sources[index][1]
                out.mux(packet)
                heads[index] = next_packet(sources[index])
        finally:
            out.close()
        return aus is not None
    finally:
        vin.close()
        ain.close()


def download_video(url, quality, editor, folder, progress, cancel, note):
    """Download one video. quality: 'best' (highest the site offers), a max height like 1080, or 'mp3'."""
    yd = ytdlp()
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / '.saber-parts'
    temp.mkdir(exist_ok=True)
    for stale in list(temp.glob('video.*')) + list(temp.glob('audio.*')):   # leftovers from a failed run would be
        try:                                                                  # reused as 'already downloaded'
            stale.unlink()
        except OSError:
            pass
    runtime = js_runtime()
    phase = {'from': 0.0, 'span': 1.0}

    def hook(d):
        if cancel.is_set():
            raise yd.utils.DownloadCancelled('Stopped.')
        if d.get('status') == 'downloading':
            total = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
            done = d.get('downloaded_bytes') or 0
            speed = d.get('speed') or 0
            if total:
                progress(phase['from'] + phase['span'] * min(1.0, done / total),
                         f'{done / 1e6:.1f} / {total / 1e6:.1f} MB · {speed / 1e6:.1f} MB/s' if speed else f'{done / 1e6:.1f} MB')

    base = {'quiet': True, 'no_warnings': True, 'noprogress': True, 'noplaylist': True, 'progress_hooks': [hook],
            'retries': 10, 'fragment_retries': 10, 'concurrent_fragment_downloads': 8,
            'http_chunk_size': 10 * 1024 * 1024}     # YouTube throttles one long request to ~0.1 MB/s; 10 MB pieces dodge it
    if runtime:
        base['js_runtimes'] = runtime
    note('Reading the video page…')
    with yd.YoutubeDL(base) as y:
        info = y.extract_info(url, download=False)
    if info.get('_type') == 'playlist':
        entries = [e for e in (info.get('entries') or []) if e]
        if not entries:
            raise RuntimeError('That link is a playlist with nothing to download.')
        info = entries[0]
        url = info.get('webpage_url') or info.get('url') or url
    title = safe_name(info.get('title'))
    formats = [f for f in (info.get('formats') or []) if f.get('format_id')]
    if not formats:
        raise RuntimeError('No downloadable formats found for that link.')

    def has(f, key):
        return f.get(key) not in (None, 'none')

    def fetch(format_id, stem, start, span, label):
        phase.update({'from': start, 'span': span})
        note(label)
        opts = dict(base, format=format_id, outtmpl=str(temp / (stem + '.%(ext)s')))
        with yd.YoutubeDL(opts) as y:
            result = y.extract_info(url, download=True)
        files = [d.get('filepath') for d in (result.get('requested_downloads') or []) if d.get('filepath')]
        if not files or not Path(files[0]).is_file():
            raise RuntimeError('The download did not produce a file.')
        return Path(files[0])

    audios = [f for f in formats if has(f, 'acodec') and not has(f, 'vcodec')]
    if quality == 'mp3':
        candidates = audios or [f for f in formats if has(f, 'acodec')]
        best = max(candidates, key=lambda f: (f.get('abr') or f.get('tbr') or 0))
        part = fetch(best['format_id'], 'audio', 0.0, 0.85, 'Downloading the audio…')
        output = unique(folder / (title + '.mp3'))
        note('Converting to MP3 (320 kbps)…')
        transcode([part], output, 320, lambda v: progress(0.85 + 0.15 * v, ''), cancel)
        part.unlink(missing_ok=True)
        return output

    limit = 10 ** 6 if quality == 'best' else int(quality)

    def h264(f):
        return (f.get('vcodec') or '').startswith(('avc', 'h264'))

    def best_video(candidates):
        """The size you picked always wins, then the highest frame rate. Editor-friendly only prefers H.264 when
        it exists at that same size and frame rate (YouTube has no H.264 above 1080p, so 4K stays VP9/AV1)."""
        fitting = [f for f in candidates if (f.get('height') or 0) <= limit] or \
                  sorted(candidates, key=lambda f: f.get('height') or 0)[:1]
        top = max(f.get('height') or 0 for f in fitting)
        pool = [f for f in fitting if (f.get('height') or 0) == top]
        fps = max(f.get('fps') or 0 for f in pool)
        pool = [f for f in pool if (f.get('fps') or 0) == fps]
        if editor and any(h264(f) for f in pool):
            pool = [f for f in pool if h264(f)]
        return max(pool, key=lambda f: (not str(f.get('protocol') or '').startswith(('m3u8', 'http_dash')), f.get('tbr') or 0))

    videos = [f for f in formats if has(f, 'vcodec') and not has(f, 'acodec') and f.get('height')]
    together = [f for f in formats if has(f, 'vcodec') and has(f, 'acodec')]
    pick_split = videos and audios and (not together or max(f.get('height') or 0 for f in videos) >
                                        max(f.get('height') or 0 for f in together))
    if pick_split:
        video = best_video(videos)
        m4a = [f for f in audios if f.get('ext') == 'm4a' or (f.get('acodec') or '').startswith('mp4a')]
        audio = max(m4a or audios, key=lambda f: (f.get('abr') or f.get('tbr') or 0))
        height = video.get('height')
        fps = int(video.get('fps') or 0)
        if editor and not h264(video):
            note(f'YouTube has no H.264 at {height}p; downloading {(video.get("vcodec") or "").split(".")[0].upper()} {height}p{fps or ""}.')
        note(f'Picked format {video["format_id"]} ({video.get("vcodec")}, {video.get("protocol")}, {video.get("ext")})')
        vpart = fetch(video['format_id'], 'video', 0.0, 0.85, f'Downloading the video ({height}p{fps or ""})…')
        apart = fetch(audio['format_id'], 'audio', 0.85, 0.10, 'Downloading the sound…')
        note('Joining picture and sound…')
        output = unique(folder / f'{title} [{height}p{fps if fps > 30 else ""}].mp4')
        try:
            has_sound = remux(vpart, apart, output)
        except RuntimeError as error:
            output.unlink(missing_ok=True)
            raise RuntimeError(f'{error} Format {video["format_id"]} / {video.get("vcodec")} / '
                               f'{video.get("protocol")}.') from error
        except Exception:
            output.unlink(missing_ok=True)
            output = unique(folder / f'{title} [{height}p].mkv')     # codecs MP4 won't take go into MKV
            has_sound = remux(vpart, apart, output)
        if not has_sound:
            note('Saved, but the site sent no sound for this video.')
        for part in (vpart, apart):
            part.unlink(missing_ok=True)
    else:
        single = best_video(together or formats)
        height = single.get('height') or ''
        part = fetch(single['format_id'], 'video', 0.0, 0.98, f'Downloading ({height}p)…' if height else 'Downloading…')
        output = unique(folder / ((f'{title} [{height}p]' if height else title) + part.suffix))
        part.replace(output)
    try:
        temp.rmdir()
    except OSError:
        pass
    progress(1.0, '')
    return output


# ======================================================================================
# Desktop audio recorder (WASAPI loopback: records exactly what your speakers play)
# ======================================================================================
def record_desktop(wav_path, stop, level):
    """Record the default playback device until `stop` is set. Writes 16-bit stereo WAV. Returns seconds recorded."""
    import ctypes as C
    import time
    import wave
    import numpy as np
    import comtypes
    from ctypes import POINTER, c_int, c_uint, c_ulong, c_ulonglong, c_longlong, c_ushort, c_void_p
    from comtypes import GUID, IUnknown, COMMETHOD, HRESULT, CoCreateInstance, CLSCTX_ALL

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

    comtypes.CoInitialize()
    try:
        enumerator = CoCreateInstance(GUID('{BCDE0395-E52F-467C-8E3D-C4579291692E}'), IMMDeviceEnumerator, CLSCTX_ALL)
        device = enumerator.GetDefaultAudioEndpoint(0, 0)          # what your speakers / headphones play
        client = device.Activate(C.byref(IAudioClient._iid_), CLSCTX_ALL, None).QueryInterface(IAudioClient)
        mix = client.GetMixFormat()
        fmt = mix.contents
        channels, rate, bits, block = fmt.nChannels, fmt.nSamplesPerSec, fmt.wBitsPerSample, fmt.nBlockAlign
        is_float = fmt.wFormatTag == 3 or (fmt.wFormatTag == 0xFFFE and bits == 32)
        client.Initialize(0, 0x00020000, 10_000_000, 0, mix, None)   # shared mode, LOOPBACK, 1 s buffer
        capture = client.GetService(C.byref(IAudioCaptureClient._iid_)).QueryInterface(IAudioCaptureClient)
        out = wave.open(str(wav_path), 'wb')
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(rate)
        written = 0
        client.Start()
        started = time.monotonic()
        try:
            while not stop.is_set():
                time.sleep(0.01)
                got = False
                frames_waiting = capture.GetNextPacketSize()
                while frames_waiting:
                    data, frames, flags, _pos, _qpc = capture.GetBuffer()
                    if flags & 0x2 or not data:            # AUDCLNT_BUFFERFLAGS_SILENT
                        samples = np.zeros((frames, channels), np.float32)
                    else:
                        raw = C.string_at(data, frames * block)
                        if is_float:
                            samples = np.frombuffer(raw, np.float32).reshape(-1, channels)
                        elif bits == 16:
                            samples = np.frombuffer(raw, np.int16).reshape(-1, channels).astype(np.float32) / 32768
                        else:
                            samples = np.frombuffer(raw, np.int32).reshape(-1, channels).astype(np.float32) / 2147483648
                    capture.ReleaseBuffer(frames)
                    stereo = samples[:, :2] if channels >= 2 else np.repeat(samples, 2, axis=1)
                    out.writeframes((np.clip(stereo, -1, 1) * 32767).astype('<i2').tobytes())
                    written += len(stereo)
                    level(float(np.abs(stereo).max()) if len(stereo) else 0.0)
                    got = True
                    frames_waiting = capture.GetNextPacketSize()
                if not got:
                    # Windows sends nothing while nothing plays: fill that time with silence so the length is right.
                    expected = int((time.monotonic() - started) * rate)
                    if expected - written > rate // 20:
                        gap = expected - written
                        out.writeframes(b'\0' * (gap * 4))
                        written += gap
                        level(0.0)
        finally:
            client.Stop()
            out.close()
        return written / rate
    finally:
        comtypes.CoUninitialize()


# ======================================================================================
# Video export engine: TikTok-ready export and the quality enhancer (PyAV + FFmpeg filters)
# ======================================================================================
_ENCODER = None


def pick_encoder():
    """Best H.264 encoder that actually opens here: NVIDIA GPU, then x264 (CPU), then Windows Media Foundation."""
    global _ENCODER
    if _ENCODER is not None:
        return _ENCODER
    import av
    from fractions import Fraction
    for name in ('h264_nvenc', 'libx264', 'h264_qsv', 'h264_amf', 'h264_mf'):
        try:
            ctx = av.CodecContext.create(name, 'w')
            ctx.width, ctx.height, ctx.pix_fmt = 256, 256, ('nv12' if name == 'h264_mf' else 'yuv420p')
            ctx.time_base = Fraction(1, 30)
            ctx.framerate = Fraction(30, 1)
            ctx.open()
            _ENCODER = name
            return name
        except Exception:
            continue
    _ENCODER = ''
    return ''


ENCODER_NAMES = {'h264_nvenc': 'NVIDIA GPU (fast)', 'libx264': 'x264 on CPU (best quality, slower)',
                 'h264_qsv': 'Intel GPU', 'h264_amf': 'AMD GPU', 'h264_mf': 'Windows encoder', '': 'none found'}


def encoder_options(name, bitrate):
    rate = str(int(bitrate))
    common = {'maxrate': str(int(bitrate * 1.5)), 'bufsize': str(int(bitrate * 2))}
    if name == 'libx264':
        return dict(common, preset='slow', profile='high', tune='film')
    if name == 'h264_nvenc':
        return dict(common, preset='p6', tune='hq', rc='vbr', profile='high', **{'spatial-aq': '1', 'temporal-aq': '1'})
    if name in ('h264_qsv', 'h264_amf'):
        return dict(common, profile='high')
    return {'rate_control': 'quality', 'quality': '85'} if name == 'h264_mf' else {'b': rate}


def _rotation(stream, frame):
    """Phone videos store 'rotate 90' as metadata; turn it into a filter so the export isn't sideways."""
    angle = getattr(frame, 'rotation', None)
    if angle is None:
        try:
            angle = -int(stream.metadata.get('rotate', 0))
        except (TypeError, ValueError):
            angle = 0
    theta = (-int(round(angle or 0))) % 360
    return {90: ['transpose=clock'], 180: ['hflip', 'vflip'], 270: ['transpose=cclock']}.get(theta, [])


def render_video(source, output, plan, progress=None, cancel=None):
    """Re-encode `source` to an MP4 using the filter plan:
    plan = {'filters': [...simple filter strings...], 'layout': None|'fill'|'blur'|'bars', 'box': (w, h),
            'fps': None|30|60, 'bitrate': bits/s, 'audio_kbps': 320}
    """
    import av
    from fractions import Fraction
    encoder = pick_encoder()
    if not encoder:
        raise RuntimeError('No H.264 encoder is available in this FFmpeg build.')
    inp = av.open(str(source))
    vs = next((s for s in inp.streams if s.type == 'video'), None)
    if vs is None:
        inp.close()
        raise ValueError('That file has no video.')
    aus = next((s for s in inp.streams if s.type == 'audio'), None)
    source_fps = float(vs.average_rate or vs.guessed_rate or 30)
    fps = plan.get('fps') or min(60, round(source_fps) or 30)
    duration = float(inp.duration or 0) / av.time_base if inp.duration else 0.0
    out = av.open(str(output), 'w', format='mp4', options={'movflags': '+faststart'})
    graph = sink = vout = None
    count = 0
    aout = resampler = fifo = None
    if aus is not None:
        aout = out.add_stream('aac', rate=48000)
        try:
            aout.codec_context.layout = 'stereo'
        except Exception:
            pass
        aout.codec_context.bit_rate = int(plan.get('audio_kbps', 320)) * 1000
        resampler = av.AudioResampler(format='fltp', layout='stereo', rate=48000)
        fifo = av.AudioFifo()

    def build_graph(first):
        nonlocal graph, sink, vout
        graph = av.filter.Graph()
        node = graph.add_buffer(template=vs)
        chain = _rotation(vs, first) + list(plan.get('filters', []))

        def link(n, spec):
            name, _, args = spec.partition('=')
            nxt = graph.add(name, args) if args else graph.add(name)
            n.link_to(nxt)
            return nxt
        for spec in chain:
            node = link(node, spec)
        layout, (bw, bh) = plan.get('layout'), plan.get('box') or (0, 0)
        if layout == 'fill':
            node = link(node, f'scale={bw}:{bh}:force_original_aspect_ratio=increase:flags=lanczos')
            node = link(node, f'crop={bw}:{bh}')
        elif layout in ('bars', 'blur'):
            if layout == 'bars':
                node = link(node, f'scale={bw}:{bh}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos')
                node = link(node, f'pad={bw}:{bh}:(ow-iw)/2:(oh-ih)/2:black')
            else:
                split = graph.add('split', '2')
                node.link_to(split)
                bg1 = graph.add('scale', f'{bw}:{bh}:force_original_aspect_ratio=increase')
                bg2 = graph.add('crop', f'{bw}:{bh}')
                bg3 = graph.add('boxblur', '24:3')
                bg4 = graph.add('eq', 'brightness=-0.08')
                fg = graph.add('scale', f'{bw}:{bh}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos')
                over = graph.add('overlay', '(W-w)/2:(H-h)/2')
                split.link_to(bg1, 0, 0)
                bg1.link_to(bg2)
                bg2.link_to(bg3)
                bg3.link_to(bg4)
                split.link_to(fg, 1, 0)
                bg4.link_to(over, 0, 0)
                fg.link_to(over, 0, 1)
                node = over
        node = link(node, f'fps={fps}')
        node = link(node, 'format=nv12' if encoder == 'h264_mf' else 'format=yuv420p')
        sink = graph.add('buffersink')
        node.link_to(sink)
        graph.configure()
        # added before anything is written (audio waits in its FIFO until this exists)
        vout = out.add_stream(encoder, rate=Fraction(fps), options=encoder_options(encoder, plan.get('bitrate', 12_000_000)))
        vout.codec_context.pix_fmt = 'nv12' if encoder == 'h264_mf' else 'yuv420p'
        vout.codec_context.bit_rate = int(plan.get('bitrate', 12_000_000))
        vout.codec_context.time_base = Fraction(1, fps)

    def encode_video(frame):
        nonlocal count
        if count == 0:   # the filter graph decides the final size
            vout.codec_context.width, vout.codec_context.height = frame.width, frame.height
        frame.pts = count
        frame.time_base = Fraction(1, fps)
        count += 1
        for packet in vout.encode(frame):
            out.mux(packet)

    def pull_all():
        while True:
            try:
                frame = sink.pull()
            except (BlockingIOError, EOFError):     # PyAV's versions subclass these
                return
            encode_video(frame)

    def encode_audio(final=False):
        if vout is None:          # nothing may be written before the video stream exists
            return
        size = aout.codec_context.frame_size or 1024
        while fifo.samples >= size or (final and fifo.samples):
            chunk = fifo.read(min(size, fifo.samples) if final else size)
            if chunk is None:
                break
            chunk.pts = None
            for packet in aout.encode(chunk):
                out.mux(packet)

    try:
        streams = [vs] + ([aus] if aus is not None else [])
        for packet in inp.demux(*streams):
            if cancel is not None and cancel.is_set():
                raise RuntimeError('Stopped.')
            for frame in packet.decode():
                if packet.stream.type == 'video':
                    if graph is None:
                        build_graph(frame)
                    graph.push(frame)
                    pull_all()
                    if progress and duration and frame.time is not None:
                        progress(min(0.99, float(frame.time) / duration))
                else:
                    frame.pts = None
                    for converted in resampler.resample(frame):
                        converted.pts = None
                        fifo.write(converted)
                    encode_audio()
        if graph is not None:
            try:
                graph.push(None)
            except Exception:
                pass
            pull_all()
            encode_audio()
            for packet in vout.encode(None):
                out.mux(packet)
        if aout is not None and vout is not None:
            for converted in resampler.resample(None):
                converted.pts = None
                fifo.write(converted)
            encode_audio(final=True)
            for packet in aout.encode(None):
                out.mux(packet)
    except Exception:
        out.close()
        inp.close()
        Path(output).unlink(missing_ok=True)
        raise
    out.close()
    inp.close()
    if progress:
        progress(1.0)
    return Path(output)


def tiktok_plan(layout, fps, quality):
    """1080x1920 vertical, high steady bitrate so TikTok's own re-encode has detail to keep."""
    bitrate = {'high': 12_000_000, 'max': 20_000_000}[quality]
    if fps == 60:
        bitrate = int(bitrate * 1.4)
    return {'layout': layout, 'box': (1080, 1920), 'fps': fps, 'bitrate': bitrate, 'audio_kbps': 320,
            'filters': ['unsharp=3:3:0.3:3:3:0.0']}     # a touch of sharpening survives TikTok's softening


def enhance_plan(source, upscale, sharpen, denoise, color, smooth):
    """Classic (non-AI) clean-up chain: denoise -> upscale (Lanczos) -> sharpen -> colour, optional 60 fps smoothing."""
    import av
    with av.open(str(source)) as probe:
        vs = next(s for s in probe.streams if s.type == 'video')
        width, height = vs.codec_context.width, vs.codec_context.height
        fps = float(vs.average_rate or 30)
    filters = []
    if denoise:
        filters.append({'light': 'hqdn3d=2:1.5:3:3', 'strong': 'hqdn3d=4:3:6:4.5'}[denoise])
    target_h = {'keep': None, '1080': 1080, '1440': 1440, '2160': 2160}[upscale]
    short = min(width, height)
    if target_h and target_h > short:
        if width >= height:
            filters.append(f'scale=-2:{target_h}:flags=lanczos')
        else:
            filters.append(f'scale={target_h}:-2:flags=lanczos')
        short = target_h
    if sharpen:
        filters.append({'light': 'unsharp=5:5:0.6:5:5:0.0', 'strong': 'unsharp=5:5:1.1:5:5:0.0'}[sharpen])
    if color:
        filters.append('eq=contrast=1.05:saturation=1.18:gamma=1.02')
    out_fps = None
    if smooth and fps < 59:
        filters.append('minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1')
        out_fps = 60
    pixels_short = short
    bitrate = 16_000_000 if pixels_short <= 1080 else 30_000_000 if pixels_short <= 1440 else 50_000_000
    if (out_fps or fps) > 40:
        bitrate = int(bitrate * 1.4)
    return {'layout': None, 'fps': out_fps or min(60, round(fps) or 30), 'bitrate': bitrate, 'audio_kbps': 320, 'filters': filters}


# ======================================================================================
# The window: comic style, tabs down the left
# ======================================================================================
PAPER, PAPER_HI, PAPER_LO, INK, RED, RED_DEEP = '#0b0b0f', '#15151c', '#1f1f29', '#f2ede4', '#ff2a3c', '#b3121f'
ON_INK, ON_RED, MUTED, FIELD = '#07070a', '#fff7f2', '#8b8792', '#1b1b24'
QUALITIES = [('★ Best quality', 'best'), ('♫ Audio only (MP3)', 'mp3')]


class ToolsWindow:
    TABS = [('download', '⬇', 'DOWNLOAD', 'YouTube · TikTok'), ('convert', '♫', 'MP4 → MP3', 'video to audio'),
            ('merge', '⧉', 'MERGE MP3s', 'join files'), ('record', '●', 'RECORD PC', 'desktop audio'),
            ('tiktok', '▮', 'TIKTOK-READY', 'max upload quality'), ('enhance', '✦', 'ENHANCE', 'sharper, cleaner video')]

    def __init__(self, app):
        from .theme import slashes
        self.app = app
        self.cancel = threading.Event()
        self.busy = False
        self.folder = Path(app.settings.get('tools_folder') or (Path.home() / 'Downloads' / 'Saber Tools'))
        win = self.window = tk.Toplevel(app.root)
        win.title('Saber Tools')
        win.overrideredirect(True)
        win.geometry('780x740+260+40')
        win.minsize(720, 660)
        win.configure(bg=INK)
        try:
            win.attributes('-topmost', bool(app.settings.get('always_on_top')))
        except tk.TclError:
            pass
        win.bind('<Escape>', lambda e: self.close())
        win.after(150, win.focus_force)
        try:
            from .ui import fade_in
            fade_in(win)
        except Exception:
            pass
        style = ttk.Style(win)
        try:
            style.theme_use('clam')
        except tk.TclError:
            pass
        style.configure('Tools.TCombobox', fieldbackground=FIELD, background=PAPER_HI, foreground=INK, arrowcolor=RED,
                        bordercolor=INK, lightcolor=INK, darkcolor=INK, padding=4)

        # header
        head = tk.Canvas(win, height=54, bg=INK, highlightthickness=0)
        head.pack(fill='x')

        def draw_head(e=None):
            head.delete('all')
            width = head.winfo_width()
            slashes(head, -4, 28, 3, 9, 28, RED, -35)
            head.create_text(44, 27, text='TOOLS', anchor='w', fill=ON_INK, font=('Segoe UI Black', 22, 'italic'))
            head.create_text(140, 27, text='/', anchor='w', fill=RED, font=('Segoe UI Black', 20, 'italic'))
            head.create_text(160, 28, text="SABER'S WORKSHOP", anchor='w', fill=ON_INK, font=('Bahnschrift SemiBold', 12))
            slashes(head, width * 0.55, 20, 3, 14, 60, '#c9c4bc', -18)
            head.create_rectangle(width - 46, 6, width - 4, 48, fill=INK, outline='', tags=('x', 'x_bg'))
            head.create_text(width - 25, 27, text='✕', fill=ON_INK, font=('Segoe UI Symbol', 13, 'bold'), tags='x')
            head.tag_bind('x', '<Button-1>', lambda e: self.close())
            head.tag_bind('x', '<Enter>', lambda e: head.itemconfigure('x_bg', fill=RED))
            head.tag_bind('x', '<Leave>', lambda e: head.itemconfigure('x_bg', fill=INK))
            # minimise: off the screen, jobs keep running; the TOOLS button (or Spotlight) brings it back
            head.create_rectangle(width - 90, 6, width - 48, 48, fill=INK, outline='', tags=('m', 'm_bg'))
            head.create_text(width - 69, 27, text='—', fill=ON_INK, font=('Segoe UI Symbol', 13, 'bold'), tags='m')
            head.tag_bind('m', '<Button-1>', lambda e: self.minimise())
            head.tag_bind('m', '<Enter>', lambda e: head.itemconfigure('m_bg', fill=MUTED))
            head.tag_bind('m', '<Leave>', lambda e: head.itemconfigure('m_bg', fill=INK))
        head.bind('<Configure>', draw_head)
        drag = {}
        head.bind('<ButtonPress-1>', lambda e: drag.update(x=e.x_root - win.winfo_x(), y=e.y_root - win.winfo_y()))
        head.bind('<B1-Motion>', lambda e: 'x' in drag and win.geometry(f"+{e.x_root - drag['x']}+{e.y_root - drag['y']}"))
        tk.Frame(win, bg=RED, height=3).pack(fill='x')

        page = tk.Frame(win, bg=PAPER)
        page.pack(fill='both', expand=True)
        foot = tk.Frame(page, bg=PAPER)
        foot.pack(side='bottom', fill='x', padx=16, pady=(2, 8))
        tk.Label(foot, text='/', bg=PAPER, fg=RED, font=('Segoe UI Black', 12, 'italic')).pack(side='left', anchor='n')
        self.status = tk.StringVar(value='Pick a tool on the left.')
        tk.Label(foot, textvariable=self.status, bg=PAPER, fg=INK, font=('Segoe UI', 10), anchor='w', justify='left',
                 wraplength=640).pack(side='left', fill='x', padx=6)
        grip = tk.Label(foot, text='◢', bg=PAPER, fg=RED, cursor='size_nw_se', font=('Segoe UI Symbol', 11))
        grip.pack(side='right', anchor='s')
        grip.bind('<B1-Motion>', lambda e: win.geometry(f'{max(700, e.x_root - win.winfo_x())}x{max(520, e.y_root - win.winfo_y())}'))

        rail = tk.Frame(page, bg=PAPER_LO, width=176)
        rail.pack(side='left', fill='y')
        rail.pack_propagate(False)
        tk.Frame(page, bg=INK, width=2).pack(side='left', fill='y')
        self.content = tk.Frame(page, bg=PAPER)
        self.content.pack(side='left', fill='both', expand=True, padx=18, pady=14)
        self.tab_buttons, self.pages = {}, {}
        for key, glyph, title, sub in self.TABS:
            row = tk.Frame(rail, bg=PAPER_LO, cursor='hand2')
            row.pack(fill='x', padx=8, pady=(10 if key == 'download' else 4, 0))
            mark = tk.Frame(row, bg=PAPER_LO, width=5)
            mark.pack(side='left', fill='y')
            icon = tk.Label(row, text=glyph, bg=PAPER_LO, fg=INK, font=('Segoe UI Symbol', 15), width=2)
            icon.pack(side='left', padx=(6, 4), pady=6)
            words = tk.Frame(row, bg=PAPER_LO)
            words.pack(side='left', fill='x')
            name = tk.Label(words, text=title, bg=PAPER_LO, fg=INK, font=('Segoe UI Black', 10, 'italic'), anchor='w')
            name.pack(anchor='w')
            small = tk.Label(words, text=sub, bg=PAPER_LO, fg=MUTED, font=('Segoe UI', 8), anchor='w')
            small.pack(anchor='w')
            self.tab_buttons[key] = (row, mark, icon, words, name, small)
            for widget in (row, mark, icon, words, name, small):
                widget.bind('<Button-1>', lambda e, k=key: self.show(k))
        self.build_download()
        self.build_convert()
        self.build_merge()
        self.build_record()
        self.build_tiktok()
        self.build_enhance()
        self.show('download')

    # ---------- shared pieces ----------
    def show(self, key):
        for name, frame in self.pages.items():
            frame.pack_forget()
        self.pages[key].pack(fill='both', expand=True)
        for name, (row, mark, icon, words, title, small) in self.tab_buttons.items():
            on = name == key
            color = PAPER if on else PAPER_LO
            for widget in (row, icon, words, title, small):
                widget.configure(bg=color)
            mark.configure(bg=RED if on else PAPER_LO)
            title.configure(fg=RED if on else INK)

    def page(self, key, title, sub):
        frame = tk.Frame(self.content, bg=PAPER)
        self.pages[key] = frame
        top = tk.Frame(frame, bg=PAPER)
        top.pack(fill='x')
        tk.Label(top, text=title, bg=PAPER, fg=INK, font=('Segoe UI Black', 18, 'italic')).pack(side='left')
        tk.Label(top, text='  / ' + sub, bg=PAPER, fg=RED, font=('Bahnschrift SemiBold', 10)).pack(side='left', pady=(6, 0))
        tk.Frame(frame, bg=INK, height=2).pack(fill='x', pady=(4, 10))
        return frame

    def label(self, parent, text):
        tk.Label(parent, text=' ' + text + ' ', bg=INK, fg=ON_INK, font=('Segoe UI Black', 8, 'italic')).pack(anchor='w', pady=(10, 4))

    def chip(self, parent, text, command, accent=False, big=False):
        button = tk.Button(parent, text=text, command=command, bg=RED if accent else PAPER_HI, fg=ON_RED if accent else INK,
                           activebackground=INK, activeforeground=ON_INK, disabledforeground='#55525c', relief='flat', bd=0,
                           highlightthickness=2, highlightbackground=INK, highlightcolor=RED, cursor='hand2',
                           font=('Segoe UI Black', 12, 'italic') if big else ('Bahnschrift SemiBold', 9),
                           padx=16 if big else 9, pady=6 if big else 3)
        if not accent:
            button.bind('<Enter>', lambda e: getattr(button, 'picked', False) or button.configure(bg='#3a1218'))
            button.bind('<Leave>', lambda e: getattr(button, 'picked', False) or button.configure(bg=PAPER_HI))
        return button

    def choose(self, chips, picked):
        for name, chip in chips.items():
            chip.picked = name == picked
            chip.configure(bg=INK if chip.picked else PAPER_HI, fg=ON_INK if chip.picked else INK)

    def bar(self, parent):
        canvas = tk.Canvas(parent, height=14, bg=PAPER, highlightthickness=0)
        canvas.pack(fill='x', pady=(10, 2))
        canvas.value = 0.0
        canvas.bind('<Configure>', lambda e: self.paint_bar(canvas, canvas.value))
        return canvas

    def paint_bar(self, canvas, value):
        canvas.value = value
        try:
            canvas.delete('all')
            width = canvas.winfo_width()
            canvas.create_rectangle(1, 1, width - 2, 12, fill=PAPER_HI, outline=INK, width=2)
            fill = max(0, (width - 6) * min(1.0, value))
            if fill:
                canvas.create_rectangle(4, 4, 4 + fill, 9, fill=RED, outline='')
                for x in range(4, int(4 + fill), 10):
                    canvas.create_line(x, 9, x + 5, 4, fill=RED_DEEP, width=2)
        except tk.TclError:
            pass

    def folder_row(self, parent):
        row = tk.Frame(parent, bg=PAPER)
        row.pack(fill='x', pady=(10, 0))
        tk.Label(row, text='Save to', bg=PAPER, fg=INK, font=('Bahnschrift SemiBold', 9)).pack(side='left')
        shown = tk.Label(row, text=str(self.folder), bg=PAPER, fg=MUTED, font=('Segoe UI', 9), anchor='w')
        shown.pack(side='left', fill='x', expand=True, padx=8)
        self.folder_labels = getattr(self, 'folder_labels', []) + [shown]
        self.chip(row, 'Change…', self.change_folder).pack(side='right')
        self.chip(row, 'Open', lambda: self.open_folder()).pack(side='right', padx=(0, 6))

    def change_folder(self):
        path = filedialog.askdirectory(parent=self.window, initialdir=str(self.folder), title='Where should Saber save things?')
        if path:
            self.folder = Path(path)
            self.app.settings['tools_folder'] = str(self.folder)
            for label in self.folder_labels:
                label.configure(text=str(self.folder))

    def open_folder(self, select=None):
        self.folder.mkdir(parents=True, exist_ok=True)
        try:
            if select:
                subprocess.Popen(['explorer', '/select,', str(select)])
            else:
                os.startfile(str(self.folder))
        except OSError:
            pass

    def job(self, work, bar, done, start_text):
        """Run work(progress, note) in the background; progress(value, detail)."""
        if self.busy:
            self.status.set('One job at a time. Wait for this one or press Stop.')
            return
        self.busy = True
        self.cancel.clear()
        self.paint_bar(bar, 0)
        self.status.set(start_text)

        def later(callback):
            from .uithread import post
            post(lambda: self.window.winfo_exists() and callback())      # never touch Tk from a worker thread

        def progress(value, detail=''):
            later(lambda: (self.paint_bar(bar, value), detail and self.status.set(detail)))

        def note(text):
            later(lambda: self.status.set(text))

        def run():
            try:
                result = work(progress, note)
                later(lambda: finish(result, None))
            except Exception as error:
                import traceback
                where = traceback.extract_tb(error.__traceback__)[-1]
                message = str(error).replace('ERROR: ', '') or type(error).__name__
                if not isinstance(error, RuntimeError):       # unexpected crash: say where, keep the full trace
                    message += f' ({Path(where.filename).name}:{where.lineno})'
                try:
                    (ROOT / 'last-error.txt').write_text(traceback.format_exc(), encoding='utf-8')
                except Exception:
                    pass
                later(lambda: finish(None, message))

        def finish(result, error):
            self.busy = False
            if not self.window.winfo_exists():
                return
            self.restore()               # minimised while it worked: come back to show the result
            if error:
                self.paint_bar(bar, 0)
                self.status.set(('Stopped.' if self.cancel.is_set() else 'Failed: ' + error[:220]))
            else:
                self.paint_bar(bar, 1)
                done(result)
        threading.Thread(target=run, daemon=True).start()

    # ---------- DOWNLOAD ----------
    def build_download(self):
        page = self.page('download', 'DOWNLOAD A VIDEO', 'YouTube, TikTok, Instagram, X…')
        self.label(page, 'LINK')
        box = tk.Frame(page, bg=FIELD, highlightthickness=2, highlightbackground=INK)
        box.pack(fill='x')
        self.url = tk.Entry(box, bg=FIELD, fg=INK, insertbackground=RED, relief='flat', font=('Segoe UI', 11))
        self.url.pack(side='left', fill='x', expand=True, padx=8, ipady=6)
        self.site = tk.Label(box, text='', bg=FIELD, fg=RED, font=('Segoe UI Black', 9, 'italic'))
        self.site.pack(side='left', padx=4)
        paste = self.chip(box, '⎘ Paste', self.paste_link)
        paste.pack(side='right', padx=4, pady=4)
        self.url.bind('<KeyRelease>', lambda e: self.site.configure(text=platform_of(self.url.get())))
        self.url.bind('<Return>', lambda e: self.download())
        self.label(page, 'GET')
        row = tk.Frame(page, bg=PAPER)
        row.pack(fill='x')
        picked = self.app.settings.get('tools_download_mode', 'best')
        self.quality = tk.StringVar(value=picked if picked in ('best', 'mp3') else 'best')
        self.quality_chips = {}

        def pick(value):
            self.quality.set(value)
            self.choose(self.quality_chips, value)
            self.app.settings['tools_download_mode'] = value
        for label, value in QUALITIES:
            chip = self.chip(row, label, lambda v=value: pick(v))
            chip.pack(side='left', padx=(0, 6))
            self.quality_chips[value] = chip
        self.choose(self.quality_chips, self.quality.get())
        tk.Label(page, text='Best quality = the biggest size and smoothest frame rate the site has (can be 4K VP9/AV1 on YouTube).',
                 bg=PAPER, fg=MUTED, font=('Segoe UI', 9), wraplength=500, justify='left', anchor='w').pack(fill='x', pady=(8, 0))
        self.folder_row(page)
        go = tk.Frame(page, bg=PAPER)
        go.pack(fill='x', pady=(14, 0))
        self.download_button = self.chip(go, '⬇  DOWNLOAD', self.download, accent=True, big=True)
        self.download_button.pack(side='left')
        self.chip(go, '■ Stop', self.cancel.set).pack(side='left', padx=10)
        self.download_bar = self.bar(page)
        self.runtime_row = tk.Frame(page, bg=PAPER)
        self.runtime_row.pack(fill='x', pady=(8, 0))
        self.refresh_runtime()
        tk.Label(page, text='Only download videos you have the right to use (your own, licensed, or allowed by the creator).',
                 bg=PAPER, fg=MUTED, font=('Segoe UI', 8)).pack(anchor='w', side='bottom')

    def refresh_runtime(self):
        for child in self.runtime_row.winfo_children():
            child.destroy()
        if not YTDLP_ZIP.is_file():
            tk.Label(self.runtime_row, text='First time: get the downloader (yt-dlp, about 3 MB, from its official GitHub).',
                     bg=PAPER, fg=RED_DEEP, font=('Segoe UI Semibold', 9)).pack(side='left')
            self.chip(self.runtime_row, 'Get downloader', self.get_downloader, accent=True).pack(side='left', padx=8)
            return
        runtime = js_runtime()
        if runtime:
            name = next(iter(runtime))
            tk.Label(self.runtime_row, text=f'✓ {name.title()} found: YouTube shows every quality.', bg=PAPER, fg=MUTED,
                     font=('Segoe UI', 9)).pack(side='left')
            return
        tk.Label(self.runtime_row, text='YouTube 4K/1440p needs the free "Deno" helper installed once.', bg=PAPER, fg=RED_DEEP,
                 font=('Segoe UI Semibold', 9)).pack(side='left')
        self.chip(self.runtime_row, 'Install Deno', self.install_deno).pack(side='left', padx=8)
        self.chip(self.runtime_row, '↻', self.refresh_runtime).pack(side='left')

    def get_downloader(self):
        def work(progress, note):
            note('Downloading yt-dlp from github.com/yt-dlp…')
            return fetch_ytdlp(lambda v: progress(v))

        def done(_path):
            self.status.set('Downloader ready. Paste a link and press DOWNLOAD.')
            self.refresh_runtime()
        self.job(work, self.download_bar, done, 'Getting the downloader…')

    def install_deno(self):
        try:
            subprocess.Popen(['cmd', '/c', 'start', 'Install Deno for Saber', 'cmd', '/k',
                              'winget install --id DenoLand.Deno -e --accept-source-agreements --accept-package-agreements'
                              ' && echo. && echo Done. Close this window and press the refresh button in Saber.'])
            self.status.set('A window opened to install Deno. When it says Done, press ↻ here.')
        except OSError as error:
            self.status.set('Could not start the installer: ' + str(error))

    def paste_link(self):
        try:
            text = self.window.clipboard_get().strip()
        except tk.TclError:
            text = ''
        if text:
            self.url.delete(0, 'end')
            self.url.insert(0, text)
            self.site.configure(text=platform_of(text))

    def download(self):
        url = self.url.get().strip()
        if not url.startswith('http'):
            self.status.set('Paste a video link first (it starts with https://).')
            return
        if not YTDLP_ZIP.is_file():
            self.status.set('Press "Get downloader" first (one time).')
            return
        quality, folder = self.quality.get(), self.folder
        self.download_button.configure(state='disabled')

        def work(progress, note):
            return download_video(url, quality, False, folder, progress, self.cancel, note)

        def done(path):
            self.status.set('Saved: ' + Path(path).name)
            self.open_folder(select=path)
        self.job(work, self.download_bar, done, 'Starting…')
        self.window.after(500, self.watch_download)

    def watch_download(self):
        if self.busy:
            self.window.after(500, self.watch_download)
        else:
            self.download_button.configure(state='normal')

    # ---------- MP4 -> MP3 ----------
    def build_convert(self):
        page = self.page('convert', 'MP4 → MP3', 'pull the sound out of a video')
        self.label(page, 'FILE')
        row = tk.Frame(page, bg=PAPER)
        row.pack(fill='x')
        self.source_path = None
        self.source = tk.StringVar(value='No file chosen yet.')
        self.chip(row, 'Choose file…', self.pick_source).pack(side='left')
        tk.Label(row, textvariable=self.source, bg=PAPER, fg=INK, font=('Segoe UI', 10), anchor='w').pack(side='left', fill='x', expand=True, padx=10)
        self.label(page, 'QUALITY')
        self.convert_quality = self.bitrate_row(page, 192)
        go = tk.Frame(page, bg=PAPER)
        go.pack(fill='x', pady=(16, 0))
        self.chip(go, '▶  CONVERT', self.convert, accent=True, big=True).pack(side='left')
        self.chip(go, '■ Stop', self.cancel.set).pack(side='left', padx=10)
        self.convert_bar = self.bar(page)

    def bitrate_row(self, parent, default):
        row = tk.Frame(parent, bg=PAPER)
        row.pack(fill='x')
        var = tk.IntVar(value=default)
        chips = {}
        for rate in (128, 192, 256, 320):
            chip = self.chip(row, f'{rate} kbps', lambda r=rate: (var.set(r), self.choose(chips, r)))
            chip.pack(side='left', padx=(0, 6))
            chips[rate] = chip
        self.choose(chips, default)
        return var

    def pick_source(self):
        path = filedialog.askopenfilename(parent=self.window, title='Choose a video or audio file', filetypes=MEDIA)
        if path:
            self.source_path = path
            self.source.set(Path(path).name)

    def convert(self):
        if not self.source_path:
            self.pick_source()
            if not self.source_path:
                return
        source = Path(self.source_path)
        output = filedialog.asksaveasfilename(parent=self.window, title='Save MP3 as', defaultextension='.mp3',
                                              initialdir=str(source.parent), initialfile=source.stem + '.mp3', filetypes=[('MP3', '*.mp3')])
        if not output:
            return
        if Path(output).resolve() == source.resolve():
            messagebox.showerror('Tools', 'Choose a different name for the MP3, so the original stays safe.', parent=self.window)
            return
        rate = self.convert_quality.get()
        self.job(lambda progress, note: (transcode([source], output, rate, lambda v: progress(v), self.cancel), output)[1],
                 self.convert_bar, lambda path: (self.status.set('Saved: ' + Path(path).name), self.open_folder(select=path)),
                 'Converting…')

    # ---------- MERGE ----------
    def build_merge(self):
        page = self.page('merge', 'MERGE MP3s', 'join files, top to bottom')
        body = tk.Frame(page, bg=PAPER)
        body.pack(fill='both', expand=True)
        frame = tk.Frame(body, bg=INK)
        frame.pack(side='left', fill='both', expand=True)
        self.files = tk.Listbox(frame, height=8, bg=FIELD, fg=INK, selectbackground=RED, selectforeground=ON_RED,
                                highlightthickness=0, relief='flat', font=('Segoe UI', 10), activestyle='none')
        self.files.pack(fill='both', expand=True, padx=2, pady=2)
        side = tk.Frame(body, bg=PAPER)
        side.pack(side='left', fill='y', padx=(10, 0))
        for text, command in (('+ Add…', self.add_files), ('↑ Up', lambda: self.move(-1)), ('↓ Down', lambda: self.move(1)),
                              ('✕ Remove', self.remove), ('Clear', self.clear)):
            self.chip(side, text, command).pack(fill='x', pady=3)
        self.paths = []
        self.label(page, 'QUALITY')
        self.merge_quality = self.bitrate_row(page, 192)
        go = tk.Frame(page, bg=PAPER)
        go.pack(fill='x', pady=(14, 0))
        self.chip(go, '▶  MERGE', self.merge, accent=True, big=True).pack(side='left')
        self.chip(go, '■ Stop', self.cancel.set).pack(side='left', padx=10)
        self.merge_bar = self.bar(page)

    def refresh(self, select=None):
        self.files.delete(0, 'end')
        for index, path in enumerate(self.paths, 1):
            self.files.insert('end', f'  {index}.  {Path(path).name}')
        if select is not None and 0 <= select < len(self.paths):
            self.files.selection_set(select)

    def add_files(self):
        self.paths.extend(filedialog.askopenfilenames(parent=self.window, title='Add MP3 files (in order)', filetypes=AUDIO))
        self.refresh()

    def selected(self):
        chosen = self.files.curselection()
        return chosen[0] if chosen else None

    def move(self, step):
        index = self.selected()
        if index is None or not 0 <= index + step < len(self.paths):
            return
        self.paths[index], self.paths[index + step] = self.paths[index + step], self.paths[index]
        self.refresh(index + step)

    def remove(self):
        index = self.selected()
        if index is not None:
            del self.paths[index]
            self.refresh(min(index, len(self.paths) - 1))

    def clear(self):
        self.paths = []
        self.refresh()

    def merge(self):
        if len(self.paths) < 2:
            self.status.set('Add at least two files to merge.')
            return
        first = Path(self.paths[0])
        output = filedialog.asksaveasfilename(parent=self.window, title='Save merged MP3 as', defaultextension='.mp3',
                                              initialdir=str(first.parent), initialfile=first.stem + ' (merged).mp3', filetypes=[('MP3', '*.mp3')])
        if not output:
            return
        if any(Path(output).resolve() == Path(p).resolve() for p in self.paths):
            messagebox.showerror('Tools', 'Choose a new file name, so none of the originals is overwritten.', parent=self.window)
            return
        inputs, rate = list(self.paths), self.merge_quality.get()
        self.job(lambda progress, note: (transcode(inputs, output, rate, lambda v: progress(v), self.cancel), output)[1],
                 self.merge_bar, lambda path: (self.status.set('Merged: ' + Path(path).name), self.open_folder(select=path)),
                 'Merging…')

    # ---------- TIKTOK-READY ----------
    def video_source_row(self, page, attr):
        self.label(page, 'VIDEO')
        row = tk.Frame(page, bg=PAPER)
        row.pack(fill='x')
        var = tk.StringVar(value='No video chosen yet.')
        setattr(self, attr, None)

        def pick():
            path = filedialog.askopenfilename(parent=self.window, title='Choose a video',
                                              filetypes=[('Video', '*.mp4 *.mov *.mkv *.webm *.avi *.m4v'), ('All files', '*.*')])
            if path:
                setattr(self, attr, path)
                var.set(Path(path).name)
        self.chip(row, 'Choose video…', pick).pack(side='left')
        tk.Label(row, textvariable=var, bg=PAPER, fg=INK, font=('Segoe UI', 10), anchor='w').pack(side='left', fill='x', expand=True, padx=10)
        return pick

    def chip_group(self, page, title, options, default):
        self.label(page, title)
        row = tk.Frame(page, bg=PAPER)
        row.pack(fill='x')
        var = tk.StringVar(value=default)
        chips = {}
        for label, value in options:
            chip = self.chip(row, label, lambda v=value: (var.set(v), self.choose(chips, v)))
            chip.pack(side='left', padx=(0, 6))
            chips[value] = chip
        self.choose(chips, default)
        return var

    def encoder_note(self, page):
        label = tk.Label(page, text='Encoder: checking…', bg=PAPER, fg=MUTED, font=('Segoe UI', 9), anchor='w')
        label.pack(fill='x', pady=(8, 0))

        def check():
            # Load the video library in a throw-away process first. On a new folder Windows (Smart App Control)
            # checks every DLL once, which can take ~20 s; done in-process that froze the whole window.
            try:
                subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, sys.argv[1]); import av',
                                str(ROOT / 'python_vendor')], capture_output=True, timeout=180, creationflags=0x08000000)
            except Exception:
                pass
            try:
                name = pick_encoder()
                text = 'Encoder: ' + ENCODER_NAMES.get(name, name)
            except Exception as error:
                text = 'Encoder check failed: ' + str(error)[:120]
            from .uithread import post
            post(lambda: label.winfo_exists() and label.configure(text=text))
        threading.Thread(target=check, daemon=True).start()

    def build_tiktok(self):
        page = self.page('tiktok', 'TIKTOK-READY', 'export that survives TikTok\'s compression')
        self.video_source_row(page, 'tiktok_path')
        self.tiktok_layout = self.chip_group(page, 'SHAPE (9:16, 1080×1920)',
                                             [('Fill (crop)', 'fill'), ('Blurred background', 'blur'), ('Black bars', 'bars')], 'blur')
        self.tiktok_fps = self.chip_group(page, 'FRAME RATE', [('Keep (max 60)', 'keep'), ('30 fps', '30'), ('60 fps', '60')], 'keep')
        self.tiktok_quality = self.chip_group(page, 'QUALITY', [('High · 12 Mbps', 'high'), ('Max · 20 Mbps', 'max')], 'max')
        self.encoder_note(page)
        go = tk.Frame(page, bg=PAPER)
        go.pack(fill='x', pady=(12, 0))
        self.chip(go, '▶  EXPORT FOR TIKTOK', self.export_tiktok, accent=True, big=True).pack(side='left')
        self.chip(go, '■ Stop', self.cancel.set).pack(side='left', padx=10)
        self.tiktok_bar = self.bar(page)
        tk.Label(page, text='Tip: upload from tiktok.com on a computer, not the phone app (the app compresses again first). '
                 'Keep the "Upload HD" option on in TikTok\'s settings.', bg=PAPER, fg=MUTED, font=('Segoe UI', 9),
                 wraplength=520, justify='left').pack(anchor='w', pady=(6, 0))

    def export_tiktok(self):
        source = self.tiktok_path
        if not source:
            self.status.set('Choose a video first.')
            return
        fps = None if self.tiktok_fps.get() == 'keep' else int(self.tiktok_fps.get())
        plan = tiktok_plan(self.tiktok_layout.get(), fps, self.tiktok_quality.get())
        output = unique(Path(source).with_name(Path(source).stem + ' (TikTok).mp4'))
        self.job(lambda progress, note: render_video(source, output, plan, lambda v: progress(v, f'Exporting… {int(v * 100)}%'), self.cancel),
                 self.tiktok_bar, lambda path: (self.status.set(f'Ready: {Path(path).name} ({Path(path).stat().st_size / 1e6:.0f} MB)'),
                                                self.open_folder(select=path)), 'Exporting for TikTok…')

    # ---------- ENHANCE ----------
    def build_enhance(self):
        page = self.page('enhance', 'ENHANCE', 'cleaner, sharper, bigger')
        self.video_source_row(page, 'enhance_path')
        self.enh_upscale = self.chip_group(page, 'UPSCALE', [('Keep size', 'keep'), ('1080p', '1080'), ('1440p', '1440'), ('4K', '2160')], '1080')
        self.enh_sharpen = self.chip_group(page, 'SHARPEN', [('Off', ''), ('Light', 'light'), ('Strong', 'strong')], 'light')
        self.enh_denoise = self.chip_group(page, 'DENOISE', [('Off', ''), ('Light', 'light'), ('Strong', 'strong')], 'light')
        self.enh_extra = self.chip_group(page, 'EXTRA', [('None', ''), ('Colour pop', 'color'), ('Smooth 60 fps (slow)', 'smooth'),
                                                         ('Both', 'both')], '')
        self.encoder_note(page)
        go = tk.Frame(page, bg=PAPER)
        go.pack(fill='x', pady=(12, 0))
        self.chip(go, '✦  ENHANCE', self.enhance, accent=True, big=True).pack(side='left')
        self.chip(go, '■ Stop', self.cancel.set).pack(side='left', padx=10)
        self.enhance_bar = self.bar(page)
        tk.Label(page, text='Uses classic filters (denoise, Lanczos upscale, sharpening, colour), not AI: it cleans and '
                 'sharpens, but it can\'t invent detail that was never filmed.', bg=PAPER, fg=MUTED, font=('Segoe UI', 9),
                 wraplength=520, justify='left').pack(anchor='w', pady=(6, 0))

    def enhance(self):
        source = self.enhance_path
        if not source:
            self.status.set('Choose a video first.')
            return
        extra = self.enh_extra.get()
        try:
            plan = enhance_plan(source, self.enh_upscale.get(), self.enh_sharpen.get(), self.enh_denoise.get(),
                                extra in ('color', 'both'), extra in ('smooth', 'both'))
        except Exception as error:
            self.status.set('Could not read that video: ' + str(error)[:160])
            return
        output = unique(Path(source).with_name(Path(source).stem + ' (enhanced).mp4'))
        self.job(lambda progress, note: render_video(source, output, plan, lambda v: progress(v, f'Enhancing… {int(v * 100)}%'), self.cancel),
                 self.enhance_bar, lambda path: (self.status.set(f'Saved: {Path(path).name} ({Path(path).stat().st_size / 1e6:.0f} MB)'),
                                                 self.open_folder(select=path)), 'Enhancing…')

    # ---------- REMINDERS ----------
    def build_remind(self):
        page = self.page('remind', 'REMINDERS', 'Saber taps you on the shoulder')
        self.label(page, 'NEW')
        box = tk.Frame(page, bg=FIELD, highlightthickness=2, highlightbackground=INK)
        box.pack(fill='x')
        tk.Label(box, text='remind me', bg=FIELD, fg=MUTED, font=('Segoe UI Semibold', 11)).pack(side='left', padx=(8, 0))
        self.remind_entry = tk.Entry(box, bg=FIELD, fg=INK, insertbackground=RED, relief='flat', font=('Segoe UI', 11))
        self.remind_entry.pack(side='left', fill='x', expand=True, padx=6, ipady=6)
        self.remind_entry.bind('<Return>', lambda e: self.add_reminder())
        self.chip(box, '+ ADD', self.add_reminder, accent=True).pack(side='right', padx=4, pady=4)
        quick = tk.Frame(page, bg=PAPER)
        quick.pack(fill='x', pady=(6, 0))
        for label, words in (('5 min', 'in 5 min to '), ('10 min', 'in 10 min to '), ('30 min', 'in 30 min to '),
                             ('1 hour', 'in 1 hour to '), ('at 9 pm', 'at 9pm to '), ('timer 25', None)):
            def fill(w=words, l=label):
                if w is None:
                    self.app.planner.add(time.time() + 1500, '', 'timer', 1500)
                    self.status.set('25-minute timer started.')
                    self.refresh_reminders()
                    return
                self.remind_entry.delete(0, 'end')
                self.remind_entry.insert(0, w)
                self.remind_entry.focus_set()
                self.remind_entry.icursor('end')
            self.chip(quick, label, fill).pack(side='left', padx=(0, 6))
        tk.Label(page, text='Examples: "in 20 min to stretch", "at 9:30pm to call Ali", "tomorrow at 8 to study". '
                 'You can also just tell her in chat: "remind me in 10 minutes to…", "timer 5 min", "ذكرني بعد 10 دقايق…".',
                 bg=PAPER, fg=MUTED, font=('Segoe UI', 9), wraplength=520, justify='left').pack(anchor='w', pady=(6, 0))
        self.label(page, 'COMING UP')
        self.remind_list = tk.Frame(page, bg=PAPER)
        self.remind_list.pack(fill='both', expand=True)
        self.remind_shown = None
        self.refresh_reminders()

    def add_reminder(self):
        from .planner import parse, when_text
        words = self.remind_entry.get().strip()
        if not words:
            return
        request = parse('remind me ' + words) or parse(words)
        if not request or request.get('action') != 'add':
            self.status.set('Try like this: "in 20 min to stretch" or "at 9pm to call Ali".')
            return
        item = self.app.planner.add(request['due'], request['label'], request['kind'], request.get('seconds'))
        self.remind_entry.delete(0, 'end')
        self.status.set(f'Reminder set {when_text(item["due"])}.')
        self.refresh_reminders()

    def refresh_reminders(self):
        """Redraw the list (only when it changed) and keep the countdowns ticking while the window is open."""
        from .planner import when_text
        try:
            if not self.window.winfo_exists():
                return
        except tk.TclError:
            return
        items = list(self.app.planner.items)
        key = [(r['id'], int(max(0, r['due'] - time.time()) // 30)) for r in items]
        if key != self.remind_shown:
            self.remind_shown = key
            for child in self.remind_list.winfo_children():
                child.destroy()
            if not items:
                tk.Label(self.remind_list, text='Nothing scheduled.', bg=PAPER, fg=MUTED, font=('Segoe UI', 10)).pack(anchor='w')
            for r in items[:10]:
                row = tk.Frame(self.remind_list, bg=PAPER_HI, highlightthickness=2, highlightbackground=INK)
                row.pack(fill='x', pady=3)
                icon = '⏱' if r.get('kind') == 'timer' else '◷'
                tk.Label(row, text=' ' + icon + ' ', bg=RED, fg=ON_RED, font=('Segoe UI Symbol', 11)).pack(side='left', fill='y')
                tk.Label(row, text=r.get('label') or ('timer' if r.get('kind') == 'timer' else 'reminder'), bg=PAPER_HI, fg=INK,
                         font=('Segoe UI Semibold', 10), anchor='w').pack(side='left', padx=8)
                tk.Label(row, text=when_text(r['due']), bg=PAPER_HI, fg=MUTED, font=('Segoe UI', 9)).pack(side='left')
                self.chip(row, '✕', lambda i=r['id']: (self.app.planner.remove(i), self.refresh_reminders())).pack(side='right', padx=4, pady=3)
        self.window.after(1000, self.refresh_reminders)

    # ---------- FOCUS ----------
    def build_focus(self):
        page = self.page('focus', 'FOCUS', 'work in rounds, Saber keeps watch')
        top = tk.Frame(page, bg=PAPER)
        top.pack(fill='x')
        self.focus_canvas = tk.Canvas(top, width=210, height=210, bg=PAPER, highlightthickness=0)
        self.focus_canvas.pack(side='left')
        side = tk.Frame(top, bg=PAPER)
        side.pack(side='left', fill='both', expand=True, padx=(18, 0))
        preset = self.app.settings.get('focus_preset') or [25, 5]
        self.focus_choice = tk.StringVar(value=f'{preset[0]}/{preset[1]}')
        self.label(side, 'ROUNDS')
        row = tk.Frame(side, bg=PAPER)
        row.pack(fill='x')
        chips = {}
        for work, rest in self.app.planner.FOCUS_PRESETS:
            value = f'{work}/{rest}'
            chip = self.chip(row, f'{work} work · {rest} rest', lambda v=value: (self.focus_choice.set(v), self.choose(chips, v)))
            chip.pack(side='top', anchor='w', pady=2)
            chips[value] = chip
        self.choose(chips, self.focus_choice.get() if self.focus_choice.get() in chips else '25/5')
        buttons = tk.Frame(side, bg=PAPER)
        buttons.pack(fill='x', pady=(12, 0))
        self.focus_start = self.chip(buttons, '▶  START', self.toggle_focus, accent=True, big=True)
        self.focus_start.pack(side='left')
        self.chip(buttons, '■ Stop', lambda: (self.app.planner.stop_focus(), self.status.set('Focus stopped.'))).pack(side='left', padx=8)
        self.focus_count = tk.Label(page, text='', bg=PAPER, fg=INK, font=('Segoe UI Black', 11, 'italic'), anchor='w')
        self.focus_count.pack(fill='x', pady=(12, 0))
        tk.Label(page, text='While a work round runs she stays quiet (no comments), never gets bored or falls asleep, '
                 'and her status shows FOCUS with the time left. At each break she rings and you earn a bit of her happiness.\n'
                 'Tip: Ctrl+Alt+S shows or hides Saber from anywhere.',
                 bg=PAPER, fg=MUTED, font=('Segoe UI', 9), wraplength=520, justify='left').pack(anchor='w', pady=(6, 0))
        self.draw_focus()

    def toggle_focus(self):
        planner = self.app.planner
        if planner.focus:
            planner.pause_focus()
            paused = planner.focus['paused'] is not None
            self.status.set('Paused.' if paused else 'Back to it.')
            return
        work, rest = (int(x) for x in self.focus_choice.get().split('/'))
        planner.start_focus(work, rest)
        self.status.set(f'Focus started: {work} minutes. I\'ll keep quiet.')

    def draw_focus(self):
        import math
        try:
            if not self.window.winfo_exists():
                return
        except tk.TclError:
            return
        planner = self.app.planner
        f = planner.focus
        c = self.focus_canvas
        c.delete('all')
        cx = cy = 105
        r = 88
        c.create_oval(cx - r + 6, cy - r + 6, cx + r + 6, cy + r + 6, fill=RED, outline='')
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=PAPER_HI, outline=INK, width=3)
        if f:
            total = (f['work'] if f['mode'] == 'work' else f['break']) * 60
            left = planner.focus_left()
            frac = max(0.0, min(1.0, left / total)) if total else 0
            c.create_arc(cx - r + 10, cy - r + 10, cx + r - 10, cy + r - 10, start=90, extent=-359.9 * frac, style='arc',
                         outline=RED if f['mode'] == 'work' else INK, width=14)
            c.create_text(cx, cy - 6, text=f'{int(left) // 60}:{int(left) % 60:02d}', fill=INK, font=('Segoe UI Black', 30, 'italic'))
            mode = ('WORK' if f['mode'] == 'work' else 'BREAK') + (' · PAUSED' if f['paused'] is not None else '')
            c.create_text(cx, cy + 32, text=mode, fill=RED if f['mode'] == 'work' else MUTED, font=('Bahnschrift SemiBold', 11))
            self.focus_start.configure(text='▶  RESUME' if f['paused'] is not None else '❚❚  PAUSE')
        else:
            c.create_text(cx, cy - 6, text='READY', fill=INK, font=('Segoe UI Black', 24, 'italic'))
            c.create_text(cx, cy + 26, text='pick rounds, press start', fill=MUTED, font=('Segoe UI', 9))
            self.focus_start.configure(text='▶  START')
        done = planner.sessions_today()
        self.focus_count.configure(text=f'Today: {done} round' + ('s' if done != 1 else '') + '  ' + '■ ' * min(done, 12))
        self.window.after(250, self.draw_focus)

    # ---------- RECORD PC AUDIO ----------
    def build_record(self):
        page = self.page('record', 'RECORD PC AUDIO', 'whatever your speakers play, saved as MP3')
        stage = tk.Frame(page, bg=PAPER)
        stage.pack(fill='x', pady=(6, 0))
        self.rec_canvas = tk.Canvas(stage, width=150, height=150, bg=PAPER, highlightthickness=0, cursor='hand2')
        self.rec_canvas.pack(side='left')
        self.rec_canvas.bind('<Button-1>', lambda e: self.toggle_record())
        info = tk.Frame(stage, bg=PAPER)
        info.pack(side='left', fill='both', expand=True, padx=(16, 0))
        self.rec_time = tk.Label(info, text='0:00', bg=PAPER, fg=INK, font=('Segoe UI Black', 34, 'italic'))
        self.rec_time.pack(anchor='w')
        self.rec_hint = tk.Label(info, text='Press the red button to start. Press again to stop and save.', bg=PAPER, fg=MUTED,
                                 font=('Segoe UI', 10), wraplength=360, justify='left')
        self.rec_hint.pack(anchor='w')
        self.meter = tk.Canvas(info, height=26, bg=PAPER, highlightthickness=0)
        self.meter.pack(fill='x', pady=(10, 0))
        self.label(page, 'QUALITY')
        self.record_quality = self.bitrate_row(page, 320)
        self.folder_row(page)
        self.rec_bar = self.bar(page)
        tk.Label(page, text='Records the default playback device (what you hear), not your mic. '
                 'Turn off Saber\'s own voice if you don\'t want her in the recording.',
                 bg=PAPER, fg=MUTED, font=('Segoe UI', 9), wraplength=520, justify='left').pack(anchor='w', pady=(10, 0))
        self.recording = None
        self.levels = [0.0] * 32
        self.draw_record_button()

    def draw_record_button(self):
        c = self.rec_canvas
        c.delete('all')
        on = self.recording is not None
        pulse = 1 + (0.06 * (1 + __import__('math').sin(time_now() * 6)) if on else 0)
        r = 56 * pulse
        c.create_oval(75 - r + 6, 75 - r + 6, 75 + r + 6, 75 + r + 6, fill=INK, outline='')
        c.create_oval(75 - r, 75 - r, 75 + r, 75 + r, fill=RED if not on else RED_DEEP, outline=INK, width=4)
        if on:
            c.create_rectangle(56, 56, 94, 94, fill=ON_RED, outline='')
            c.create_text(75, 122, text='STOP', fill=ON_RED, font=('Segoe UI Black', 9, 'italic'))
        else:
            c.create_oval(57, 57, 93, 93, fill=ON_RED, outline='')
            c.create_text(75, 122, text='REC', fill=ON_RED, font=('Segoe UI Black', 9, 'italic'))

    def draw_meter(self):
        m = self.meter
        m.delete('all')
        width = max(40, m.winfo_width())
        step = width / len(self.levels)
        for i, value in enumerate(self.levels):
            h = max(2, min(24, value * 24))
            m.create_rectangle(i * step + 1, 25 - h, i * step + step - 2, 25, fill=RED if value > 0.85 else INK, outline='')

    def toggle_record(self):
        if self.recording is not None:
            self.recording['stop'].set()
            self.rec_hint.configure(text='Saving…')
            return
        if self.busy:
            self.status.set('Wait for the current job to finish first.')
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime('%Y-%m-%d %H-%M-%S')
        wav = self.folder / f'.recording {stamp}.wav'
        mp3 = unique(self.folder / f'PC audio {stamp}.mp3')
        state = self.recording = {'stop': threading.Event(), 'start': time_now(), 'level': 0.0, 'error': None, 'seconds': 0}

        def level(value):
            state['level'] = value

        def run():
            try:
                state['seconds'] = record_desktop(wav, state['stop'], level)
            except Exception as error:
                state['error'] = str(error)
            state['stop'].set()
            state['done'] = True
        threading.Thread(target=run, daemon=True).start()
        self.status.set('Recording what your PC plays…')
        self.rec_hint.configure(text='Recording. Press the button again to stop and save.')

        def tick():
            if self.recording is not state:
                return
            seconds = int(time_now() - state['start'])
            self.rec_time.configure(text=f'{seconds // 60}:{seconds % 60:02d}')
            self.levels = self.levels[1:] + [state['level']]
            state['level'] *= 0.6
            try:
                self.draw_record_button()
                self.draw_meter()
            except tk.TclError:
                return
            if state.get('done'):
                self.recording = None
                self.draw_record_button()
                if state['error']:
                    self.status.set('Recording failed: ' + state['error'][:200])
                    self.rec_hint.configure(text='Something went wrong; see below.')
                    return
                self.save_recording(wav, mp3)
                return
            self.window.after(60, tick)
        tick()

    def save_recording(self, wav, mp3):
        rate = self.record_quality.get()

        def work(progress, note):
            note('Saving the recording as MP3…')
            try:
                transcode([wav], mp3, rate, lambda v: progress(v), None)
            except ImportError:
                kept = mp3.with_suffix('.wav')
                Path(wav).replace(kept)
                return kept
            Path(wav).unlink(missing_ok=True)
            return mp3

        def done(path):
            self.rec_hint.configure(text='Saved. Press the red button to record again.')
            self.status.set('Saved: ' + Path(path).name)
            self.open_folder(select=path)
        self.job(work, self.rec_bar, done, 'Saving…')

    def minimise(self):
        """Hide the window without stopping anything (a frameless window cannot use the taskbar minimise)."""
        self.minimised = True
        self.window.withdraw()
        try:
            self.app.notice.set('Tools is minimised' + (' and still working' if self.busy or self.recording is not None else '')
                                + '. Press TOOLS to bring it back.')
        except Exception:
            pass

    def restore(self):
        if getattr(self, 'minimised', False):
            self.minimised = False
            self.window.deiconify()
            self.window.lift()

    def close(self):
        if self.recording is not None:
            self.recording['stop'].set()
            self.status.set('Saving the recording first…')
            self.window.after(800, self.close)
            return
        self.cancel.set()
        self.window.destroy()


def time_now():
    import time as _time
    return _time.monotonic()


def open_tools(app):
    window = getattr(app, 'tools_window', None)
    try:
        if window and window.window.winfo_exists():
            window.minimised = False
            window.window.deiconify()
            window.window.lift()
            window.window.focus_force()
            return
    except tk.TclError:
        pass
    app.tools_window = ToolsWindow(app)
