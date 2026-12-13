"""Local Chatterbox voice server for Saber (runs inside tools/voice-clone/env, never inside Saber itself).

    python voice_server.py <port> <cuda|cpu>

GET  /health            -> {"ok": true, "device": ..., "loaded": [...]}
POST /tts  {text, out, ref?, language?, exaggeration?, cfg?, fast?}  -> {"ok": true, "out": path}
Models load on first use (the first run downloads them from Hugging Face).
"""
import json
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
WANT = sys.argv[2] if len(sys.argv) > 2 else 'cuda'

import torch  # noqa: E402
import torchaudio as ta  # noqa: E402

DEVICE = 'cuda' if WANT == 'cuda' and torch.cuda.is_available() else 'cpu'
if DEVICE == 'cuda':
    # New GPUs (e.g. RTX 50xx = sm_120) need a newer PyTorch; an older build can see the card but not run on it.
    major, minor = torch.cuda.get_device_capability()
    if f'sm_{major}{minor}' not in torch.cuda.get_arch_list():
        print(f'GPU sm_{major}{minor} is not supported by this PyTorch {torch.__version__}; using CPU. Run fix-voice-gpu.cmd.', flush=True)
        DEVICE = 'cpu'
models, lock = {}, threading.Lock()


def get(kind):
    if kind not in models:
        print('loading', kind, 'on', DEVICE, flush=True)
        if kind == 'turbo':
            from chatterbox.tts_turbo import ChatterboxTurboTTS
            models[kind] = ChatterboxTurboTTS.from_pretrained(device=DEVICE)
        elif kind == 'en':
            from chatterbox.tts import ChatterboxTTS
            models[kind] = ChatterboxTTS.from_pretrained(device=DEVICE)
        else:
            from chatterbox.mtl_tts import ChatterboxMultilingualTTS
            try:
                models[kind] = ChatterboxMultilingualTTS.from_pretrained(device=DEVICE, t3_model='v3')
            except TypeError:
                models[kind] = ChatterboxMultilingualTTS.from_pretrained(device=DEVICE)
    return models[kind]


def synth(req):
    text = str(req['text'])[:1200]
    ref = req.get('ref') or None
    language = req.get('language') or 'en'
    style = {'exaggeration': float(req.get('exaggeration', 0.5)), 'cfg_weight': float(req.get('cfg', 0.5))}
    if language != 'en':
        model = get('mtl')
        run = lambda **k: model.generate(text, language_id=language, audio_prompt_path=ref, **k)
    elif ref and req.get('fast', True) and 'turbo-failed' not in models:
        try:
            model = get('turbo')                  # fastest English clone; needs a reference clip
            run = lambda **k: model.generate(text, audio_prompt_path=ref, **k)
        except Exception as error:                # older chatterbox without Turbo: use the standard model
            print('turbo unavailable:', error, flush=True)
            models['turbo-failed'] = True
            return synth(dict(req, fast=False))
    else:
        model = get('en')
        run = lambda **k: model.generate(text, audio_prompt_path=ref, **k) if ref else model.generate(text, **k)
    with lock, torch.inference_mode():
        try:
            wav = run(**style)
        except TypeError:                          # a model without the style options
            wav = run()
    audio = wav.detach().cpu()
    try:
        import soundfile
        soundfile.write(req['out'], audio.squeeze(0).numpy() if audio.dim() > 1 else audio.numpy(), model.sr)
    except Exception:
        ta.save(req['out'], audio if audio.dim() > 1 else audio.unsqueeze(0), model.sr)
    return req['out']


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith('/health'):
            self.reply(200, {'ok': True, 'device': DEVICE, 'loaded': [k for k in models if k != 'turbo-failed']})
        else:
            self.reply(404, {'error': 'not found'})

    def do_POST(self):
        try:
            req = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
            if self.path.startswith('/quit'):      # Saber turned her voice off: exit and free the model's memory
                self.reply(200, {'ok': True})
                import os, time
                threading.Thread(target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True).start()
                return
            if self.path.startswith('/tts'):
                self.reply(200, {'ok': True, 'out': synth(req)})
            else:
                self.reply(404, {'error': 'not found'})
        except Exception as error:
            traceback.print_exc()
            message = str(error)
            if 'out of memory' in message.lower():
                message = 'The GPU is out of memory. Switch the voice device to CPU in Settings, or use a smaller chat model.'
            self.reply(500, {'error': message[:400]})

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    print('voice server on', PORT, 'device', DEVICE, flush=True)
    ThreadingHTTPServer(('127.0.0.1', PORT), Handler).serve_forever()
