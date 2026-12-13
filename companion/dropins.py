"""Drop-in setup: drag a file onto Saber (or put a model in her model folder) and she sets it up herself.

  chat model   .gguf (Qwen, Llama, Gemma...)      -> registered and made her brain
  vision file  mmproj*.gguf                         -> paired with her model so she can read the screen
  image model  .safetensors / .ckpt / Flux-SD .gguf -> handled by the IMAGINE studio
  voice sample .mp3 / .wav / .flac / .ogg / .m4a    -> her cloned speaking voice, or a voice line she plays
"""
import json
import struct
from pathlib import Path

from .models import ROOT, add_downloaded_model, downloaded_models, _matching_projector

MODEL_DIR = ROOT / 'model'
AUDIO = ('.mp3', '.wav', '.flac', '.ogg', '.m4a')
IMAGE_ARCH = {'flux', 'sd', 'sd1', 'sd2', 'sd3', 'sdxl', 'stable-diffusion', 'wan', 'qwen_image', 'hunyuan',
              'hunyuan-video', 'ltxv', 'chroma', 'lumina2', 'hidream', 'cosmos', 'aura'}


def gguf_architecture(path):
    """Read general.architecture from a GGUF header without loading the model ('' when unknown)."""
    sizes = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
    try:
        with open(path, 'rb') as f:
            if f.read(4) != b'GGUF':
                return ''
            version, = struct.unpack('<I', f.read(4))
            if version < 2:
                return ''
            _tensors, count = struct.unpack('<QQ', f.read(16))

            def string():
                length, = struct.unpack('<Q', f.read(8))
                return f.read(length).decode('utf-8', 'replace')

            def skip(kind):
                if kind == 8:
                    string()
                elif kind == 9:
                    inner, n = struct.unpack('<IQ', f.read(12))
                    if inner == 8:
                        for _ in range(n):
                            string()
                    else:
                        f.seek(sizes[inner] * n, 1)
                else:
                    f.seek(sizes[kind], 1)

            for _ in range(min(count, 64)):
                key = string()
                kind, = struct.unpack('<I', f.read(4))
                if key == 'general.architecture' and kind == 8:
                    return string().strip().lower()
                skip(kind)
    except (OSError, struct.error, KeyError):
        pass
    return ''


def kind(path):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in AUDIO:
        return 'voice'
    if suffix in ('.safetensors', '.ckpt'):
        return 'image'
    if suffix != '.gguf':
        return 'other'
    arch = gguf_architecture(path)
    if path.name.lower().startswith('mmproj') or arch in ('clip', 'mmproj'):
        return 'projector'
    if arch in IMAGE_ARCH:
        return 'image'
    return 'chat'


def registered_name(path):
    """The name a model file is registered under, or None."""
    target = str(Path(path).resolve()).casefold()
    for name, profile in downloaded_models().items():
        if str(Path(profile.get('path', '')).resolve()).casefold() == target:
            return name
    return None


def set_projector(name, projector):
    models = downloaded_models()
    models[name]['projector'] = str(Path(projector).resolve())
    (ROOT / 'data/downloaded-models.json').write_text(json.dumps(models, indent=2), encoding='utf-8')


def adopt(model=None, projector=None, current=None):
    """Register a chat model and/or vision file. Returns (model name, has vision)."""
    if model:
        model = Path(model)
        projector = projector or _matching_projector(model)
        name = registered_name(model)
        if name and projector:
            set_projector(name, projector)
        elif not name:
            name = add_downloaded_model(model, projector)
    else:   # a vision file on its own: give it to the model she is using now
        name = current if current in downloaded_models() else None
        if not name:
            raise ValueError('Drop the chat model first (or together with this vision file).')
        set_projector(name, projector)
    profile = downloaded_models()[name]
    return name, bool(profile.get('projector'))


def new_models_in_folder():
    """Chat models put in the model folder that Saber does not know yet."""
    if not MODEL_DIR.is_dir():
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        (MODEL_DIR / 'PUT MODELS HERE.txt').write_text(
            'Put a chat model (.gguf, e.g. Qwen or Llama) in this folder and start Saber: she sets it up herself.\n'
            'Add its vision file (mmproj-....gguf) here too if you want her to read your screen.\n'
            'You can also just drag the file onto Saber.\n', encoding='utf-8')
        return []
    found = []
    for path in sorted(MODEL_DIR.glob('*.gguf')):
        if kind(path) == 'chat' and not registered_name(path):
            found.append(path)
    return found
