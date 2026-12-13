"""IMAGINE: local image generation (stable-diffusion.cpp sd-cli) with model profiles you can add in the studio."""
from pathlib import Path
import os,queue,subprocess,threading,time,uuid
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from .backend import ROOT,DATA,HIDDEN,load_json,save_json

INK='#0b0b0f';GOLD='#ff2a3c';WHITE='#f2ede4'
CONFIG=DATA/'image-models.json'

def load_profiles():
    base=ROOT/'model/image'
    exe=next((ROOT/'tools/image').rglob('sd-cli.exe'),ROOT/'tools/image/sd-cli.exe')
    default={'selected':'Qwen Image 2.1 UC','engine':str(exe),'models':{'Qwen Image 2.1 UC':{
        'diffusion':str(base/'qwen-image-2.1-UC-Q5_K_M.gguf'),
        'encoder':str(base/'Qwen3VL-8B-Instruct-Q4_K_M.gguf'),
        'vae':str(base/'qwen_image_2.1_vae_bf16.safetensors')}}}
    return load_json(CONFIG,default)

# Model families the engine (stable-diffusion.cpp sd-cli) understands, and which files each needs.
FAMILIES={
    'qwen':('Qwen Image (diffusion + Qwen-VL encoder + VAE)',('diffusion','encoder','vae')),
    'llm':('Z-Image / other LLM-encoder models (diffusion + encoder + VAE)',('diffusion','encoder','vae')),
    'flux':('Flux (diffusion + CLIP-L + T5-XXL + VAE)',('diffusion','clip_l','t5xxl','vae')),
    'checkpoint':('SD 1.5 / SDXL checkpoint (one file, VAE optional)',('diffusion',)),
}
FILE_LABELS={'diffusion':'Model / diffusion weights','encoder':'Text encoder (LLM)','vae':'VAE',
             'clip_l':'CLIP-L text encoder','t5xxl':'T5-XXL text encoder'}


def family(profile):
    """Older profiles have no 'type': Qwen if it has an encoder, otherwise a single-file checkpoint."""
    kind=profile.get('type')
    if kind in FAMILIES:return kind
    return 'qwen' if profile.get('encoder') else 'checkpoint'


def missing_files(config,name):
    profile=config['models'].get(name,{})
    needed=[('engine',config.get('engine',''))]+[(key,profile.get(key,'')) for key in FAMILIES[family(profile)][1]]
    return [key for key,path in needed if not path or not Path(path).is_file()]


def command(config,name,prompt,output,width=512,height=512,steps=20,negative='',seed=-1):
    if not prompt.strip():raise ValueError('Describe the picture you want first.')
    if len(prompt)>6000:raise ValueError('Keep the image description under 6000 characters.')
    if width%32 or height%32 or not 256<=width<=1024 or not 256<=height<=1024:raise ValueError('Choose dimensions from 256 to 1024 in multiples of 32.')
    if not 1<=steps<=60:raise ValueError('Steps must be from 1 to 60.')
    profile=config['models'][name]
    for key in missing_files(config,name):
        label='Image engine' if key=='engine' else FILE_LABELS[key]
        raise ValueError(label+' is missing. Pick it with ✎ EDIT next to the model.')
    kind=family(profile)
    fast=any(w in (profile.get('diffusion','')+name).lower() for w in ('turbo','schnell','lightning','lcm'))
    if fast:steps=min(steps,8 if 'schnell' not in (profile.get('diffusion','')+name).lower() else 4)
    args=[config['engine']]
    if kind=='checkpoint':
        args+=['-m',profile['diffusion']]+(['--vae',profile['vae']] if profile.get('vae') and Path(profile['vae']).is_file() else [])
        args+=['--cfg-scale','7','--sampling-method','euler_a']
    elif kind=='flux':
        args+=['--diffusion-model',profile['diffusion'],'--clip_l',profile['clip_l'],'--t5xxl',profile['t5xxl'],
               '--vae',profile['vae'],'--cfg-scale','1.0','--sampling-method','euler','--clip-on-cpu']
    else:
        args+=['--diffusion-model',profile['diffusion'],'--llm',profile['encoder'],'--vae',profile['vae'],
               '--cfg-scale',('1.0' if fast else '2.5' if '2.5' in profile.get('encoder','') else '6' if kind=='qwen' else '4'),
               '--sampling-method','euler','--backend','te=cpu,vae=cpu']
        if kind=='qwen' and '2.5' in profile.get('encoder',''):args+=['--flow-shift','3']
        elif kind=='qwen':args+=['--model-args','qwen_image_2_1_prefix_cache=false']
    args+=['-p',prompt,'-W',str(width),'-H',str(height),'--steps',str(steps),'--offload-to-cpu','--vae-tiling','-o',str(output)]
    if negative.strip():args+=['-n',negative.strip()[:2000]]
    if seed is not None and int(seed)>=0:args+=['-s',str(int(seed))]
    return args


# ---------- auto-detect: pick one model file, Saber fills in the rest ----------
def _gguf_architecture(path):
    """general.architecture from a GGUF header (None if absent or unreadable). Never reads more than the header."""
    import struct
    import time as _time
    sizes={0:1,1:1,2:2,3:2,4:4,5:4,6:4,7:1,10:8,11:8,12:8}
    deadline=_time.monotonic()+2.0
    try:
        size=Path(path).stat().st_size
        with open(path,'rb') as f:
            if f.read(4)!=b'GGUF':return None
            struct.unpack('<I',f.read(4))
            _tensors,kvs=struct.unpack('<QQ',f.read(16))
            if kvs>100000:return None
            def length():
                n,=struct.unpack('<Q',f.read(8))
                if n>(1<<26) or f.tell()+n>size:raise ValueError('bad length')
                return n
            for _ in range(kvs):
                if _time.monotonic()>deadline:return None
                key=f.read(length()).decode('utf-8','replace')
                kind,=struct.unpack('<I',f.read(4))
                if kind==8:
                    value=f.read(length())
                    if key=='general.architecture':return value.decode('utf-8','replace').lower()
                elif kind in sizes:
                    f.seek(sizes[kind],1)
                elif kind==9:
                    inner,count=struct.unpack('<IQ',f.read(12))
                    if count>(1<<26):return None
                    if inner in sizes:
                        f.seek(sizes[inner]*count,1)
                    elif inner==8:
                        for _ in range(count):
                            f.seek(length(),1)
                            if _time.monotonic()>deadline:return None
                    else:
                        return None      # nested arrays: not worth it, fall back to the file name
                else:
                    return None
                if f.tell()>size:return None
    except Exception:
        return None
    return None


def gguf_tensor_names(path, limit=25):
    """First tensor names in a GGUF (shows which layout the model uses, for diagnosing 'unknown model')."""
    import struct
    sizes={0:1,1:1,2:2,3:2,4:4,5:4,6:4,7:1,10:8,11:8,12:8}
    names=[]
    try:
        with open(path,'rb') as f:
            if f.read(4)!=b'GGUF':return names
            f.read(4)
            tensors,kvs=struct.unpack('<QQ',f.read(16))
            def length():
                n,=struct.unpack('<Q',f.read(8))
                if n>(1<<26):raise ValueError
                return n
            for _ in range(min(kvs,100000)):
                f.seek(length(),1)
                kind,=struct.unpack('<I',f.read(4))
                if kind==8:f.seek(length(),1)
                elif kind in sizes:f.seek(sizes[kind],1)
                elif kind==9:
                    inner,count=struct.unpack('<IQ',f.read(12))
                    if inner in sizes:f.seek(sizes[inner]*count,1)
                    elif inner==8:
                        for _ in range(count):f.seek(length(),1)
                    else:return names
                else:return names
            for _ in range(min(tensors,limit)):
                names.append(f.read(length()).decode('utf-8','replace'))
                dims,=struct.unpack('<I',f.read(4))
                f.seek(8*dims+4+8,1)
    except Exception:
        pass
    return names


ENGINE_API = 'https://api.github.com/repos/leejet/stable-diffusion.cpp/releases/latest'


