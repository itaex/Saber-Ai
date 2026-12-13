"""Explicit model identities keep unrelated GGUF files from being mixed up."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CUSTOM_MODEL = 'saber-qwen3.5-4b-uncensored'
CUSTOM_FILE = 'Qwen3.5-4B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf'
MODEL_CHOICES = ('saber-local-vision', 'qwen3.5:9b', 'qwen3.5:4b', CUSTOM_MODEL)
ORIGINAL_FILE = 'Qwen3.5-9B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf'

def downloaded_models():
    import json
    path=ROOT/'data/downloaded-models.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}

def model_choices():
    return tuple(dict.fromkeys((*MODEL_CHOICES,*downloaded_models())))

def add_downloaded_model(path, projector=None):
    import hashlib,json,re
    path=Path(path).resolve()
    def validate(file):
        with file.open('rb') as stream:
            if stream.read(4)!=b'GGUF':raise ValueError('Choose a GGUF model file.')
    validate(path)
    if projector and Path(projector).resolve()==path:
        projector=None   # the model file itself is not a vision projector
    if projector:validate(Path(projector))
    # Ollama rejects long names: keep the whole name well under its limit.
    name='saber-import-'+re.sub('[^a-z0-9]+','-',path.stem.lower()).strip('-')[:40].strip('-')
    name+='-'+hashlib.sha256(str(path).encode()).hexdigest()[:8]
    models=downloaded_models()
    models[name]={'path':str(path),'projector':str(Path(projector).resolve()) if projector else None}
    target=ROOT/'data/downloaded-models.json';target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(models,indent=2),encoding='utf-8')
    return name

def ensure_downloaded_model(session,port,name,context,notify):
    import hashlib
    profile=downloaded_models()[name]
    url=f'http://127.0.0.1:{port}'
    shown=session.post(url+'/api/show',json={'model':name},timeout=20)
    if shown.ok:return
    notify('Importing downloaded model — first use only…')
    paths={'model.gguf':Path(profile['path'])}
    if not paths['model.gguf'].is_file():
        raise RuntimeError(f'Model file not found: {paths["model.gguf"]}. Add it again in Settings → Model & vision.')
    projector=profile.get('projector')
    if projector and Path(projector).is_file() and Path(projector).resolve()!=paths['model.gguf'].resolve():
        paths['mmproj.gguf']=Path(projector)
    files={}
    for label,path in paths.items():
        with path.open('rb') as stream:digest='sha256:'+hashlib.file_digest(stream,'sha256').hexdigest()
        check=session.head(url+'/api/blobs/'+digest,timeout=20)
        if check.status_code==404:
            with path.open('rb') as stream:session.post(url+'/api/blobs/'+digest,data=stream,timeout=600).raise_for_status()
        else:check.raise_for_status()
        files[label]=digest
    result=session.post(url+'/api/create',json={'model':name,'files':files,'parameters':{'num_ctx':context},'stream':False},timeout=600)
    if not result.ok:raise RuntimeError('This model could not be imported by the installed runtime: '+result.text[:500])
    if result.json().get('error'):raise RuntimeError(result.json()['error'])


def custom_files():
    """Use the installed 4B vision encoder, never the original 9B projector."""
    import json
    model = ROOT / 'model' / CUSTOM_FILE
    manifest = ROOT / 'model/ollama/manifests/registry.ollama.ai/library/qwen3.5/4b'
    if not model.is_file():
        raise RuntimeError(f'Place {CUSTOM_FILE} in the model folder.')
    if not manifest.is_file():
        raise RuntimeError('Install qwen3.5:4b first; its 4B vision encoder is required.')
    layers = json.loads(manifest.read_text(encoding='utf-8'))['layers']
    layer = next((x for x in layers if x.get('mediaType') == 'application/vnd.ollama.image.projector'), None)
    if not layer:
        raise RuntimeError('The installed Qwen 4B model has no vision encoder.')
    projector = ROOT / 'model/ollama/blobs' / layer['digest'].replace(':', '-')
    if not projector.is_file():
        raise RuntimeError('The installed Qwen 4B vision encoder is missing.')
    return {'model.gguf': model, 'mmproj.gguf': projector}


def ensure_custom_model(session, port, context, notify):
    import hashlib
    url = f'http://127.0.0.1:{port}'
    shown = session.post(url + '/api/show', json={'model': CUSTOM_MODEL}, timeout=20)
    if shown.ok and 'vision' in shown.json().get('capabilities', []):
        return
    notify('Preparing your downloaded 4B model and vision encoder…')
    files = {}
    for name, path in custom_files().items():
        with path.open('rb') as stream:
            digest = 'sha256:' + hashlib.file_digest(stream, 'sha256').hexdigest()
        check = session.head(url + '/api/blobs/' + digest, timeout=20)
        if check.status_code == 404:
            with path.open('rb') as stream:
                session.post(url + '/api/blobs/' + digest, data=stream, timeout=600).raise_for_status()
        else:
            check.raise_for_status()
        files[name] = digest
    result = session.post(url + '/api/create', json={'model': CUSTOM_MODEL,
        'files': files, 'parameters': {'num_ctx': context}, 'stream': False}, timeout=600)
    result.raise_for_status()
    if result.json().get('error'):
        raise RuntimeError(result.json()['error'])


# ---- llama.cpp runtimes (CUDA / Vulkan): models are plain GGUF files ----
DEFAULT_CUDA_DIR = str(ROOT / 'LLama-cuda')   # or set the folder in Settings → Model & vision
RUNTIMES = {'ollama': 'Ollama', 'llama-cuda': 'llama.cpp CUDA', 'llama-vulkan': 'llama.cpp Vulkan', 'api': 'Cloud API (key)'}


def runtime_folder(settings):
    if settings.get('runtime') == 'llama-cuda':
        folder = Path(settings.get('llama_cuda_dir') or DEFAULT_CUDA_DIR)
        if (folder / 'llama-server.exe').is_file() or not (ROOT / 'LLama' / 'llama-server.exe').is_file():
            return folder
        # the CUDA folder is gone (moved PC / folder): the bundled Vulkan build still runs the model
    return ROOT / 'LLama'


def _relocated(path):
    """A saved absolute path whose file is gone: use the file of the same name in this project's model folder.

    Imported models remember where they were on the day they were added; after the project folder is copied or
    moved those paths point at the old place and the model 'needs attention'."""
    path = Path(path)
    if path.is_file():
        return path
    for folder in (ROOT / 'model', ROOT / 'model' / 'image'):
        local = folder / path.name
        if local.is_file():
            return local
    return path


def _matching_projector(model):
    """mmproj file next to the model whose name contains the model's family+size,
    e.g. Qwen3.6-35B-A3B-UD-Q4_K_S.gguf -> mmproj-Qwen3.6-35B-A3B-F16.gguf."""
    parts = model.stem.split('-')
    for length in (3, 2):
        key = '-'.join(parts[:length]).casefold()
        if len(parts) < length:
            continue
        for candidate in sorted(model.parent.glob('mmproj*.gguf')):
            if key in candidate.name.casefold():
                return candidate
    return None


def llama_choices():
    """name -> (gguf path, projector path or None)."""
    found = {}
    for path in sorted((ROOT / 'model').glob('*.gguf')):
        if not path.name.casefold().startswith('mmproj'):
            projector = _matching_projector(path)
            if projector is None and path.name == CUSTOM_FILE:
                # The 4B's vision encoder only exists inside Ollama's store (qwen3.5:4b).
                try:
                    projector = custom_files()['mmproj.gguf']
                except Exception:
                    projector = None
            found[path.name] = (path, projector)
    for name, profile in downloaded_models().items():
        path = _relocated(profile['path'])
        projector = _relocated(profile['projector']) if profile.get('projector') else None
        if projector is None or not projector.is_file():
            projector = _matching_projector(path) or _matching_projector(ROOT / 'model' / path.name) or projector
        found[name] = (path, projector)
    return found


def is_moe(path):
    import re
    return bool(re.search(r'-A\d+(?:\.\d+)?B', Path(path).name, re.I))
