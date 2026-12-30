"""Bass isolation. A split rehearsal bus or a clean stem bypasses the full mix separator."""
from pathlib import Path
from fractions import Fraction
import hashlib
import functools
import numpy as np
from scipy import signal, fft
import soxr
from structure import db

ROOT=Path(__file__).resolve().parent

@functools.lru_cache(maxsize=2)
def load_demucs(variant='bass'):
    import torch
    from demucs.htdemucs import HTDemucs
    from demucs.states import load_model
    torch.set_num_threads(2)
    spec={'bass':('d12395a8-e57c48e6.th','e57c48e6b0e38af4f7118d7bd08c49f0a0c0edf7d09143bdd902ea0d237303e6'),
          'general':('955717e8-8726e21a.th','8726e21a993978c7ba086d3872e7608d7d5bfca646ca4aca459ffda844faa8b4')}
    filename,digest=spec[variant]
    path=ROOT/'models'/filename
    with open(path,'rb') as file:
        if hashlib.file_digest(file,'sha256').hexdigest()!=digest:raise ValueError('分轨模型文件不完整。')
    with torch.serialization.safe_globals([HTDemucs,Fraction,(np._core.multiarray.scalar,"numpy.core.multiarray.scalar"),
            np.dtype,np.dtypes.Float64DType,np.dtypes.Float32DType,np.dtypes.Int64DType]):
        pack=torch.load(path,map_location='cpu',weights_only=True)
    model=load_model(pack).eval()
    return model

def demix(y,progress=None,variant='bass',overlap=.21):
    """Overlap-add in sample time. Retain only the bass prediction to bound peak memory."""
    import torch
    m=load_demucs(variant)
    assert m.samplerate==44100
    src=m.sources.index('bass')
    n=len(y)
    num=int(44100*m.segment)
    fade=round(num*overlap)
    hop=num-fade
    p=max(1,round(44100*.18))
    nfr=max(1,int(np.ceil((n+2*p-num)/hop))+1)
    padded=nfr*hop+fade
    padleft=(padded-n)//2
    ref=np.mean(y,axis=1)
    mu=float(ref.mean())
    std=max(1e-6,float(ref.std()),float(y.std())*.3)
    x=torch.from_numpy(np.pad(((y-mu)/std).T,((0,0),(padleft,padded-n-padleft))).copy())
    result=np.zeros(padded,'f4')
    blend=np.sin(np.linspace(0,np.pi*.5,fade,dtype='f4'))**2
    with torch.inference_mode():
        for k in range(nfr):
            a=hop*k
            frag=x[None,:,a:a+num].contiguous()
            if frag.std()>.0003:
                pred=m(frag)[0,src].mean(dim=0).cpu().numpy()*std
                if k>0:pred[:fade]*=blend
                if k+1<nfr:pred[-fade:]*=blend[::-1]
                result[a:a+num]+=pred
            if progress:progress((k+1)/nfr)
    return result[padleft:padleft+n].copy()

def metrics(x,sr=44100):
    y=soxr.resample(x,sr,6000)
    m=len(y)//720
    if m<1: return dict(purity=0.,low=0.,level=-180.,duty=0.,transient=0.,below=0.,tonal=0.)
    w=signal.windows.hann(720).astype('f4')
    P=np.abs(fft.rfft(y[:m*720].reshape(-1,720)*w,n=1024,axis=1))**2
    total=P[:,3:].sum(1)+1.e-12
    l=P[:,5:32].sum(1)
    lm=P[:,5:59].sum(1)
    loud=total>max(1.e-7,np.percentile(total,96)*.001)
    duty=loud.mean()
    lf=l>max(1.e-7,np.percentile(total,96)*.0008)
    if not loud.any():
        return dict(purity=0.,low=0.,level=-180.,duty=0.,transient=0.,below=0.,tonal=0.)
    amp=P[:,5:32]
    pk=amp.argmax(1)
    mask=np.abs(np.arange(amp.shape[1])-pk[:,None])<=1
    peakmass=(amp*mask).sum(1)/(l+1.e-12)
    tonal=np.median(peakmass[lf]) if lf.any() else 0
    bright=P[:,84:].sum(1)/(total+1.e-12)
    below=np.sum(l)/np.sum(total)
    mono=np.median(lm[loud]/total[loud])
    return dict(purity=float(mono),low=float(np.median((l/total)[loud])),level=float(db(np.std(y))),
                duty=float(duty),transient=float(np.mean(bright[loud]>.20)),below=float(below),tonal=float(tonal))

def classify(y,sr=44100):
    # Explicitly test both channels. A click channel may have a higher peak than the bass.
    features=[metrics(c,sr) for c in y.T]
    corr=float(np.mean(y[:,0]*y[:,1])/(y[:,0].std()*y[:,1].std()+1.e-12))
    def clean(a):
        # Short notes can share a 120 ms analysis frame and spread its peak.
        # Very little treble and a strongly bass-weighted channel are independent clues.
        normal=a['purity']>.89 and a['below']>.58 and a['tonal']>.70 and a['transient']<.18
        rapid=a['purity']>.94 and a['below']>.73 and a['low']>.72 and a['tonal']>.6 and a['transient']<.045
        return normal or rapid
    def muted(a):return a['duty']<.36 or a['below']<.013 or a['level']<-70
    scores=[a['low']*.40+a['purity']*.32+a['tonal']*.22+.16*a['duty']-.24*a['transient'] for a in features]
    k=int(np.argmax(scores))
    if clean(features[k]) and (muted(features[1-k]) or scores[k]>scores[1-k]+.10 or corr<.2):
        mode=['left','right'][k]
    elif min(a['purity'] for a in features)>.91 and all(clean(c) for c in features):
        mode='stem'
    elif muted(features[1-k]) and not muted(features[k]) and corr<.65:
        mode=['mix_left','mix_right'][k]
    elif (corr<-.55):mode='mix_left'
    else:mode='mix'
    return mode,dict(channels=features,corr=corr,scores=scores)

def isolate(y,mode='auto',progress=None,variant='bass'):
    guess,info=classify(y)
    if mode=='auto':mode=guess
    info.update(mode=mode,guess=guess)
    if mode in ('left','right','stem'):
        bass=y.mean(1) if mode=='stem' else y[:,int(mode=='right')]
    else:
        mix=y
        if mode in ('mix_left','mix_right'):
            mix=np.repeat(y[:,int(mode=='mix_right'),None],2,axis=1)
        bass=demix(mix,progress=progress,variant=variant)
    # DC and subsonic cleanup, forward-backward filtering preserves note-on times.
    bass=signal.sosfiltfilt(signal.butter(3,22,btype='highpass',fs=44100,output='sos'),bass).astype('f4')
    info['rms_db']=float(db(bass.std()))
    info['relative_db']=float(db(bass.std()/(y.std()+1e-9)))
    return bass,info
