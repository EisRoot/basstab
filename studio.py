from pathlib import Path
import numpy as np
import json
from scipy import signal,ndimage as ndi,fft
import soundfile as sf
import soxr
from collections import Counter
R=Path(__file__).resolve().parent
WORK=R/'work/score2'
JOB=R/'work/jobs'/json.loads((WORK/'source.json').read_text())['key']
SRC=R/'work/inbox'/json.loads((JOB/'request.json').read_text())['files'][0]/'audio.mp3'
FS=48000
D=np.memmap(WORK/'master.f32',dtype='f4',mode='r').reshape(-1,2)
orig=[None]+[json.load(open(JOB/f'{i:02d}/score.json')) for i in range(1,8)]
BPM=[0]+[s['grid']['bpm'] for s in orig[1:]]
CUTS=[s['start'] for s in orig[1:]]+[len(D)/FS]
NAMES=[None]+[s['title'].replace(' – ',' - ') for s in orig[1:]]
SHORT=[None,'安多','Stripped','Green','两只老虎','The Cry','balahood','TELL 1025']
def sound(a,b,sr=FS,mode='mid'):
    z=D[max(0,round(a*FS)):round(b*FS)]
    if mode=='mid':z=z.mean(1)
    elif mode=='side':z=(z[:,0]-z[:,1])/2
    if sr!=FS:z=soxr.resample(z,FS,sr)
    return z
def bass(i,sr=44100):
    x,fs=sf.read(JOB/f'{i:02d}/bass.flac',dtype='float32')
    return x if sr==fs else soxr.resample(x,fs,sr)
def db(x):return 20*np.log10(np.maximum(x,1.e-9))
def hz(midi):return 440*2**((midi-69)/12)
def name(m,flat=False):
    tones=('C','Db','D','Eb','E','F','Gb','G','Ab','A','Bb','B') if flat else ('C','C#','D','D#','E','F','F#','G','G#','A','A#','B')
    return tones[int(m)%12]+str(int(m)//12-1)
def peaks(x,sr=FS,cap=8,lo=24,hi=1500):
    n=fft.next_fast_len(max(sr,len(x)*3))
    z=abs(fft.rfft(x*np.hanning(len(x)),n=n))*4/len(x)
    ids=signal.find_peaks(z)[0];ids=ids[(ids*sr/n>=lo)&(ids*sr/n<=hi)]
    ids=ids[np.argsort(-z[ids])[:cap]]
    return [(round(float(i*sr/n),1),round(float(db(z[i])),1)) for i in ids]
def bow(a,b):
    x=sound(a,b)
    m=len(x)//240
    v=db(np.sqrt((x[:m*240].reshape(-1,240)**2).mean(1)))
    high=db(np.sqrt((np.diff(x[:m*240].reshape(-1,240),axis=1)**2).mean(1)))
    for lo,hi in np.flatnonzero(np.diff(np.r_[0,(v>-63)+0,0])).reshape(-1,2):
        if hi-lo<1:continue
        pk=peaks(x[lo*240:(min(hi,lo+12))*240],cap=3,lo=40,hi=9200)
        print(f'{a+lo*.005:9.3f} | {a+hi*.005:9.3f}  {round((hi-lo)*5):5d}ms {v[lo:hi].max():5.1f} hi {high[lo:hi].max():5.1f}',pk)
if __name__=='__main__':
    for a in [41.29,*CUTS[1:-1],2370.51]:
        print('=====',a)
        bow(a-2 if a!=1947.48 else a-9,a+6 if a!=1947.48 else a+13)

def evidence_path(i):return WORK/'analysis'/f'ev{i}.npz'
def ev(i):
    p=evidence_path(i)
    if not p.exists():
        import transcribe
        e=transcribe.evidence(bass(i))
        np.savez(p,**e)
        return e
    return dict(np.load(p))
STARTS=[0,41.2965,371.8421,702.3873,1101.6603,1377.6603,1630.7512,1952.5694,2370.8]
from dataclasses import dataclass
@dataclass(frozen=True)
class Bar:
    number:int
    num:int
    den:int
    bpm:int
    time:float
    tick:int
    @property
    def tempo(self):return 60./self.bpm
    @property
    def length(self):return self.num*4/self.den
    @property
    def ticks(self):return round(self.length*24)
    @property
    def stop(self):return self.time+self.length*self.tempo
    def sec(self,t):return self.time+t/24*self.tempo
PLAN=[[],[(178,4,4,130)],[(44,4,4,118),(70,6,8,118),(65,4,4,118)],[(68,4,4,65),(32,4,4,130),(16,4,4,65),(5,6,4,65)],[(96,4,4,84)],[(86,4,4,83)],[(143,4,4,110)],[(190,4,4,109)]]
def make_bars(i):
    t=STARTS[i];tick=0;bars=[]
    for count,num,den,bpm in PLAN[i]:
        for j in range(count):
            b=Bar(len(bars)+1,num,den,bpm,t,tick);bars.append(b); t=b.stop;tick+=b.ticks
    return bars
BARS=[[]]+[make_bars(i) for i in range(1,8)]
def nraw(i):
    return [(x['start']+CUTS[i-1],x['end']+CUTS[i-1],x['midi'],x['confidence']) for x in orig[i]['notes']]
def barno(i,t):
    import bisect
    return min(len(BARS[i]),bisect.bisect_right([b.time for b in BARS[i]],t))
def showraw(i,l=1,r=1000,form=0):
    notes=nraw(i)
    for bar in BARS[i][l-1:r]:
        a=bar.time;e=bar.stop; b=bar.tempo;f=.121*b
        out=[]
        for s,t,m,c in notes:
            if s>=a-f and s<e-f:
                x=(s-a)/b
                y=(t-s)/b
                if form==0:out.append(f'{x:4.2f}{name(m)}:{y:.2f}' + ('?' if c<.55 else ''))
                if form==1:out.append(f'{round(x*4):X}{name(m)}'+('?' if c<.55 else ''))
                if form==2:out.append(f'{x:4.2f}/{name(m)}:{y:.2f}({int(c*100)})')
        print('%3d'%(bar.number)+' '+' '.join(out))
def describe(i,b0,b1):
    e=ev(i)
    for bar in BARS[i][b0-1:b1]:
      print(bar.number)
      for ix in range(round(bar.length*4)):
        a,b=[int(round((bar.time+x*bar.tempo/4-CUTS[i-1])*100)) for x in (ix,ix+1)]
        v=slice(max(0,a),b)
        pitch=e['pitch'][v];mean=pitch.mean(0);mx=mean.argsort()[::-1][:2]
        print(f'{ix:2}:'+','.join(f"{name(j+23)} {mean[j]:.1f}" for j in mx), 'rms',round(float(e['rms'][v].mean()),1),'flux',round(float(e['flux'][a-3:a+5].max()),2))
