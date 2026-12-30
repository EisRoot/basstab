"""Bass-line transcription: neural F0, spectral evidence, onsets and monophonic decoding.
All timings, including the rests, stay in the source recording's coordinates.
"""
from __future__ import annotations
from dataclasses import dataclass,asdict
from importlib.util import find_spec
from pathlib import Path
import functools
import numpy as np
from scipy import fft, ndimage as ndi, signal
import soxr
import onnxruntime as ort
from swift_f0 import SwiftF0
from structure import Grid, db, runs

FPS=100
MIDIS=np.arange(23,65)
LO=int(MIDIS[0])

@dataclass
class Note:
    start:float
    end:float
    midi:int
    confidence:float=1.0
    string:int=0
    fret:int=0
    def pack(self):
        return {k:(round(float(v),5) if k in ['start','end','confidence'] else int(v))
                for k,v in asdict(self).items()}

def nname(midi,octave=True):
    k=int(midi)
    return ('C','C♯','D','E♭','E','F','F♯','G','A♭','A','B♭','B')[k%12]+(str(k//12-1) if octave else '')

def scale(x):
    return x/max(float(np.percentile(x,99.6)),float(x.max())*.04,1.e-7)

@functools.lru_cache(maxsize=1)
def neural_models():
    loc=Path(find_spec('basic_pitch').origin).parent/'saved_models/icassp_2022/nmp.onnx'
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=2
    opts.inter_op_num_threads=1
    opts.add_session_config_entry('session.intra_op.allow_spinning','0')
    opts.log_severity_level=3
    bp=ort.InferenceSession(str(loc),opts,providers=['CPUExecutionProvider'])
    return SwiftF0(threads=1,spin=False),bp

def neural_estimates(x,sr,T):
    sf,bp=neural_models()
    probs=[]
    for speed in (1.72,2.08):
        audio=soxr.resample(x,sr,16000./speed)
        r=sf.detect(audio,16000,fmin=48,fmax=360*speed)
        pc=69+12*np.log2(np.maximum(1.,r.pitch_hz)/speed/440.)
        probs.append((np.interp(T,r.timestamps*speed,pc),np.interp(T,r.timestamps*speed,r.confidence)))
    # Raising the input one octave places the lowest bass notes inside the model's most sensitive bins.
    y=soxr.resample(x,sr,11025)
    hop=128*256
    pad=22*256
    nw=int(np.ceil(len(y)/hop))
    y=np.pad(y,(pad,43844))
    frames=[];attacks=[]
    for i in range(0,nw,8):
        buf=np.stack([y[k*hop:k*hop+43844] for k in range(i,min(i+8,nw))])[:,:,None]
        note,onset=bp.run(['StatefulPartitionedCall:1','StatefulPartitionedCall:2'],{'serving_default_input_2:0':buf})
        frames.append(note[:,22:150,MIDIS+12-21].reshape(-1,len(MIDIS)))
        attacks.append(onset[:,22:150,MIDIS+12-21].reshape(-1,len(MIDIS)))
    def expand(xx):
        a=np.concatenate(xx)
        ts=np.arange(len(a))*256./11025
        return np.stack([np.interp(T,ts,ch) for ch in a.T],axis=1).astype('f4')
    return probs,expand(frames),expand(attacks)

def tonal_evidence(y,T,tune):
    # Estimate sub-bin spectral peaks, then vote for possible fundamentals of each harmonic.
    sr=4000
    wlen=640
    block=40
    win=signal.windows.hann(wlen).astype('f4')
    nfft=2048
    freq=440*2**((MIDIS+tune-69)/12)
    tau=sr/freq
    lo=np.floor(tau).astype(int);frac=tau-lo
    corrwin=signal.correlate(win,win,mode='full')[wlen-1:]
    compensation=np.maximum(.52,corrwin[lo]/corrwin[0])
    data=np.lib.stride_tricks.sliding_window_view(np.pad(y,(wlen//2,wlen)),wlen)[::block][:len(T)]
    tones=np.zeros((len(T),len(MIDIS)),dtype='f4')
    ac=np.zeros_like(tones)
    for start in range(0,len(data),420):
        frames=data[start:start+420]*win
        F=fft.rfft(frames,n=nfft)
        mag=(F.real**2+F.imag**2)
        cor=fft.irfft(mag,n=nfft,axis=1)[:,:int(tau.max())+3]
        cor=cor/(cor[:,0:1]+1e-9)
        c=((1-frac)*cor[:,lo]+frac*cor[:,lo+1])/compensation
        ac[start:start+len(frames)]=np.clip(c,-.3,1.)
        m=np.sqrt(mag[:,:650])
        mx=m.max(axis=1,keepdims=True)
        xx=m[:,1:-1]
        i,j=np.where((xx>m[:,2:])&(xx>=m[:,:-2])&(xx>.037*mx))
        j+=1
        good=j>10
        i=i[good];j=j[good]
        logl=np.log(m[i,j-1]+1e-12)
        cent=np.log(m[i,j]+1e-12)
        logr=np.log(m[i,j+1]+1e-12)
        off=.5*(logl-logr)/np.minimum(-1.e-5,logl-2*cent+logr)
        hz=(j+off)*(sr/nfft)
        p=69+12*np.log2(hz/440)-tune
        ampl=(m[i,j]/(mx[i,0]+1.e-9))**.77*np.minimum(1.,(420/hz)**.7)
        total=np.bincount(i,weights=ampl,minlength=len(frames))
        C=np.zeros((len(frames),len(MIDIS)))
        # Broader vote at low F0 to account for a short window.
        widths=np.clip(.33+12/hz,.36,.75)
        for h in range(1,10):
            guess=p-12*np.log2(h)-LO
            k=np.rint(guess).astype(int)
            weight=ampl/(h**.39)
            for dk in (-1,0,1):
                ix=k+dk
                use=(ix>=0)&(ix<len(MIDIS))
                val=weight*np.exp(-.5*((ix-guess)/widths)**2)
                np.add.at(C,(i[use],ix[use]),val[use])
        tones[start:start+len(frames)]=np.minimum(1.,C/(total[:,None]+1.e-7)*1.32)
    return ac,tones

def get_attacks(x,n):
    """Find increases in short-term volume and in spectral energy above the fundamental."""
    size=384
    y=np.pad(x,(size//2,size))
    frames=np.lib.stride_tricks.sliding_window_view(y,size)[::80][:n]
    window=signal.windows.hann(size).astype('f4')
    energy=np.sqrt((frames**2).mean(axis=-1))
    mag=np.abs(fft.rfft(frames*window,n=512))
    mag=np.log1p(mag[:,2:158]*2.3)
    diff=np.maximum(0,mag-np.roll(mag,2,axis=0))
    diff[:2]=0
    flux=diff[:,:11].sum(1)+.66*diff[:,11:].sum(1)
    flux=ndi.gaussian_filter1d(flux,.72)
    loc=ndi.maximum_filter1d(flux,121)
    flux=np.maximum(0,flux-.62*ndi.uniform_filter1d(flux,14))
    strength=np.clip(flux/(.55*loc+.32*np.percentile(flux,98)+.0001),0,1.3)
    rms=db(energy+1e-8)
    floor=np.percentile(rms,94)
    rms=np.clip(rms-floor,-75,16)
    # An increase in amplitude after a dip also indicates a new pluck of the same pitch.
    before=ndi.minimum_filter1d(rms,5,origin=2)
    after=ndi.maximum_filter1d(rms,6,origin=-3)
    change=after-before
    return rms,strength,change

def evidence(bass,sr=44100):
    x=bass.astype('f4',copy=False)
    scale_amp=max(float(np.percentile(abs(x),99.93))*1.1,1e-6)
    x=np.clip(x/scale_amp,-1.3,1.3)
    T=np.arange(int(np.ceil(len(x)/sr*FPS)))/FPS
    audio8k=soxr.resample(x,sr,8000)
    rms,flux,gain=get_attacks(audio8k,len(T))
    neural,bp,bon=neural_estimates(x,sr,T)
    # Estimate common fine tuning from stable, strong notes. Do not transpose the performance.
    z=0.;n=0
    for freq,conf in neural:
        mask=(conf>.7)&(rms>-19)&(np.abs(np.gradient(freq))<.074)&(freq>=LO-.45)&(freq<64.5)
        z+=np.exp(2j*np.pi*freq[mask]).sum()
        n+=mask.sum()
    tune=0.
    if n>35 and abs(z)/n>.32:
        tune=float(np.clip(np.angle(z)/(2*np.pi),-.4,.4))
        if abs(tune)<.05:tune=0.
    ac,harm=tonal_evidence(soxr.resample(x,sr,4000),T,tune)
    f0=np.zeros_like(ac)
    for pc,conf in neural:
        g=np.exp(-.5*((pc[:,None]-tune-MIDIS)/.47)**2)
        f0+=.5*g*conf[:,None]
    # Agreement among three independent estimators, with octave rejection from periodicity.
    bpv=np.clip((bp-.085)*1.35,0,1.1)
    pitch=1.85*f0+1.03*ac+2.22*harm+1.36*bpv
    return dict(rms=rms,flux=flux,gain=gain,bp=bp,bon=bon,f0=f0,harm=harm,ac=ac,pitch=pitch,tune=tune)

def viterbi(margin,flux):
    # The extra state represents a rest. Costs are lower next to a detected attack.
    n,count=margin.shape
    keys=np.r_[MIDIS,0]
    gap=np.abs(keys[:,None]-keys[None,:])
    jump=6.+.055*np.minimum(gap,15)+1.25*(gap==1)+.8*(gap==12)
    jump[-1,:]=3.3
    jump[:,-1]=3.5
    np.fill_diagonal(jump,0.)
    jump=jump.astype('f4')
    score=np.zeros(count+1,dtype='f4')
    track=np.empty((n,count+1),dtype=np.uint8)
    idx=np.arange(count+1)
    onset=ndi.maximum_filter1d(np.minimum(flux,1.),7)
    for i in range(n):
        m=score[:,None]-jump*(1.-.56*onset[i])
        k=m.argmax(axis=0)
        score=m[k,idx]
        score[:count]+=margin[i]
        score-=score.max()
        track[i]=k
    out=np.zeros(n,dtype=int)
    k=score.argmax()
    for i in range(n-1,-1,-1):
        out[i]=keys[k]
        k=track[i,k]
    return out

def near_grid(t,grid,div=4):
    if not grid or not grid.exact:return 1.e3
    period=grid.beat/div
    return abs((t-grid.first+.5*period)%period-.5*period)

def decode(ev,duration,grid=None,mixed=False,threshold=0.):
    rms=ev['rms']
    pitch=ev['pitch']
    flux=ev['flux']
    gain=ev['gain']
    bon=ev['bon']
    bp=ev['bp']
    f0=ev['f0']
    # Higher gate in separated audio to reject drum bleed and residual low-frequency rumble.
    local=ndi.maximum_filter1d(rms,550)
    gate=(-25 if mixed else -33)+.42*np.clip(local,-8,0)
    base=(2.75 if mixed else 2.38)+threshold
    penalty=.07*np.maximum(0,-rms-15)+.58*np.maximum(0,gate-rms)
    margin=(pitch-(base+penalty[:,None])).astype('f4')
    weak=(f0<.18)&(bp<.25)&(ev['harm']<.54)
    margin[weak]-=.64
    attack=np.clip(flux*.87+np.clip((gain-3)/15,0,1)*.55,0,1)
    # Very short plucks may contain only 3 or 4 periods. Concentrated harmonics
    # following an attack are useful even if model pitch confidence ramps up slowly.
    after=ndi.maximum_filter1d(attack,11,origin=5)
    tone=np.maximum(0,np.minimum(1.,(ev['harm']-.22)*2.6))
    onset_boost=.64 if not mixed else .56
    margin+=(onset_boost*after[:,None]*tone)
    path=viterbi(margin,attack)
    bounds=np.r_[0,np.flatnonzero(path[1:]!=path[:-1])+1,len(path)]
    # Time the leading edge from spectral flux instead of the centre of a pitch analysis window.
    peaks=signal.find_peaks(flux,distance=6,prominence=.045,height=.072)[0]
    pieces=[]
    for a,b in zip(bounds[:-1],bounds[1:]):
        if path[a]==0 or b-a<4:continue
        k=int(path[a])-LO
        seg=margin[a:b,k]
        if seg.max()<.13 or (b-a<7 and seg.mean()<.48):continue
        picks=peaks[(peaks>=a+7)&(peaks<=b-5)]
        splits=[int(a)]
        for pk in picks:
            if pk-splits[-1]<7:continue
            w=slice(pk-3,min(pk+5,b))
            change=gain[w].max()
            on=bon[w,k].max()
            j=float(flux[pk])
            agree=near_grid((pk-.3)/FPS,grid)<.032
            q=max(.12,on)
            # Nearby neural onset, transient or large gain jump must support a repeated note.
            r=1.25*j+.78*np.clip((change-1.8)/10,0,1)+.76*np.clip((q-.19)/.43,0,1)+.13*agree
            if (r>1.09 or (change>=9 and j>.17) or (j>.73 and on>.29)) and (j>.115 or change>7):
                if rms[pk:min(b,pk+6)].max()>=gate[pk]+3:
                    splits.append(int(pk))
        splits.append(int(b))
        for st,en in zip(splits[:-1],splits[1:]):
            if en-st<5: continue
            y=margin[st:en,k]
            conf=float(np.clip(.3+.21*np.mean(np.clip(y,-.6,3.2)),.04,.995))
            pieces.append([st,en,k+LO,conf])
    # Suppress passing analysis states inside a slide/key change. Join a one-frame dropout.
    joined=[]
    for a,b,k,c in pieces:
        if joined:
            last=joined[-1]
            dist=a-last[1]
            if last[2]==k and dist<=4 and flux[max(0,a-2):a+3].max()<.12 and gain[max(0,a-2):a+3].max()<4:
                last[1]=b;last[3]=max(c,last[3]);continue
        if b-a<7 and (c<.43 or not np.any(attack[max(0,a-5):a+4]>.26)):continue
        if mixed and c<.39 and b-a<15:continue
        joined.append([a,b,k,c])
    notes=[]
    for i,(a,b,k,c) in enumerate(joined):
        use=peaks[(peaks>=a-6)&(peaks<=min(b-4,a+5))]
        s=a/FPS
        if len(use):
            val=flux[use]*np.exp(-.5*((use-a)/3.8)**2)
            pick=use[np.argmax(val)]
            if val.max()>.092:s=max(0.,(pick-.28)/FPS)
        # Refine a gradual-increase estimate if there is a sharp transition out of silence.
        if i==0 or a-joined[i-1][1]>=4:
            before=int(round(s*FPS))
            window=rms[max(0,before-4):before+6]
            if len(window)>3 and window[0]<gate[a]-7 and window[-1]>gate[a]+8:
                idx=np.flatnonzero(window>gate[a]+2)
                if len(idx): s=(max(0,before-4)+idx[0]+1.35)/FPS
        e=min(duration,b/FPS)
        if notes and notes[-1].end>s:notes[-1].end=s
        if e-s>.042:notes.append(Note(float(s),float(e),int(k),c))
    notes=[n for n in notes if n.end-n.start>.043]
    return notes,path

def transcribe(bass,grid=None,mixed=False,threshold=0.,save=None):
    if len(bass)<4410 or np.std(bass)<1.e-6: return [],{'tune':0.,'duration':len(bass)/44100.}
    ev=evidence(bass)
    notes,path=decode(ev,len(bass)/44100.,grid,mixed=mixed,threshold=threshold)
    if save:np.savez_compressed(save,path=path,**ev)
    return notes,dict(tune=float(ev['tune']),duration=len(bass)/44100.,
                      notes=len(notes),coverage=sum(n.end-n.start for n in notes)/(len(bass)/44100.),
                      uncertain=sum(n.confidence<.49 for n in notes))
