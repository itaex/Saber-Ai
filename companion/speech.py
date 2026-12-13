"""Local faster-whisper transcription in a cancellable, short-lived process."""
import json
import sys
from .input_support import AudioSource, audio_16k
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'python_vendor'))


def output(value):
    print(json.dumps(value), flush=True)


def load_model(request):
    from faster_whisper import WhisperModel
    name=request.get('speech_model') or 'small'
    if name not in ('base','small','medium'):
        name='small'
    cached=sorted((ROOT/f'model/whisper/models--Systran--faster-whisper-{name}/snapshots').glob('*/model.bin'))
    return WhisperModel(str(cached[-1].parent) if cached else name, device='cpu', compute_type='int8',
                        cpu_threads=4, download_root=str(ROOT/'model/whisper'))


def transcribe(model,audio,request):
    segments,info=model.transcribe(audio,beam_size=5,vad_filter=True,
        language=request.get('speech_language') or None, temperature=0,
        vad_parameters={'min_silence_duration_ms':500},
        condition_on_previous_text=False)
    text=' '.join(s.text.strip() for s in segments if s.no_speech_prob<.65 and s.avg_logprob>-1.0).strip()
    return text,info.language


def main():
    request = json.loads(sys.stdin.readline())
    from faster_whisper import WhisperModel
    import numpy as np
    model=load_model(request)
    if request.get('prepare'):
        output({'text':'Speech model ready.'})
        return
    if request.get('file'):
        audio = request['file']
    else:
        import sounddevice as sd
        chunks=[]
        # Record a bounded phrase; transcription does not execute the words.
        with AudioSource(sd,request.get('microphone_device'),request.get('audio_source') or 'microphone') as stream:
            output({'listening':True})
            speech=False
            quiet=0
            for _ in range(150):
                chunk=stream.read()
                chunks.append(chunk)
                level=float(np.sqrt(np.mean(chunk*chunk)))
                if level>.012:
                    speech=True
                    quiet=0
                elif speech:
                    quiet+=1
                if speech and quiet>=15:
                    break
        audio=np.concatenate(chunks)
    output({'transcribing':True})
    text,language=transcribe(model,audio,request)
    if not text:
        raise RuntimeError('No speech recognized. Try speaking closer to the microphone.')
    output({'text':text,'language':language})


if __name__=='__main__':
    try:
        main()
    except Exception as error:
        output({'error':str(error)})
