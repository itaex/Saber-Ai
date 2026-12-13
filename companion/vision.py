"""Import the supplied model and its matching projector through Ollama's API."""
import hashlib
from .backend import ROOT, DATA, load_json, save_json


def ensure_model(session, port, base_model, context_size, notify):
    url=f'http://127.0.0.1:{port}'
    name=base_model+'-vision'
    shown=session.post(url+'/api/show',json={'model':name},timeout=20)
    if shown.ok and 'vision' in shown.json().get('capabilities',[]):
        return name
    projector=ROOT/'model/mmproj-Qwen3.5-9B-Uncensored-HauhauCS-Aggressive-BF16.gguf'
    from .models import ORIGINAL_FILE
    models=[ROOT/'model'/ORIGINAL_FILE]
    if not projector.is_file() or not models[0].is_file():
        raise RuntimeError('The matching model and vision projector must be in model/.')
    notify('Preparing your vision projector…')
    cache=load_json(DATA/'model-digests.json',{})
    files={}
    for path in (models[0],projector):
        stat=path.stat()
        signature=f'{stat.st_size}:{stat.st_mtime_ns}'
        old=cache.get(path.name,{})
        digest=old.get('digest') if old.get('signature')==signature else None
        if not digest:
            with path.open('rb') as stream:
                digest='sha256:'+hashlib.file_digest(stream,'sha256').hexdigest()
            cache[path.name]={'signature':signature,'digest':digest}
            save_json(DATA/'model-digests.json',cache)
        check=session.head(url+'/api/blobs/'+digest,timeout=15)
        if check.status_code==404:
            with path.open('rb') as stream:
                uploaded=session.post(url+'/api/blobs/'+digest,data=stream,timeout=600)
                uploaded.raise_for_status()
        else:
            check.raise_for_status()
        files[path.name]=digest
    response=session.post(url+'/api/create',json={'model':name,'files':files,
                          'parameters':{'num_ctx':context_size},'stream':False},timeout=600)
    response.raise_for_status()
    if response.json().get('error'):
        raise RuntimeError(response.json()['error'])
    shown=session.post(url+'/api/show',json={'model':name},timeout=20)
    shown.raise_for_status()
    if 'vision' not in shown.json().get('capabilities',[]):
        raise RuntimeError('The runtime did not recognize the supplied vision projector.')
    return name