def update_engine(progress=None):
    """Fetch the newest official stable-diffusion.cpp Windows (Vulkan) build into tools/image (old one kept as tools/image-old)."""
    import json as _json, shutil, urllib.request, zipfile
    request = urllib.request.Request(ENGINE_API, headers={'User-Agent': 'Saber-Companion', 'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(request, timeout=30) as response:
        release = _json.loads(response.read())
    assets = [a for a in release.get('assets', []) if a['name'].lower().endswith('.zip') and 'win' in a['name'].lower()]
    pick = next((a for a in assets if 'vulkan' in a['name'].lower() and 'x64' in a['name'].lower()), None) or \
           next((a for a in assets if 'vulkan' in a['name'].lower()), None)
    if not pick:
        raise RuntimeError('No Windows Vulkan build in the latest engine release.')
    folder = ROOT / 'tools'
    zpath = folder / ('engine-' + pick['name'])
    with urllib.request.urlopen(urllib.request.Request(pick['browser_download_url'], headers={'User-Agent': 'Saber-Companion'}), timeout=60) as response, open(zpath, 'wb') as out:
        total = int(response.headers.get('Content-Length') or pick.get('size') or 0)
        done = 0
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
    staging = folder / 'image-new'
    shutil.rmtree(staging, ignore_errors=True)
    with zipfile.ZipFile(zpath) as archive:
        archive.extractall(staging)
    exe = next(staging.rglob('sd-cli.exe'), None) or next(staging.rglob('sd.exe'), None)
    if exe is None:
        raise RuntimeError('The download did not contain sd-cli.exe.')
    old = folder / 'image-old'
    shutil.rmtree(old, ignore_errors=True)
    current = folder / 'image'
    if current.exists():
        current.rename(old)
    exe.parent.rename(current) if exe.parent != staging else staging.rename(current)
    shutil.rmtree(staging, ignore_errors=True)
    zpath.unlink(missing_ok=True)
    new_exe = next(current.rglob(exe.name))
    config = load_profiles()
    config['engine'] = str(new_exe)
    save_json(CONFIG, config)
    return release.get('tag_name', '?'), new_exe


def _safetensors_keys(path):
    import json,struct
    try:
        with open(path,'rb') as f:
            n,=struct.unpack('<Q',f.read(8))
            if n>100_000_000:return []
            return [k for k in json.loads(f.read(n)) if k!='__metadata__']
    except Exception:
        return []


def detect_kind(path):
    """Best guess of what a file is: a model family ('qwen', 'llm', 'flux', 'checkpoint'), or a helper ('vae', 'encoder', ...)."""
    p=Path(path);name=p.name.lower().replace('-','_').replace(' ','_')
    arch=_gguf_architecture(p) if p.suffix.lower()=='.gguf' else None
    keys=_safetensors_keys(p) if p.suffix.lower()=='.safetensors' else []
    joined=' '.join(keys[:4000])
    # helper files picked by mistake
    if 'vae' in name or ('decoder.conv_in' in joined and 'diffusion_model' not in joined and 'double_blocks' not in joined):return 'vae'
    if 'clip_l' in name or 'clip_l' in joined:return 'clip_l'
    if 't5' in name and 'xxl' in name:return 't5xxl'
    try:
        trace('detect', p.name, 'arch=', arch)
    except Exception:
        pass
    # the file's own tensor layout beats its name: language-model layouts are text encoders, whatever they are called
    if p.suffix.lower()=='.gguf':
        names=gguf_tensor_names(p,12)
        if any(n=='token_embd.weight' or n.startswith('blk.') for n in names):return 'encoder'
    # diffusion models by name first: some image-model GGUFs carry a text-model architecture tag
    if ('qwen' in name and 'image' in name) or (arch or '').startswith('qwen_image'):return 'qwen'
    if 'z_image' in name or 'zimage' in name or 'lumina' in name or arch in ('z_image','lumina2'):return 'llm'
    if 'flux' in name or 'chroma' in name or 'double_blocks' in joined or arch=='flux':return 'flux'
    if any(w in name for w in ('sdxl','sd_xl','sd15','sd_1.5','v1_5','pony','illustrious','noob','realvis','juggernaut','dreamshaper')):
        return 'checkpoint'
    # text encoders (picked by mistake)
    if arch in ('qwen2vl','qwen25vl','qwen3vl','qwen3','qwen2','llama','gemma3') or ('model.layers.0' in joined and 'diffusion' not in joined):
        return 'encoder'
    return 'checkpoint'


def find_companions(path,kind):
    """Look next to the model (and in model/image) for the encoder / VAE / CLIP / T5 it needs."""
    model=Path(path)
    folders=[]
    for folder in (model.parent,ROOT/'model/image',ROOT/'model',model.parent.parent):
        if folder.is_dir() and folder not in folders:folders.append(folder)
    files=[f for folder in folders for f in folder.iterdir() if f.is_file() and f.suffix.lower() in ('.gguf','.safetensors') and f!=model]
    stem=model.name.lower()
    def best(test,prefer=()):
        scored=[]
        for f in files:
            n=f.name.lower().replace('-','_')
            if not test(n):continue
            score=sum(3 for word in prefer if word in n)+(2 if f.parent==model.parent else 0)
            scored.append((score,-len(n),f))
        return str(max(scored)[2]) if scored else ''
    found={}
    family_word='qwen' if kind=='qwen' else 'flux' if kind=='flux' else 'sdxl' if 'xl' in stem else ''
    if kind in ('qwen','llm','flux') or kind=='checkpoint':
        found['vae']=best(lambda n:'vae' in n or n in ('ae.safetensors','ae.gguf'),(family_word,'image' if kind=='qwen' else 'ae'))
    if kind=='qwen':
        found['encoder']=best(lambda n:'qwen' in n and 'image' not in n and 'vae' not in n,('vl','instruct'))
    elif kind=='llm':
        found['encoder']=best(lambda n:any(w in n for w in ('qwen','gemma','llama')) and 'vae' not in n and 'image' not in n,('qwen3','4b'))
    elif kind=='flux':
        found['clip_l']=best(lambda n:'clip_l' in n or 'clip.l' in n,())
        found['t5xxl']=best(lambda n:'t5' in n,('xxl','fp8','q8'))
    if kind=='checkpoint':   # an SD/SDXL VAE only; never borrow a Qwen / Flux / Z-Image one
        found['vae']=best(lambda n:'vae' in n and not any(w in n for w in ('qwen','flux','z_image','wan')),('sdxl' if 'xl' in stem else 'sd',))
        if not found['vae']:found.pop('vae')
    return found


# Helper files Saber can fetch by herself from Hugging Face (the ones stable-diffusion.cpp's docs point to).
HF = 'https://huggingface.co/{repo}/resolve/main/{file}'
DOWNLOADS = {
    'flux': {'vae': ('black-forest-labs/FLUX.1-schnell', 'ae.safetensors', 335),
             'clip_l': ('comfyanonymous/flux_text_encoders', 'clip_l.safetensors', 246),
             't5xxl': ('comfyanonymous/flux_text_encoders', 't5xxl_fp16.safetensors', 9790)},
    'llm': {'vae': ('black-forest-labs/FLUX.1-schnell', 'ae.safetensors', 335),
            'encoder': ('unsloth/Qwen3-4B-Instruct-2507-GGUF', 'Qwen3-4B-Instruct-2507-Q4_K_M.gguf', 2500)},
    'qwen': {'vae': ('Comfy-Org/Qwen-Image_ComfyUI', 'split_files/vae/qwen_image_vae.safetensors', 254),
             'encoder': ('mradermacher/Qwen2.5-VL-7B-Instruct-GGUF', 'Qwen2.5-VL-7B-Instruct.Q4_K_M.gguf', 4680)},
}


def fetch_file(repo, name, folder, progress=None, cancel=None):
    """Download one file from Hugging Face into folder (resumes nothing, writes .part then renames)."""
    import urllib.request
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / Path(name).name
    if target.is_file():
        return target
    part = target.with_suffix(target.suffix + '.part')
    request = urllib.request.Request(HF.format(repo=repo, file=name), headers={'User-Agent': 'Saber-Companion'})
    with urllib.request.urlopen(request, timeout=60) as response, open(part, 'wb') as out:
        total = int(response.headers.get('Content-Length') or 0)
        done = 0
        while True:
            if cancel is not None and cancel.is_set():
                out.close()
                part.unlink(missing_ok=True)
                raise RuntimeError('Download stopped.')
            chunk = response.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    part.replace(target)
    return target


def profile_from_file(path):
    """What Saber knows from one dropped file: (kind, profile with what was found, missing keys)."""
    kind = detect_kind(path)
    if kind not in FAMILIES:
        return kind, None, []
    profile = {'type': kind, 'diffusion': str(path)}
    profile.update({k: v for k, v in find_companions(path, kind).items() if v})
    missing = [k for k in FAMILIES[kind][1] if k != 'diffusion' and not (profile.get(k) and Path(profile[k]).is_file())]
    return kind, profile, missing


class EngineCrash(RuntimeError):
    """sd-cli died without output (its buffered log is lost when it crashes)."""


CRASH_CODES={0xC0000005:'memory access crash, usually not enough free GPU/system memory',
             0xC0000409:'aborted, usually out of memory',0xE06D7363:'unhandled error, usually out of memory',
             0xC0000017:'out of memory',0xC0000135:'a DLL next to sd-cli.exe is missing',
             0xC000001D:'this CPU cannot run this engine build',0xC00000FD:'stack overflow',
             0xC0000142:'the engine could not start (Windows DLL initialisation failed)',
             0xC0E90002:'Windows blocked the engine (Smart App Control / Code Integrity blocks unsigned files). '
                        'Unblock the files in tools/image or check Windows Security → App & browser control'}


def generate(arguments,output,cancel,status,timeout=1200):
    DATA.mkdir(exist_ok=True);output.parent.mkdir(exist_ok=True,parents=True)
    logpath=output.with_suffix('.log')
    with logpath.open('wb') as log:
        process=subprocess.Popen(arguments,stdout=log,stderr=subprocess.STDOUT,cwd=ROOT,creationflags=HIDDEN)
        try:
            start=time.monotonic()
            while process.poll() is None:
                if cancel.wait(.2):raise RuntimeError('Image generation stopped.')
                if time.monotonic()-start>timeout:raise RuntimeError('Image generation timed out. Try a smaller size or fewer steps.')
            if process.returncode:
                code=process.returncode&0xFFFFFFFF
                tail=logpath.read_text(encoding='utf-8',errors='replace')[-1200:]
                meaning=CRASH_CODES.get(code,'')
                with logpath.open('a',encoding='utf-8') as note:
                    note.write(f'\n[saber] engine exit code {code:#010x} {meaning}\n')
                if not tail.strip():
                    raise EngineCrash(f'The image engine crashed before it could write anything (exit code {code:#010x}'
                                      +(f': {meaning}' if meaning else '')+').')
                raise RuntimeError('The image engine could not finish. '+tail[-600:])
        finally:
            if process.poll() is None:
                process.terminate()
                try:process.wait(timeout=5)
                except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
    if not output.is_file() or not output.read_bytes().startswith(b'\x89PNG'):
        raise RuntimeError('The engine finished without a PNG image. Check '+str(logpath))
    return output

def settings_panel(parent,app):
    config=load_profiles()
    selected=tk.StringVar(value=config['selected'])
    tk.Label(parent,text='Local image models',bg=INK,fg=GOLD,font=('Bahnschrift',14)).pack(anchor='w',pady=10)
    picker=ttk.Combobox(parent,textvariable=selected,values=list(config['models']),state='readonly',width=44);picker.pack(anchor='w')
    fields={key:tk.StringVar() for key in ('engine','diffusion','encoder','vae')}
    def populate(*unused):
        p=config['models'][selected.get()]
        for key,var in fields.items():var.set(config['engine'] if key=='engine' else p.get(key,''))
    def browse(key):
        path=filedialog.askopenfilename(parent=parent.winfo_toplevel(),filetypes=[('Model / engine files','*.gguf *.safetensors *.exe'),('All files','*')])
        if path:fields[key].set(path)
    for key,label in [('engine','Image engine (sd-cli.exe)'),('diffusion','Image model / diffusion weights'),('encoder','Matching text encoder'),('vae','Matching VAE')]:
        tk.Label(parent,text=label,bg=INK,fg=WHITE).pack(anchor='w',pady=(12,2))
        row=tk.Frame(parent,bg=INK);row.pack(fill='x')
        tk.Entry(row,textvariable=fields[key],bg='#1f1f29',fg=WHITE,insertbackground=GOLD).pack(side='left',fill='x',expand=True)
        tk.Button(row,text='Browse',command=lambda k=key:browse(k)).pack(side='right')
    note=tk.StringVar(value='Qwen Image 2.1 requires its own VAE and Qwen3-VL encoder.\nAdditional profiles must use weights supported by this engine.\nModels remain on this computer; generated images go to generated/.')
    tk.Label(parent,textvariable=note,bg=INK,fg='#8b8792',justify='left',wraplength=520).pack(anchor='w',pady=15)
    def save():
        config['selected']=selected.get();config['engine']=fields['engine'].get()
        config['models'].setdefault(selected.get(),{}).update({k:v.get() for k,v in fields.items() if k!='engine'})
        save_json(CONFIG,config);note.set('Image model settings saved.')
    def add():
        path=filedialog.askopenfilename(parent=parent.winfo_toplevel(),title='Add image diffusion model',filetypes=[('Image models','*.gguf *.safetensors')])
        if not path:return
        name=Path(path).stem
        if name in config['models']:name+=' '+uuid.uuid4().hex[:4]
        config['models'][name]={'diffusion':path,'encoder':'','vae':''}
        picker.configure(values=list(config['models']));selected.set(name);populate()
        note.set('Select this model’s matching encoder and VAE, then save.')
    tk.Button(parent,text='Add image model…',command=add,bg=INK,fg=GOLD).pack(anchor='w',pady=5)
    tk.Button(parent,text='Save image model settings',command=save,bg=GOLD,fg=INK).pack(anchor='w',pady=5)
    picker.bind('<<ComboboxSelected>>',populate);populate()


def trace(*parts):
    """Step log for adding models (data/imagine-debug.log), so a freeze shows its last step."""
    try:
        with open(DATA / 'imagine-debug.log', 'a', encoding='utf-8') as log:
            log.write(time.strftime('%H:%M:%S ') + ' '.join(str(p) for p in parts) + '\n')
    except OSError:
        pass


_KEEP = []     # drop hooks live for the whole session (freeing one while Windows still calls it crashes)


class ImageStudio:
    """IMAGINE studio, comic style: controls on the left, the render on the right, recent images below it."""
    STYLES = [('Anime', 'anime style, clean line art, vibrant colors'), ('Comic ink', 'comic book style, bold black ink, halftone shading'),
              ('Watercolor', 'soft watercolor painting'), ('Photo', 'photorealistic, natural light, sharp focus'),
              ('Pixel', 'pixel art, 16-bit'), ('Cinematic', 'cinematic lighting, dramatic, film still')]
    SIZES = [('■ 512', (512, 512)), ('■ 768', (768, 768)), ('▯ Portrait', (512, 768)), ('▭ Wide', (768, 512))]
    QUALITY = [('Fast', 12), ('Normal', 20), ('Best', 30)]

    def __init__(self, app):
        from .theme import PAPER, PAPER_HI, PAPER_LO, INK, RED, RED_DEEP, ON_INK, ON_RED, MUTED, halftone, slashes
        self.app = app
        self.running = False
        self.result = None
        self.messages = queue.Queue()
        self.started_at = 0.0
        self.c = dict(PAPER=PAPER, PAPER_HI=PAPER_HI, PAPER_LO=PAPER_LO, INK=INK, RED=RED, RED_DEEP=RED_DEEP,
                      ON_INK=ON_INK, ON_RED=ON_RED, MUTED=MUTED)
        w = self.window = tk.Toplevel(app.root)
        w.title('Saber Companion · Imagine')
        w.overrideredirect(True)
        w.geometry('940x700+220+70')
        w.minsize(820, 620)
        w.configure(bg=INK)
        w.attributes('-topmost', bool(app.settings['always_on_top']))
        w.protocol('WM_DELETE_WINDOW', self.close)
        w.bind('<Escape>', lambda e: self.close())
        w.after(150, w.focus_force)
        try:
            from .ui import fade_in
            fade_in(w)
        except Exception:
            pass
        style = ttk.Style(w)
        try:
            style.theme_use('clam')
        except tk.TclError:
            pass
        style.configure('Imagine.TCombobox', fieldbackground='#1b1b24', background=PAPER_HI, foreground=INK, arrowcolor=RED,
                        bordercolor=INK, lightcolor=INK, darkcolor=INK, padding=6)
        style.map('Imagine.TCombobox', fieldbackground=[('readonly', '#1b1b24')], foreground=[('readonly', INK)],
                  selectbackground=[('readonly', '#1b1b24')], selectforeground=[('readonly', INK)])
        w.option_add('*TCombobox*Listbox.background', '#1b1b24')
        w.option_add('*TCombobox*Listbox.foreground', INK)
        w.option_add('*TCombobox*Listbox.selectBackground', RED)
        w.option_add('*TCombobox*Listbox.selectForeground', ON_RED)

        # ---------- header bar ----------
        head = tk.Canvas(w, height=54, bg=INK, highlightthickness=0)
        head.pack(fill='x')
        def draw_head(e=None):
            head.delete('all')
            width = head.winfo_width()
            slashes(head, -4, 28, 3, 9, 28, RED, -35)
            head.create_text(44, 27, text='IMAGINE', anchor='w', fill=ON_INK, font=('Segoe UI Black', 22, 'italic'))
            head.create_text(186, 27, text='/', anchor='w', fill=RED, font=('Segoe UI Black', 20, 'italic'))
            head.create_text(206, 28, text='SABER\'S STUDIO', anchor='w', fill=ON_INK, font=('Bahnschrift SemiBold', 12))
            slashes(head, width * 0.55, 20, 3, 14, 60, '#c9c4bc', -18)
            for tag, x, text, cmd, hover in (('close', width - 46, '✕', self.close, RED), ('mini', width - 92, '—', self.collapse, '#c9c4bc')):
                head.create_rectangle(x, 6, x + 42, 48, fill=INK, outline='', tags=(tag, tag + '_bg'))
                head.create_text(x + 21, 27, text=text, fill=ON_INK, font=('Segoe UI Symbol', 13, 'bold'), tags=tag)
                head.tag_bind(tag, '<Button-1>', lambda e, c=cmd: c())
                head.tag_bind(tag, '<Enter>', lambda e, t=tag, h=hover: head.itemconfigure(t + '_bg', fill=h))
                head.tag_bind(tag, '<Leave>', lambda e, t=tag: head.itemconfigure(t + '_bg', fill=INK))
        head.bind('<Configure>', draw_head)
        drag = {}
        head.bind('<ButtonPress-1>', lambda e: drag.update(x=e.x_root - w.winfo_x(), y=e.y_root - w.winfo_y()))
        head.bind('<B1-Motion>', lambda e: 'x' in drag and w.geometry(f"+{e.x_root - drag['x']}+{e.y_root - drag['y']}"))
        tk.Frame(w, bg=RED, height=3).pack(fill='x')

        page = tk.Frame(w, bg=PAPER)
        page.pack(fill='both', expand=True)
        # status bar at the bottom
        foot = tk.Frame(page, bg=PAPER)
        foot.pack(side='bottom', fill='x', padx=18, pady=(4, 10))
        tk.Label(foot, text='/', bg=PAPER, fg=RED, font=('Segoe UI Black', 12, 'italic')).pack(side='left', anchor='n')
        self.status = tk.StringVar(value='Runs on this PC. The first image can take a few minutes; chat pauses while she paints.')
        tk.Label(foot, textvariable=self.status, bg=PAPER, fg=INK, font=('Segoe UI', 10), wraplength=820, justify='left',
                 anchor='w').pack(side='left', fill='x', padx=6)
        grip = tk.Label(foot, text='◢', bg=PAPER, fg=RED, cursor='size_nw_se', font=('Segoe UI Symbol', 11))
        grip.pack(side='right', anchor='s')
        grip.bind('<B1-Motion>', lambda e: w.geometry(f'{max(820, e.x_root - w.winfo_x())}x{max(620, e.y_root - w.winfo_y())}'))

        body = tk.Frame(page, bg=PAPER)
        body.pack(fill='both', expand=True, padx=18, pady=(14, 4))
        left = tk.Frame(body, bg=PAPER, width=380)
        left.pack(side='left', fill='y')
        left.pack_propagate(False)
        right = tk.Frame(body, bg=PAPER)
        right.pack(side='left', fill='both', expand=True, padx=(18, 0))

        def heading(parent, text):
            row = tk.Frame(parent, bg=PAPER)
            row.pack(fill='x', pady=(10, 4))
            tk.Label(row, text=' ' + text + ' ', bg=INK, fg=ON_INK, font=('Segoe UI Black', 9, 'italic')).pack(side='left')
            tk.Frame(row, bg=INK, height=2).pack(side='left', fill='x', expand=True, padx=(6, 0), pady=(8, 0))
            return row

        # ---------- model ----------
        heading(left, 'MODEL')
        mrow = tk.Frame(left, bg=PAPER)
        mrow.pack(fill='x')
        config = load_profiles()
        self.model = tk.StringVar(value=config['selected'] if config['selected'] in config['models'] else next(iter(config['models'])))
        self.model_box = ttk.Combobox(mrow, textvariable=self.model, values=list(config['models']), state='readonly',
                                      style='Imagine.TCombobox', font=('Segoe UI', 10))
        self.model_box.pack(side='left', fill='x', expand=True)
        self.model_box.bind('<<ComboboxSelected>>', lambda e: self.model_changed())
        self.chip(mrow, '✎', lambda: ModelDialog(self, self.model.get()), small=True).pack(side='left', padx=(6, 0))
        self.chip(mrow, '+ ADD', self.pick_and_add, accent=True, small=True).pack(side='left', padx=(6, 0))
        self.model_note = tk.Label(left, text='', bg=PAPER, fg=MUTED, font=('Segoe UI', 9), anchor='w', justify='left', wraplength=370)
        self.model_note.pack(fill='x', pady=(3, 0))

        # ---------- prompt ----------
        heading(left, 'DESCRIBE IT')
        box = tk.Frame(left, bg='#1b1b24', highlightthickness=2, highlightbackground=INK)
        box.pack(fill='x')
        self.prompt = tk.Text(box, height=5, bg='#1b1b24', fg=INK, insertbackground=RED, wrap='word', relief='flat',
                              highlightthickness=0, font=('Segoe UI', 11), padx=10, pady=8, undo=True,
                              selectbackground=RED, selectforeground=ON_RED)
        self.prompt.pack(fill='both')
        self.prompt.bind('<FocusIn>', lambda e: box.configure(highlightbackground=RED))
        self.prompt.bind('<FocusOut>', lambda e: box.configure(highlightbackground=INK))
        self.prompt.bind('<Control-Return>', lambda e: (self.start(), 'break')[1])
        self.placeholder = tk.Label(box, text='a knight eating ramen at night, rain outside…', bg='#1b1b24', fg='#55525c',
                                    font=('Segoe UI', 11, 'italic'))
        self.placeholder.place(x=12, y=8)
        self.placeholder.bind('<Button-1>', lambda e: self.prompt.focus_set())
        self.prompt.bind('<KeyRelease>', lambda e: self.refresh_placeholder(), add='+')
        styles = tk.Frame(left, bg=PAPER)
        styles.pack(fill='x', pady=(6, 0))
        for i, (label, words) in enumerate(self.STYLES):
            self.chip(styles, label, lambda wds=words: self.add_style(wds), small=True).grid(row=i // 3, column=i % 3, sticky='we', padx=(0, 5), pady=2)
        for col in range(3):
            styles.columnconfigure(col, weight=1)
        neg = tk.Frame(left, bg=PAPER)
        neg.pack(fill='x', pady=(6, 0))
        tk.Label(neg, text='Avoid', bg=PAPER, fg=INK, font=('Bahnschrift SemiBold', 9)).pack(side='left')
        self.negative = tk.Entry(neg, bg='#1b1b24', fg=INK, insertbackground=RED, relief='flat', font=('Segoe UI', 10),
                                 highlightthickness=1, highlightbackground=INK, highlightcolor=RED)
        self.negative.insert(0, 'blurry, extra fingers, watermark, text')
        self.negative.pack(side='left', fill='x', expand=True, padx=(8, 0), ipady=3)

        # ---------- size / quality / seed ----------
        heading(left, 'SIZE  ·  QUALITY')
        self.size = tk.StringVar(value='■ 512')
        self.quality = tk.StringVar(value='Normal')
        size_row = tk.Frame(left, bg=PAPER)
        size_row.pack(fill='x')
        self.size_chips = {label: self.chip(size_row, label, lambda l=label: self.pick('size', l), small=True) for label, _ in self.SIZES}
        for chip in self.size_chips.values():
            chip.pack(side='left', padx=(0, 5))
        q_row = tk.Frame(left, bg=PAPER)
        q_row.pack(fill='x', pady=(6, 0))
        self.quality_chips = {label: self.chip(q_row, f'{label} · {steps}', lambda l=label: self.pick('quality', l), small=True)
                              for label, steps in self.QUALITY}
        for chip in self.quality_chips.values():
            chip.pack(side='left', padx=(0, 5))
        tk.Label(q_row, text='Seed', bg=PAPER, fg=INK, font=('Bahnschrift SemiBold', 9)).pack(side='left', padx=(8, 4))
        self.seed = tk.Entry(q_row, width=8, bg='#1b1b24', fg=INK, insertbackground=RED, relief='flat', font=('Segoe UI', 10),
                             highlightthickness=1, highlightbackground=INK, highlightcolor=RED)
        self.seed.insert(0, 'random')
        self.seed.pack(side='left', ipady=2)
        self.chip(q_row, '⚄', lambda: (self.seed.delete(0, 'end'), self.seed.insert(0, 'random')), small=True).pack(side='left', padx=(4, 0))
        self.pick('size', '■ 512')
        self.pick('quality', 'Normal')

        # ---------- generate ----------
        go_row = tk.Frame(left, bg=PAPER)
        go_row.pack(fill='x', pady=(16, 0))
        shadow = tk.Frame(go_row, bg=INK)
        shadow.pack(side='left', fill='x', expand=True)
        self.go = tk.Button(shadow, text='▶  PAINT IT', command=self.start, bg=RED, fg=ON_RED, activebackground=INK,
                            activeforeground=ON_INK, disabledforeground='#ffb3b8', relief='flat', bd=0,
                            font=('Segoe UI Black', 14, 'italic'), cursor='hand2', pady=6)
        self.go.pack(fill='x', padx=(0, 4), pady=(0, 4))
        self.stop_chip = self.chip(go_row, '■ STOP', lambda: app.cancel.set() if self.running else None)
        self.stop_chip.pack(side='left', padx=(10, 0), fill='y')
        self.progress = tk.Canvas(left, height=10, bg=PAPER, highlightthickness=0)
        self.progress.pack(fill='x', pady=(8, 0))
        tk.Label(left, text='Ctrl+Enter paints too.', bg=PAPER, fg=MUTED, font=('Segoe UI', 9)).pack(anchor='w', pady=(2, 0))

        # ---------- preview (right) ----------
        frame_wrap = tk.Frame(right, bg=RED)
        frame_wrap.pack(fill='both', expand=True)
        frame = tk.Frame(frame_wrap, bg=INK)
        frame.pack(fill='both', expand=True, padx=(0, 6), pady=(0, 6))
        self.view = tk.Canvas(frame, bg=PAPER_HI, highlightthickness=0)
        self.view.pack(fill='both', expand=True, padx=3, pady=3)
        self.view.bind('<Configure>', lambda e: self.draw_view())
        actions = tk.Frame(right, bg=PAPER)
        actions.pack(fill='x', pady=(8, 0))
        self.chip(actions, '▣ Open folder', lambda: os.startfile(str(ROOT / 'generated')) if (ROOT / 'generated').exists() else None,
                  small=True).pack(side='left')
        self.chip(actions, '⧉ Copy path', self.copy_path, small=True).pack(side='left', padx=(6, 0))
        self.chip(actions, '⟳ Update engine', self.update_engine, small=True).pack(side='left', padx=(6, 0))
        self.chip(actions, '◆ Ask Saber about it', self.attach, accent=True, small=True).pack(side='right')
        heading(right, 'RECENT')
        self.strip = tk.Frame(right, bg=PAPER, height=74)
        self.strip.pack(fill='x')
        self.thumbs = []
        self.photo = None
        self.ui_calls = queue.Queue()
        self.pump()
        try:   # drop a model file (or several) anywhere on this window
            from .drop_files import FileDrop
            self.drop = FileDrop(w, self.dropped)
            _KEEP.append(self.drop)                   # the Windows callback must never be garbage-collected
            # (left hooked until the window is gone: unhooking during destroy is risky; the callback stays alive in _KEEP)
        except Exception as error:
            print('image studio drop unavailable:', error)
        self.model_changed()
        self.load_recent()

    def collapse(self):
        """Fold the studio up to its header bar (and back)."""
        w = self.window
        if getattr(self, 'folded', None):
            w.geometry(f'{w.winfo_width()}x{self.folded}')
            self.folded = None
        else:
            self.folded = w.winfo_height()
            w.minsize(820, 57)
            w.geometry(f'{w.winfo_width()}x57')

    # ---------- drop a model in: it just works ----------
    def pump(self):
        """Run UI updates queued by background threads (Tk must only be touched from this thread)."""
        try:
            while True:
                self.ui_calls.get_nowait()()
        except queue.Empty:
            pass
        try:
            if self.window.winfo_exists():
                self.window.after(120, self.pump)
        except tk.TclError:
            pass

    def later(self, call):
        self.ui_calls.put(call)

    def dropped(self, paths):
        trace('dropped', paths)
        models = [p for p in paths if Path(p).suffix.lower() in ('.gguf', '.safetensors', '.ckpt')]
        if not models:
            self.status.set('Drop an image model file (.gguf or .safetensors) here to add it.')
            return
        self.auto_add(models[0])

    def pick_and_add(self):
        path = filedialog.askopenfilename(parent=self.window, title='Pick the image model file (Saber does the rest)',
                                          filetypes=[('Model files', '*.gguf *.safetensors *.ckpt'), ('All files', '*')])
        if path:
            self.auto_add(path)

    def auto_add(self, path):
        """Detect the model, find (or download) its helper files, save it and select it."""
        path = Path(path)
        trace('auto_add', path)
        if getattr(self, 'adding', False):
            self.status.set('Still setting up the last model…')
            return
        self.adding = True
        self.status.set(f'Looking at {path.name}…')

        def inspect():       # reading a multi-GB file must never freeze the window
            try:
                trace('inspect start')
                result = profile_from_file(path)
                trace('inspect done', result[0], result[2])
            except Exception as error:
                message = str(error)
                result = None
                self.later(lambda: self.status.set('Could not read that file: ' + message[:160]))
            self.adding = False
            if result is not None:
                self.later(lambda: self.finish_add(path, *result))
        threading.Thread(target=inspect, daemon=True).start()

    def finish_add(self, path, kind, profile, missing):
        trace('finish_add', kind, missing)
        if kind == 'encoder' and self.offer_encoder(path):
            return
        if profile is None:
            helper = {'vae': 'a VAE', 'encoder': 'a text encoder', 'clip_l': 'a CLIP-L encoder', 't5xxl': 'a T5 encoder'}.get(kind, 'a helper file')
            self.status.set(f'{path.name} is {helper}, not the main model. Drop the big model file instead.')
            return
        name = path.stem.replace('_', ' ').replace('-', ' ').strip()
        label = FAMILIES[kind][0].split(' (')[0]
        plan = DOWNLOADS.get(kind, {})
        unknown = [FILE_LABELS[k] for k in missing if k not in plan]
        if unknown:
            self.status.set(f'Detected {label}, but I can\'t find its {", ".join(unknown)}. Put it next to the model or use ✎.')
            ModelDialog(self, None, prefill=str(path))
            return
        if missing:
            total = sum(plan[k][2] for k in missing)
            lines = '\n'.join(f'  • {FILE_LABELS[k]}: {plan[k][1].split("/")[-1]} (~{plan[k][2] / 1000:.1f} GB)' for k in missing)
            self.window.attributes('-topmost', False)       # a question box must never hide behind this window
            try:
                agreed = messagebox.askyesno('Add model', f'"{name}" is a {label} model.\n\nIt also needs:\n{lines}\n\n'
                                             f'Download them now from Hugging Face (~{total / 1000:.1f} GB total)? '
                                             'They go to model/image and are reused by other models.', parent=self.window)
            finally:
                self.window.attributes('-topmost', bool(self.app.settings['always_on_top']))
            if not agreed:
                self.status.set('Not added. (You can pick the helper files yourself with ✎.)')
                return
        self.adding = True
        self.status.set(f'Adding {name}…')

        def work():
            try:
                for key in missing:
                    repo, file, _mb = plan[key]
                    label_k = FILE_LABELS[key]

                    def progress(done, total, label_k=label_k):
                        pct = f'{done / total * 100:.0f}%' if total else f'{done / 1e6:.0f} MB'
                        self.later(lambda: self.status.set(f'Downloading {label_k}… {pct}  ({done / 1e9:.2f} GB)'))
                    profile[key] = str(fetch_file(repo, file, ROOT / 'model' / 'image', progress))
                self.later(lambda: self.save_profile(name, profile))
            except Exception as error:
                message = str(error)
                self.later(lambda: self.status.set('Could not add the model: ' + message[:200]))
            finally:
                self.adding = False
        threading.Thread(target=work, daemon=True).start()

    def offer_encoder(self, path):
        """A text encoder was dropped: offer to plug it into an existing Qwen / Z-Image model."""
        config = load_profiles()
        # drop any broken profile that used this file as if it were an image model
        bad = [n for n, p in config['models'].items() if p.get('diffusion') == str(path)]
        for n in bad:
            config['models'].pop(n)
        if bad:
            if config.get('selected') in bad:
                config['selected'] = next(iter(config['models']), '')
            save_json(CONFIG, config)
            self.reload_models()
        targets = [n for n, p in config['models'].items() if family(p) in ('qwen', 'llm')]
        if not targets:
            return False
        target = self.model.get() if self.model.get() in targets else targets[0]
        self.window.attributes('-topmost', False)
        try:
            agreed = messagebox.askyesno('Text encoder', f'{path.name} is a TEXT ENCODER (the part that reads your prompt), '
                                         f'not an image model, so it can\'t paint by itself.\n\n'
                                         f'Use it as the text encoder for "{target}"?\n'
                                         f'(The old encoder file stays on your PC; you can switch back with ✎.)', parent=self.window)
        finally:
            self.window.attributes('-topmost', bool(self.app.settings['always_on_top']))
        if not agreed:
            self.status.set(f'{path.name} is a text encoder, not an image model. Nothing changed.')
            return True
        config = load_profiles()
        profile = config['models'][target]
        profile['encoder_previous'] = profile.get('encoder', '')
        profile['encoder'] = str(path)
        config['selected'] = target
        save_json(CONFIG, config)
        self.reload_models(target)
        self.status.set(f'"{target}" now uses {path.name} as its text encoder ✓ Paint again.')
        return True

    def save_profile(self, name, profile):
        trace('save_profile', name)
        config = load_profiles()
        base, n = name, 2
        while name in config['models'] and config['models'][name].get('diffusion') != profile['diffusion']:
            name = f'{base} {n}'
            n += 1
        config['models'][name] = profile
        config['selected'] = name
        save_json(CONFIG, config)
        self.reload_models(name)
        self.status.set(f'Added "{name}" ✓ Ready to paint.')

    # ---------- little helpers ----------
    def chip(self, parent, text, command, accent=False, small=False):
        c = self.c
        button = tk.Button(parent, text=text, command=command, bg=c['RED'] if accent else c['PAPER_HI'],
                           fg=c['ON_RED'] if accent else c['INK'], activebackground=c['INK'], activeforeground=c['ON_INK'],
                           relief='flat', bd=0, highlightthickness=2, highlightbackground=c['INK'], highlightcolor=c['RED'],
                           font=('Bahnschrift SemiBold', 9 if small else 10), padx=8 if small else 12, pady=2 if small else 5,
                           cursor='hand2')
        if not accent:
            button.bind('<Enter>', lambda e: getattr(button, 'picked', False) or button.configure(bg='#3a1218'))
            button.bind('<Leave>', lambda e: getattr(button, 'picked', False) or button.configure(bg=c['PAPER_HI']))
        return button

    def pick(self, kind, label):
        c = self.c
        chips = self.size_chips if kind == 'size' else self.quality_chips
        (self.size if kind == 'size' else self.quality).set(label)
        for name, chip in chips.items():
            chip.picked = name == label
            chip.configure(bg=c['INK'] if chip.picked else c['PAPER_HI'], fg=c['ON_INK'] if chip.picked else c['INK'])

    def refresh_placeholder(self):
        if self.prompt.get('1.0', 'end-1c'):
            self.placeholder.place_forget()
        else:
            self.placeholder.place(x=12, y=8)

    def add_style(self, words):
        text = self.prompt.get('1.0', 'end-1c').rstrip()
        if words in text:
            return
        self.prompt.insert('end', (', ' if text else '') + words)
        self.refresh_placeholder()

    def model_changed(self):
        config = load_profiles()
        name = self.model.get()
        if name not in config['models']:
            return
        if config.get('selected') != name:
            config['selected'] = name
            save_json(CONFIG, config)
        kind = family(config['models'][name])
        missing = missing_files(config, name)
        label = FAMILIES[kind][0].split(' (')[0]
        if missing:
            names = ', '.join('engine' if k == 'engine' else FILE_LABELS[k] for k in missing)
            self.model_note.configure(text=f'{label} · missing: {names}. Press ✎ to pick it.', fg=self.c['RED'])
        else:
            self.model_note.configure(text=f'{label} · all files found ✓', fg=self.c['MUTED'])

    def reload_models(self, select=None):
        config = load_profiles()
        self.model_box.configure(values=list(config['models']))
        if select:
            self.model.set(select)
        elif self.model.get() not in config['models']:
            self.model.set(next(iter(config['models']), ''))
        self.model_changed()

    def draw_view(self):
        from .theme import halftone
        v, c = self.view, self.c
        v.delete('all')
        width, height = v.winfo_width(), v.winfo_height()
        if width < 40 or height < 40:
            return
        if self.photo is not None:
            v.create_image(width / 2, height / 2, image=self.photo)
            return
        if getattr(self, '_ht_key', None) == (width, height):
            v.create_image(0, 0, image=self._ht_img, anchor='nw')      # cached: the dots are costly to redraw
        else:
            halftone(v, 0, 0, width, height, 8, 2.6, '#2a2a36', 'se', bg=c['PAPER_HI'])
            self._ht_key, self._ht_img = (width, height), v._halftone_images[-1]
        if self.running:
            elapsed = int(time.monotonic() - self.started_at)
            v.create_text(width / 2, height / 2 - 14, text='PAINTING…', fill=c['INK'], font=('Segoe UI Black', 22, 'italic'))
            v.create_text(width / 2, height / 2 + 18, text=f'{elapsed // 60}:{elapsed % 60:02d}', fill=c['RED'],
                          font=('Segoe UI Black', 14))
        else:
            v.create_text(width / 2, height / 2 - 10, text='NO PAINTING YET', fill=c['INK'], font=('Segoe UI Black', 18, 'italic'))
            v.create_text(width / 2, height / 2 + 18, text='describe something on the left and press PAINT IT', fill=c['MUTED'],
                          font=('Segoe UI', 10))

    def show_image(self, path):
        from .artwork import render_sprites
        import struct
        try:
            data = Path(path).read_bytes()[16:24]
            width, height = struct.unpack('>II', data)
            vw, vh = max(200, self.view.winfo_width() - 20), max(200, self.view.winfo_height() - 20)
            scale = min(vw / width, vh / height, 1.0)
            size = (max(1, round(width * scale)), max(1, round(height * scale)))
            rendered = render_sprites(Path(path), size, DATA / 'render-cache/generated', grid=1)[0]
            self.photo = tk.PhotoImage(file=str(rendered))
            self.result = Path(path)
            self.draw_view()
        except Exception as error:
            self.status.set('Could not show that image: ' + str(error)[:120])

    def load_recent(self):
        from .artwork import render_sprites
        for child in self.strip.winfo_children():
            child.destroy()
        self.thumbs = []
        folder = ROOT / 'generated'
        files = sorted(folder.glob('*.png'), key=lambda p: p.stat().st_mtime, reverse=True)[:8] if folder.exists() else []
        if not files:
            tk.Label(self.strip, text='Your paintings will line up here.', bg=self.c['PAPER'], fg=self.c['MUTED'],
                     font=('Segoe UI', 9)).pack(anchor='w')
            return
        for path in files:
            try:
                thumb = render_sprites(path, (64, 64), DATA / 'render-cache/generated-thumbs', grid=1)[0]
                photo = tk.PhotoImage(file=str(thumb))
            except Exception:
                continue
            self.thumbs.append(photo)
            cell = tk.Label(self.strip, image=photo, bg=self.c['PAPER_HI'], highlightthickness=2,
                            highlightbackground=self.c['INK'], cursor='hand2')
            cell.pack(side='left', padx=(0, 6))
            cell.bind('<Button-1>', lambda e, p=path: self.show_image(p))
            cell.bind('<Enter>', lambda e, w=cell: w.configure(highlightbackground=self.c['RED']))
            cell.bind('<Leave>', lambda e, w=cell: w.configure(highlightbackground=self.c['INK']))

    def tick_progress(self, step=0):
        """Comic stripes sliding along the bar, plus the timer in the preview, while she paints."""
        bar = self.progress
        try:
            bar.delete('all')
            if not self.running:
                return
            width = bar.winfo_width()
            bar.create_rectangle(0, 0, width - 1, 9, outline=self.c['INK'], width=2, fill=self.c['PAPER_HI'])
            for x in range(-20 + step % 20, width, 20):
                bar.create_polygon(x, 9, x + 10, 0, x + 18, 0, x + 8, 9, fill=self.c['RED'], outline='')
            bar.create_rectangle(0, 0, width - 1, 9, outline=self.c['INK'], width=2)
            if step % 10 == 0 and self.photo is None:
                self.draw_view()
            self.window.after(60, lambda: self.tick_progress(step + 2))
        except tk.TclError:
            pass

    def update_engine(self):
        if self.running or getattr(self, 'updating', False):
            return
        if not messagebox.askyesno('Update engine', 'Download the newest image engine (stable-diffusion.cpp, Windows Vulkan build, '
                                   'about 30-60 MB) from its official GitHub page?\n\nYour current engine is kept as tools\\image-old.',
                                   parent=self.window):
            return
        self.updating = True
        self.status.set('Updating the image engine…')

        def work():
            try:
                tag, exe = update_engine(lambda v: self.later(lambda: self.status.set(f'Downloading the engine… {int(v * 100)}%')))
                self.later(lambda: self.status.set(f'Engine updated to {tag} ✓ Paint again.'))
            except Exception as error:
                message = str(error)
                self.later(lambda: self.status.set('Engine update failed: ' + message[:200]))
            finally:
                self.updating = False
        threading.Thread(target=work, daemon=True).start()

    def copy_path(self):
        if self.result:
            self.window.clipboard_clear()
            self.window.clipboard_append(str(self.result))
            self.status.set('Copied: ' + str(self.result))

    # ---------- painting ----------
    def start(self):
        app = self.app
        if self.running:
            return
        if app.busy or app.listening:
            self.status.set('Finish or stop the current task first.')
            return
        try:
            width, height = dict(self.SIZES)[self.size.get()]
            steps = dict(self.QUALITY)[self.quality.get()]
            seed_text = self.seed.get().strip().lower()
            seed = -1 if seed_text in ('', 'random') else int(seed_text)
            output = ROOT / 'generated' / ('saber-' + time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:4] + '.png')
            args = command(load_profiles(), self.model.get(), self.prompt.get('1.0', 'end').strip(), output, width, height, steps,
                           self.negative.get(), seed)
        except ValueError as error:
            self.status.set(str(error) if 'invalid literal' not in str(error) else 'Seed must be a whole number or "random".')
            return
        except (KeyError, tk.TclError) as error:
            self.status.set(str(error))
            return
        self.running = True
        self.photo = None
        self.started_at = time.monotonic()
        self.go.configure(state='disabled', text='…  PAINTING')
        app.busy = True
        app.cancel = threading.Event()
        app.screen_comments.interrupt()
        app.pause_wake()
        app.status.set('Creating an image…')
        app.controls_update()
        self.status.set('Freeing memory for the painter (chat model and voice engine)…')
        self.tick_progress()

        def work():
            try:
                if app.engine.ready:
                    app.engine.free_memory()
                voice = getattr(app, 'voice', None)
                if voice is not None and hasattr(voice, 'quit_server'):
                    voice.quit_server()          # the voice-clone engine also holds GPU memory
                if app.cancel.is_set():
                    raise RuntimeError('Image generation stopped.')
                self.messages.put(('progress', 'Painting on this PC… you can stop any time.'))
                try:
                    result = generate(args, output, app.cancel, lambda text: None)
                except EngineCrash as first:
                    # Usually memory that was still being released; give it a moment and try once more.
                    if 'blocked' in str(first):
                        raise
                    self.messages.put(('progress', str(first) + ' Retrying once…'))
                    if app.cancel.wait(4):
                        raise RuntimeError('Image generation stopped.')
                    result = generate(args, output, app.cancel, lambda text: None)
                self.messages.put(('done', result))
            except Exception as error:
                self.messages.put(('error', str(error)))
        threading.Thread(target=work, daemon=True).start()
        app.root.after(100, self.poll)

    def poll(self):
        try:
            kind, result = self.messages.get_nowait()
        except queue.Empty:
            if not self.app.closed:
                self.app.root.after(100, self.poll)
            return
        if kind == 'progress':
            if self.window.winfo_exists():
                self.status.set(result)
            if not self.app.closed:
                self.app.root.after(100, self.poll)
            return
        self.running = False
        self.app.busy = False
        self.app.status.set('At your service.')
        self.app.controls_update()
        if not self.window.winfo_exists():
            return
        self.go.configure(state='normal', text='▶  PAINT IT')
        self.progress.delete('all')
        if kind == 'error':
            if 'get sd version' in result or 'new_sd_ctx_t failed' in result:
                config = load_profiles()
                model = config['models'].get(self.model.get(), {}).get('diffusion', '')
                names = gguf_tensor_names(model) if model.lower().endswith('.gguf') else []
                trace('unknown model layout', model, names[:25])
                if any(n == 'token_embd.weight' or n.startswith('blk.') for n in names):
                    self.status.set('That file is a text encoder, not an image model. Drop it on IMAGINE again and '
                                    'I\'ll plug it into your Qwen Image model instead.')
                    self.draw_view()
                    return
                self.status.set('The image engine doesn\'t recognise this model\'s format (it\'s newer than the engine). '
                                'Press ⟳ UPDATE ENGINE to get the latest engine, then paint again.')
            else:
                self.status.set(result)
            self.draw_view()
            return
        seconds = int(time.monotonic() - self.started_at)
        self.status.set(f'Done in {seconds // 60}:{seconds % 60:02d} · saved {result.name}')
        self.show_image(result)
        self.load_recent()

    def attach(self):
        if self.result:
            self.window.destroy()
            self.app.show()
            self.app.attach_picture(str(self.result))

    def close(self):
        if self.running:
            self.app.cancel.set()
            self.status.set('Stopping the painter…')
            return
        self.window.destroy()


class ModelDialog:
    """Add a new image model, or edit / remove one: pick its family, then its files."""
    def __init__(self, studio, name, prefill=None):
        from .theme import PAPER, PAPER_HI, INK, RED, ON_INK, ON_RED, MUTED
        self.studio, self.editing = studio, name
        config = load_profiles()
        profile = dict(config['models'].get(name, {})) if name else {}
        win = self.window = tk.Toplevel(studio.window)
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        win.configure(bg=RED)
        outer = tk.Frame(win, bg=INK)
        outer.pack(fill='both', expand=True, padx=(0, 6), pady=(0, 6))
        body = tk.Frame(outer, bg=PAPER_HI, padx=16, pady=12)
        body.pack(fill='both', expand=True, padx=2, pady=2)
        head = tk.Frame(body, bg=INK)
        head.pack(fill='x', pady=(0, 10))
        tk.Label(head, text=(' ✎ EDIT MODEL ' if name else ' + ADD A MODEL '), bg=INK, fg=ON_INK,
                 font=('Segoe UI Black', 12, 'italic')).pack(side='left', pady=4)
        close = tk.Label(head, text=' ✕ ', bg=INK, fg=ON_INK, font=('Segoe UI Symbol', 11, 'bold'), cursor='hand2')
        close.pack(side='right')
        close.bind('<Button-1>', lambda e: win.destroy())
        drag = {}
        head.bind('<ButtonPress-1>', lambda e: drag.update(x=e.x_root - win.winfo_x(), y=e.y_root - win.winfo_y()))
        head.bind('<B1-Motion>', lambda e: win.geometry(f"+{e.x_root - drag['x']}+{e.y_root - drag['y']}"))

        pick = tk.Frame(body, bg=INK)
        pick.pack(fill='x', pady=(0, 10))
        self.pick_button = tk.Button(pick, text='⬆  PICK (OR DROP) THE MODEL FILE · I\'ll fill in the rest', command=self.pick_model,
                                     bg=RED, fg=ON_RED, activebackground=INK, activeforeground=ON_INK, relief='flat', bd=0,
                                     font=('Segoe UI Black', 10, 'italic'), cursor='hand2', pady=8)
        self.pick_button.pack(fill='x', padx=(0, 4), pady=(0, 4))
        tk.Label(body, text='Name', bg=PAPER_HI, fg=INK, font=('Bahnschrift SemiBold', 10)).pack(anchor='w')
        self.name = tk.Entry(body, bg='#1b1b24', fg=INK, insertbackground=RED, relief='flat', font=('Segoe UI', 10),
                             highlightthickness=1, highlightbackground=INK, highlightcolor=RED)
        self.name.insert(0, name or '')
        self.name.pack(fill='x', ipady=3)
        tk.Label(body, text='Type', bg=PAPER_HI, fg=INK, font=('Bahnschrift SemiBold', 10)).pack(anchor='w', pady=(10, 2))
        self.kind = tk.StringVar(value=FAMILIES[family(profile) if profile else 'checkpoint'][0])
        picker = ttk.Combobox(body, textvariable=self.kind, values=[label for label, _ in FAMILIES.values()], state='readonly',
                              style='Imagine.TCombobox', width=52)
        picker.pack(fill='x')
        picker.bind('<<ComboboxSelected>>', lambda e: self.layout_files())
        self.files = tk.Frame(body, bg=PAPER_HI)
        self.files.pack(fill='x', pady=(8, 0))
        self.vars = {key: tk.StringVar(value=profile.get(key, '')) for key in FILE_LABELS}
        self.engine = tk.StringVar(value=config.get('engine', ''))
        self.note = tk.StringVar(value='Pick the model file and I\'ll detect its type and find its VAE / encoder next to it. Models stay on this PC.')
        tk.Label(body, textvariable=self.note, bg=PAPER_HI, fg=MUTED, font=('Segoe UI', 9), wraplength=470,
                 justify='left').pack(anchor='w', pady=(10, 0))
        buttons = tk.Frame(body, bg=PAPER_HI)
        buttons.pack(fill='x', pady=(10, 0))
        studio.chip(buttons, 'Save', self.save, accent=True).pack(side='right')
        studio.chip(buttons, 'Cancel', win.destroy).pack(side='right', padx=(0, 8))
        if name:
            studio.chip(buttons, '✕ Remove', self.remove).pack(side='left')
        self.layout_files()
        win.bind('<Escape>', lambda e: win.destroy())
        # (dropping files goes onto the IMAGINE window itself: a drop hook on this short-lived window crashed Saber)
        win.update_idletasks()
        x = studio.window.winfo_rootx() + 60
        y = studio.window.winfo_rooty() + 80
        win.geometry(f'+{x}+{y}')
        win.after(80, self.name.focus_set)
        if prefill:
            win.after(100, lambda: self.fill_from(prefill))
        elif not name:
            win.after(250, self.pick_model)     # new model: go straight to picking the file

    def pick_model(self):
        path = filedialog.askopenfilename(parent=self.window, title='Pick the image model file',
                                          filetypes=[('Model files', '*.gguf *.safetensors *.ckpt'), ('All files', '*')])
        if path:
            self.fill_from(path)

    def fill_from(self, path):
        """Work out what the file is and find its helper files next to it."""
        path = str(path)
        kind = detect_kind(path)
        if kind in ('vae', 'encoder', 'clip_l', 't5xxl'):
            helper = {'vae': 'a VAE', 'encoder': 'a text encoder', 'clip_l': 'a CLIP-L encoder', 't5xxl': 'a T5 encoder'}[kind]
            self.note.set(f'That looks like {helper}, not the main model. Pick the big model file instead '
                          '(the one with the model\'s name).')
            return
        self.kind.set(FAMILIES[kind][0])
        self.vars['diffusion'].set(path)
        found = find_companions(path, kind)
        for key, value in found.items():
            if value:
                self.vars[key].set(value)
        if not self.name.get().strip() or not self.editing:
            self.name.delete(0, 'end')
            self.name.insert(0, Path(path).stem.replace('_', ' ').replace('-', ' '))
        self.layout_files()
        needed = [k for k in FAMILIES[kind][1] if k != 'diffusion']
        missing = [FILE_LABELS[k] for k in needed if not self.vars[k].get() or not Path(self.vars[k].get()).is_file()]
        label = FAMILIES[kind][0].split(' (')[0]
        if missing:
            self.note.set(f'Detected: {label}. Found what I could; still need: ' + ', '.join(missing)
                          + '. Put it next to the model or press Browse.')
        else:
            self.note.set(f'Detected: {label}. Everything found ✓ Press Save.')

    def kind_key(self):
        return next(key for key, (label, _) in FAMILIES.items() if label == self.kind.get())

    def layout_files(self):
        from .theme import PAPER_HI, INK, RED
        for child in self.files.winfo_children():
            child.destroy()
        needed = list(FAMILIES[self.kind_key()][1])
        if self.kind_key() == 'checkpoint':
            needed.append('vae')     # optional
        rows = [('engine', 'Image engine (sd-cli.exe)', self.engine)] + [(key, FILE_LABELS[key] + (' (optional)' if self.kind_key() == 'checkpoint' and key == 'vae' else ''), self.vars[key]) for key in needed]
        for key, label, var in rows:
            tk.Label(self.files, text=label, bg=PAPER_HI, fg=INK, font=('Bahnschrift SemiBold', 9)).pack(anchor='w', pady=(6, 1))
            row = tk.Frame(self.files, bg=PAPER_HI)
            row.pack(fill='x')
            tk.Entry(row, textvariable=var, bg='#1b1b24', fg=INK, insertbackground=RED, relief='flat', font=('Segoe UI', 9),
                     highlightthickness=1, highlightbackground=INK, highlightcolor=RED, width=58).pack(side='left', fill='x', expand=True, ipady=2)
            self.studio.chip(row, 'Browse', lambda k=key, v=var: self.browse(k, v), small=True).pack(side='left', padx=(6, 0))

    def browse(self, key, var):
        kinds = [('Engine', '*.exe')] if key == 'engine' else [('Model files', '*.gguf *.safetensors *.ckpt')]
        path = filedialog.askopenfilename(parent=self.window, title=FILE_LABELS.get(key, 'Image engine'), filetypes=kinds + [('All files', '*')])
        if path:
            var.set(path)
            if key == 'diffusion' and not self.name.get().strip():
                self.name.insert(0, Path(path).stem)

    def save(self):
        config = load_profiles()
        name = self.name.get().strip()
        if not name:
            self.note.set('Give the model a name first.')
            return
        kind = self.kind_key()
        profile = {'type': kind}
        for key in FAMILIES[kind][1] + (('vae',) if kind == 'checkpoint' else ()):
            profile[key] = self.vars[key].get().strip()
        required = FAMILIES[kind][1]
        missing = [FILE_LABELS[k] for k in required if not profile.get(k) or not Path(profile[k]).is_file()]
        if missing:
            self.note.set('Can\'t find: ' + ', '.join(missing) + '. Use Browse to pick the files.')
            return
        if self.editing and self.editing != name:
            config['models'].pop(self.editing, None)
        config['models'][name] = profile
        if self.engine.get().strip():
            config['engine'] = self.engine.get().strip()
        config['selected'] = name
        save_json(CONFIG, config)
        self.window.destroy()
        self.studio.reload_models(name)
        self.studio.status.set(f'Model "{name}" saved.')

    def remove(self):
        config = load_profiles()
        if len(config['models']) <= 1:
            self.note.set('Keep at least one model.')
            return
        if not messagebox.askyesno('Remove model', f'Remove "{self.editing}" from the list?\n(The files stay on your PC.)', parent=self.window):
            return
        config['models'].pop(self.editing, None)
        config['selected'] = next(iter(config['models']))
        save_json(CONFIG, config)
        self.window.destroy()
        self.studio.reload_models(config['selected'])
        self.studio.status.set('Model removed from the list.')
