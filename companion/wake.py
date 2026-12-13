"""Local wake phrase listener; only addressed commands leave this process."""
import collections
import json
import queue
import re
import sys
import time
from .speech import load_model, transcribe, output
from .input_support import AudioSource, audio_16k


def addressed_command(text):
    match=re.match(r'^\s*(?:(?:hey|hello|hi|okay|ok)\s*[,!.]?\s+)?(?:saber|sabre)\b[\s,!.:;-]*(.*)$',text,re.I)
    return match.group(1).strip() if match else None


def main():
    request=json.loads(sys.stdin.readline())
    import numpy as np
    import sounddevice as sd
    model=load_model(request)
    audio_queue=queue.Queue(maxsize=200)
    def callback(data,frames,timing,status):
        try:
            audio_queue.put_nowait(data.mean(axis=1))
        except queue.Full:
            pass
    pre=collections.deque(maxlen=3)
    chunks=[]
    quiet=0
    noise=.002
    awaiting=0
    with AudioSource(sd,request.get('microphone_device'),request.get('audio_source') or 'microphone') as stream:
        output({'wake_ready':True})
        while True:
            chunk=stream.read()
            level=float(np.sqrt(np.mean(chunk*chunk)))
            threshold=max(.004,min(.025,noise*2.8))
            voiced=level>threshold
            if not chunks:
                pre.append(chunk)
                if not voiced:
                    noise=.97*noise+.03*level
                    if awaiting and time.monotonic()>awaiting:
                        awaiting=0
                        output({'wake_ready':True})
                    continue
                chunks=list(pre)
                quiet=0
            else:
                chunks.append(chunk)
                quiet=0 if voiced else quiet+1
            if quiet<10 and len(chunks)<150:
                continue
            audio=np.concatenate(chunks)
            chunks=[]
            pre.clear()
            text,language=transcribe(model,audio,request)
            command=addressed_command(text)
            if command is not None:
                output({'wake_detected':True})
                if not command:
                    awaiting=time.monotonic()+10
            elif awaiting and time.monotonic()<awaiting:
                command=text
            if command:
                output({'command':command})
                return
            # Discard buffered background audio accumulated during inference.
            stream.drain()


if __name__=='__main__':
    try:
        main()
    except Exception as error:
        output({'error':str(error)})
