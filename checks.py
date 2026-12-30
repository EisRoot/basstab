"""Signal tests. Isolated calibration tones with known attacks only, no reference songs."""
from pathlib import Path
import math
import numpy as np
from scipy import signal
import soundfile as sf
from structure import PIXELS, proposed_splits, measure_grid

SR=44100
TEST=Path(__file__).resolve().parent/'work'/'test'
TEST.mkdir(exist_ok=True,parents=True)

def tone(midi,duration,sr=SR,code=0):
    rng=np.random.default_rng(code)
    t=np.arange(round(duration*sr))/sr
    hz=440*2**((midi-69)/12)
    phase0=2*np.pi*(hz*t+.0025*hz*(1-np.exp(-t*26)))
    phase0+=.025*np.sin(2*np.pi*4.8*t)
    y=np.zeros_like(t)
    for partial in range(1,15):
        mag=(partial**-1.32 if partial>1 else (.11 if code%5==3 else 1.))
        y+=mag*np.sin(phase0*partial+rng.random()*6)*np.exp(-t*(1.6+.6*partial))
    y+=.045*rng.standard_normal(len(t))*np.exp(-t*46)
    y*=np.minimum(1,t/.004)*np.minimum(1,(t[-1]-t)/.014)
    y*=.43/(abs(y).max()+1.e-5)
    return y.astype('f4')

def clicktrack(bpm=120,duration=20.,meter=4,phi=.34,sr=SR):
    y=np.zeros(round(duration*sr),dtype='f4')
    for i,s in enumerate(np.arange(phi,duration-.06,60./bpm)):
        t=np.arange(round(.05*sr))/sr
        accent=i%meter==0
        tone=(.66 if accent else .39)*np.sin(t*2*np.pi*(1570 if accent else 810))*np.exp(-t*80)
        j=round(s*sr)
        y[j:j+len(tone)]+=tone
    return y

def testtrack(bpm=120,duration=20.,meter=4,phi=.34,sr=SR,spacing=1.,length=.83):
    met=clicktrack(bpm,duration,meter,phi,sr)
    bass=np.zeros_like(met)
    truth=[]
    for i,s in enumerate(np.arange(phi+4*60/bpm,duration-.32,spacing*60./bpm)):
        pitch=28+(i//3)%23
        d=min(duration-s-.02,length*spacing*60./bpm)
        j=round(s*sr)
        x=tone(pitch,d,sr,i)
        bass[j:j+len(x)]+=x
        truth.append((float(s),float(s+d),pitch))
    return np.stack((bass,met),axis=1),truth

def test_grid():
    for bpm,mt in [(89,4),(125.7,3),(156,4),(72,4),(200,4)]:
        data,_=testtrack(bpm=bpm,duration=37.,meter=mt,phi=.34)
        grid=measure_grid(data)
        print('grid',bpm,mt,grid,flush=True)
        assert abs(grid.bpm-bpm)<.15
        assert abs(grid.first-.34)<.032
        assert grid.meter==mt

def long_test():
    path=TEST/'reference.wav'
    lengths=np.diff(np.r_[PIXELS,2080])*0.053
    silence=[.45,.36,.54,.4,.37,.98,0.]
    dt=np.r_[0,np.cumsum(lengths)]
    spans=[]
    for i,dur in enumerate(lengths):
        data,_=testtrack(80+i*11,dur-silence[i],phi=.075,sr=16000)
        k=round(dur*16000)-len(data)
        spans.append(np.pad(data,((0,k),(0,0))))
    sf.write(path,np.concatenate(spans),16000,subtype='PCM_16')
    return path,dt

def test_split():
    p,b=long_test()
    s=proposed_splits(p)
    print('computed',s['cuts'],'expected',b,'errors',s['cuts']-b)
    print(s['boundaries'])
    assert np.max(abs(s['cuts']-b))<1.2


def verify_transcription():
    from transcribe import transcribe
    from structure import Grid
    from isolate import classify
    from fingering import assign,validate
    from visuals import ScoreView
    for spacing in [1.,.5,.25]:
        x,gt=testtrack(duration=20.,spacing=spacing)
        g=Grid(120.,.34,4,1.,.5)
        assert classify(x)[0]=='left'
        assert classify(x[:,::-1])[0]=='right'
        notes,meta=transcribe(x[:,0],g)
        hit=sum(any(abs(n.start-s)<.05 and n.midi==key for n in notes) for s,e,key in gt)
        print('Onset / pitch matches',spacing,hit,len(gt),'recognized',len(notes))
        assert hit/len(gt)>.92 and hit/len(notes)>.93
        tuning=assign(notes)
        validate(notes,tuning)
        score=ScoreView(1,notes,20.,g,tuning,title='测试音')
        for n in notes:
            assert score.get_state((n.start+n.end)*.5)[1]>=0
    assert not transcribe(x[:,1],g)[0]
    for freq in [23,26,28,33,41,52,64]:
        from transcribe import Note
        buf=[Note(0,1,freq)]
        key=assign(buf)
        validate(buf,key)
        assert key==('BEADG' if freq<26 else 'DADG' if freq<28 else 'EADG')

def smoke_movie():
    from transcribe import transcribe
    from visuals import ScoreView
    from fingering import assign
    from encode import render,verify
    source=TEST/'calibration.wav'
    y,_=testtrack(125.7,12.,3,.34,spacing=.5)
    sf.write(source,y,44100)
    g=measure_grid(y)
    notes,_=transcribe(y[:,0],g)
    score=ScoreView(1,notes,12.,g,assign(notes),title='测试音  /  弦位与节拍')
    result=TEST/'preview.mp4'
    frames=render(score,source,0.,result,TEST)
    meta=verify(result,score,source,0.,frames)
    print('Verified calibration movie',meta)

if __name__=='__main__':
    import sys
    if '--preview' in sys.argv:smoke_movie()
    else:
        test_split()
        test_grid()
        verify_transcription()
