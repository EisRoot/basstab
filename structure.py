"""Decode the user recording, measure its gaps, and estimate a metronome grid."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from pathlib import Path
import subprocess
import numpy as np
from scipy import ndimage as ndi, signal, fft, optimize

NAMES = ['安多','THERE THERE – Stripped','THERE THERE – Green','两只老虎',
         'THERE THERE – The Cry','THERE THERE – balahood','TELL 1025']
SHORT = ['安多', 'Stripped', 'Green', '两只老虎', 'The Cry', 'balahood', 'TELL 1025']
# Screenshot timeline, in horizontal pixels. The last clip continues beyond the crop.
PIXELS = np.array([24., 308., 592., 937., 1175., 1392., 1679.])
PIXELS -= PIXELS[0]
FMTS='mp3,flac,wav,mov,mp4,m4a,3gp,3g2,mj2,aac,ogg,aiff'

def ffinput(path,start=0.,length=None):
    return ['ffmpeg','-v','error','-nostdin','-protocol_whitelist','file,pipe','-format_whitelist',FMTS,
            *(['-ss',f'{start:.8f}'] if start else []),'-i',str(path),
            *(['-t',f'{length:.8f}'] if length else []),'-map','0:a:0','-vn','-sn','-dn']

def audio(path,sr=44100,start=0.,length=None,channels=2):
    raw=subprocess.check_output(ffinput(path,start,length)+['-ac',str(channels),'-ar',str(sr),'-f','f32le','pipe:1'])
    return np.frombuffer(raw,dtype='<f4').reshape(-1,channels)

def db(x):
    return 20*np.log10(np.maximum(x,1.e-9))

def runs(mask):
    ids=np.flatnonzero(np.diff(np.r_[False,mask,False].astype('i1')))
    return ids.reshape(-1,2)

def overview(path):
    """Stereo energy at 10ms resolution. Do not fold down a split click/bass bus."""
    data=audio(path,sr=8000)
    n=len(data)//80
    frames=data[:n*80].reshape(n,80,2)
    rms=np.sqrt((frames**2).mean(1))
    step=np.sqrt((np.diff(frames,axis=1)**2).mean(1))
    levels=db(rms.max(axis=1))
    bright=db(step.max(axis=1))
    return levels,bright,len(data)/8000.

def gap_candidates(levels,bright):
    loud=np.percentile(levels,90)
    if loud<-85: raise ValueError('录音内没有可测量的声音。')
    active=np.flatnonzero(levels>max(-78,loud-42))
    left,right=active[0]/100,(active[-1]+1)/100
    N=len(levels)
    peaks=ndi.maximum_filter1d(levels,3)
    dist=np.minimum(ndi.uniform_filter1d(np.maximum(0,loud-levels),7),95)
    df=np.maximum(0,bright-np.r_[bright[0],bright[:-1]]-1)
    high=ndi.gaussian_filter1d(np.minimum(df,25),1)
    # A new counting click pattern often follows a boundary, even with no digital zero.
    logg=np.clip(levels-loud,-55,0)
    locs=np.arange(0,N,25)
    feat=np.stack([logg, np.clip(bright-levels,-38,10),high*3],axis=1)
    av=ndi.uniform_filter1d(feat,600,axis=0)
    delta=np.abs(av[np.minimum(locs+300,N-1)]-av[np.maximum(0,locs-300)])
    diff=np.interp(np.arange(N),locs,np.minimum(1.0,delta[:,0]/30+delta[:,1]/24+delta[:,2]/9))
    # A new track in a rehearsal set often begins with an audible count-in.
    # Prefer a gap before the count to the silences between its clicks.
    onset_gate=max(loud-34,-74)
    islands=runs(levels>onset_gate)
    island_on=islands[:,0]
    island_end=islands[:,1]
    def intro_evidence(at):
        k=int(np.searchsorted(island_on,at-3))
        if k>=len(islands) or island_on[k]-at>24:return 0.
        before=island_on[k]-island_end[k-1] if k>0 else 200
        pulses=0
        for j in range(k,min(len(islands),k+5)):
            if (island_end[j]-island_on[j])>19:break
            if j>k:
                gap=island_on[j]-island_on[j-1]
                if gap<23 or gap>123 or abs(gap-(island_on[k+1]-island_on[k]))>3:break
            pulses+=1
        follows_click=(k>0 and island_end[k-1]-island_on[k-1]<19 and island_on[k]-island_on[k-1]<121)
        if follows_click and pulses>=3 and abs((island_on[k]-island_on[k-1])-(island_on[k+1]-island_on[k]))>3:
            follows_click=False
        if follows_click and k>=2 and island_end[k-2]-island_on[k-2]<19:
            return -2.0
        score=(min(4,pulses)-1)*1.45 if pulses>=2 else 0.
        if follows_click:score-=1.82
        if pulses>=2 and before>=36:score+=.65
        return score
    cands=[]
    for d,minlen,bonus in [(66,7,4.0),(48,9,3.1),(35,12,2.6),(24,18,1.65),(15,25,.9),(9,40,.38)]:
        for a,b in runs(peaks<max(loud-d,-92)):
            if b-a<minlen or a<5 or b>N-5:continue
            i=(a+b)//2
            silent=(b-a)/100
            score=bonus + min(1.95,np.log1p(silent*2)*.93) + diff[i]*.75
            score+=intro_evidence(b)
            cands.append((i/100,float(score),a/100,b/100,int(d)))
    # Quiet points / changes of production when adjacent tracks are crossfaded.
    rank=np.minimum(dist/32,1.8)+1.3*diff
    for i in signal.find_peaks(rank,distance=max(50,round(N/340)))[0]:
        cands.append((i/100,float(rank[i]*.75),i/100,i/100,0))
    cands.sort(key=lambda c:-c[1])
    best={}
    for cand in cands:
        bucket=int(cand[0]*2)
        if all(x not in best or abs(best[x][0]-cand[0])>.43 for x in (bucket-1,bucket,bucket+1)):
            best[bucket]=cand
    candidates=sorted([x for x in list(best.values())[:390] if left+.01 < x[0] < right-.01])
    return left,right,candidates

def split_from_levels(levels,bright,duration):
    lo,hi,cands=gap_candidates(levels,bright)
    length=hi-lo
    if length<7: raise ValueError('整份录音过短，无法划为七首。')
    # A soft duration prior is used only to choose among observed local minima.
    for n in range(1,7):
        seed=lo+length*PIXELS[n]/2070
        i=int(seed*100)
        pad=max(10,int(0.016*length*100))
        curve=ndi.uniform_filter1d(np.maximum(levels,-100),16)
        a=max(0,i-pad)
        at=a+np.argmin(curve[a:i+pad+1])
        if all(abs(at/100-x[0])>.38 for x in cands): cands.append((at/100,.01,at/100,at/100,0))
    cands.sort()
    times=np.array([c[0] for c in cands])
    strength=np.array([c[1] for c in cands])
    best=(-np.inf,None)
    # Compare a time-scaled DAW ruler and a more elastic bars-and-beats ruler.
    for totalpx in np.arange(2015,2466,7):
        scl=length/totalpx
        prev=np.array([lo])
        costs=np.array([0.])
        ptr=[]
        for k,dp in enumerate(np.diff(PIXELS)):
            expected=scl*dp
            valid=(times>lo+length*(k+.5)/16)&(times<hi-length*(6-k)/18)
            d=(times[:,None]-prev[None,:])/expected
            pos=(times-lo-scl*PIXELS[k+1])/expected
            loss=np.where((d>.37)&(d<2.04),.75*np.log(np.maximum(d,.01))**2/.28**2,np.inf)
            # Reward agreement at the 1-3 pixel scale without requiring it.
            on_scale=np.exp(-.5*(pos/.025)**2)
            local=strength+on_scale*1.85+1.25*np.exp(-.5*(pos/.009)**2)-np.minimum((pos/.40)**2*.44,2.2)
            all_costs=costs[None,:]-loss
            ids=np.argmax(all_costs,axis=1)
            costs=np.where(valid,local+all_costs[np.arange(len(cands)),ids],-np.inf)
            ptr.append(ids)
            prev=times
        tail=(hi-times)/(scl*(totalpx-PIXELS[-1]))
        costs-=np.log(np.maximum(tail,.01))**2/.27**2*.55+.6*((totalpx-2080)/195)**2
        ix=int(np.argmax(costs))
        if costs[ix]>best[0]:
            ids=[]
            score=costs[ix]
            for ar in reversed(ptr):
                ids.append(ix);ix=ar[ix]
            best=(score,ids[::-1])
    if best[1] is None:raise ValueError('未能定位六处分界，请填写下一首的起始时间。')
    rows=[cands[i] for i in best[1]]
    return [0.]+[x[0] for x in rows]+[duration],rows,lo,hi

def proposed_splits(path):
    levels,bright,duration=overview(path)
    cuts,rows,lo,hi=split_from_levels(levels,bright,duration)
    bound=[dict(time=float(c[0]),gap=float(c[3]-c[2]),depth=c[4],strength=float(c[1])) for c in rows]
    wave=np.maximum.reduceat(levels,np.arange(0,len(levels),max(1,int(np.ceil(len(levels)/1620)))))
    wave=np.clip((wave-np.percentile(wave,98)+48)/52,.015,1)
    return dict(duration=duration,cuts=list(map(float,cuts)),boundaries=bound,wave=np.round(wave,3).tolist(),
                active=[lo,hi],uncertain=any(x['depth']<24 or x['gap']<.15 for x in bound))

@dataclass
class Grid:
    bpm:float
    first:float
    meter:int
    confidence:float
    accent:float=0.0
    @property
    def beat(self):return 60/self.bpm
    def to_dict(self):return asdict(self)
    @property
    def exact(self):return self.confidence>=.27
    @property
    def bar_known(self):return self.accent>=.14

def normalize(vec):
    return vec/max(np.percentile(vec,99),.18*np.max(vec),1e-6)

def flux_track(data,sr=12000):
    # 5 ms hops. Four independent bands separate metronome clicks from bass attacks.
    assert sr==12000
    y=np.pad(data,(240,240))
    z=np.lib.stride_tricks.sliding_window_view(y,480)[::60]
    win=signal.windows.hann(480).astype('f4')
    curves=[]
    for i in range(0,len(z),2600):
        X=np.abs(fft.rfft(z[max(0,i-2):i+2600]*win,n=512,axis=-1))
        X=np.log1p(X*.85)
        d=np.maximum(0,X-np.roll(X,2,axis=0)-.005)
        d[:2]=0
        c=np.stack([d[:,1:9].sum(axis=1),d[:,9:32].sum(axis=1),d[:,32:115].sum(axis=1),d[:,115:225].sum(axis=1)],1)
        curves.append(c[min(i,2):])
    x=np.concatenate(curves)
    x=ndi.gaussian_filter1d(x,1,axis=0)
    x=np.maximum(0,x-.75*ndi.uniform_filter1d(x,50,axis=0))
    return np.array([np.clip(normalize(v),0,3.2) for v in x.T])

def _cands(curve):
    n=len(curve)
    if n<100 or curve.max(initial=0)<.01:return []
    nfft=fft.next_fast_len(max(n*4,60000))
    spec=np.abs(fft.rfft(curve,n=nfft)).astype('f8')
    band=np.arange(round(nfft*51/12000),round(nfft*210/12000))
    if len(band)==0:return []
    val=(spec[band]+.73*spec[band*2]+.49*spec[band*4]+.23*spec[band*3])/(spec[0]+1.e-12)
    weight=np.exp(-.20*np.log(band*12000/nfft/114)**2)
    val*=weight
    peaks=signal.find_peaks(val,distance=max(1,nfft//12000))[0]
    if not len(peaks):return []
    picks=peaks[np.argsort(val[peaks])[::-1][:6]]
    return [(band[p]*12000/nfft,val[p]) for p in picks]

def _phase(data,bpm,T,win):
    # Sum the original events, keeping the phase fixed throughout the complete song.
    t=60./bpm
    nor=len(data)
    phase=(T%t)/t
    h=np.bincount(np.minimum(127,(phase*128).astype(int)),weights=data,minlength=128)
    g=ndi.gaussian_filter1d(h,win/t*128,mode='wrap')
    i=g.argmax()
    p=(i+.5)/128*t
    dist=((T-p+.5*t)%t-.5*t)
    a=(np.dot(np.exp(-.5*(dist/win)**2),data))/(data.sum()+1.e-8)
    return a, p

def grid_from_curves(curves,duration):
    if duration<3:return Grid(100,0,4,0)
    curves=np.array(curves)
    general=curves.mean(axis=0)
    pool=[general,*curves]
    hypos=[]
    for j,w in enumerate(pool):
        for bpm,score in _cands(w):
            hypos.append((float(score),j,float(bpm)))
    hypos.sort(reverse=True)
    if not len(hypos):return Grid(100,0,4,0)
    best=(-1,None)
    for v,j,b0 in hypos[:16]:
        curve=pool[j]
        pks=signal.find_peaks(curve,distance=13,height=max(.055,np.percentile(curve,70)))[0]
        if len(pks)<4: continue
        ts=pks/200+.006
        amps=curve[pks]**.73
        maxdiff=max(.014,min(.55,20/duration))
        def objective(b):return -_phase(amps,b,ts,.024)[0]
        fit=optimize.minimize_scalar(objective,bounds=(b0-maxdiff,b0+maxdiff),method='bounded',options={'xatol':.0004})
        bpm=fit.x
        if abs(bpm-round(bpm))<min(.15,2.1/duration) and objective(round(bpm))<=fit.fun+.02:bpm=round(bpm)
        beat=60/bpm
        a,phi=_phase(amps,bpm,ts,.021)
        # Fraction of beats actually occupied. Prevent recurring eighths from voting for half speed.
        ds=((ts-phi+.5*beat)%beat-.5*beat)
        use=np.abs(ds)<.046
        ix=np.round((ts[use]-phi)/beat).astype(int)
        coverage=len(np.unique(ix))/max(1,duration/beat)
        strength=(a*.75+min(1,coverage)*.58+v*.32)*np.exp(-.27*np.log(bpm/110)**2)
        if strength>best[0]:
            adj=np.average(ds[use],weights=amps[use]) if np.any(use) else 0.
            best=(strength,(bpm,(phi+adj)%beat,a,coverage,j,v))
    if best[1] is None:return Grid(100.,0.,4,0)
    bpm,phase,a,cov,j,v=best[1]
    beat=60/bpm
    # Identify the stronger click in a group. Also inspect differences in spectral colour.
    ts=np.arange(phase,duration-.01,beat)
    peaks=np.rint((ts-.006)*200).astype(int)[:,None]+np.arange(-7,8)
    accents=curves[:,np.clip(peaks,0,curves.shape[1]-1)].max(axis=2)
    accents=accents[np.max(accents,axis=1)>.1]
    bestm=(-1,4,0)
    for meter in (4,3):
        if len(ts)<meter*3 or not len(accents):continue
        mat=accents[:,:len(ts)//meter*meter].reshape(len(accents),-1,meter)
        count=mat.shape[1]
        if count<2: continue
        m=mat.mean(axis=1)
        norm=np.maximum(.10,mat.mean(axis=(1,2)))[:,None]
        dif=(m-m.mean(axis=1)[:,None])/norm
        err=mat.std(axis=1)/np.sqrt(count)/norm
        score=np.maximum(0,dif-err*1.1).mean(axis=0)+.36*np.maximum(0,np.abs(dif)-err*1.25).max(axis=0)
        if meter==3:score=score*.85-.045
        which=score.argmax()
        if score[which]>bestm[0]:bestm=(score[which],meter,int(which))
    accent,meter,off=bestm
    if accent<.14:meter=4;off=0
    first=(phase+off*beat)%(meter*beat)
    if first>.999*meter*beat: first-=meter*beat
    # Randomly spaced transients can occupy many beat windows. Subtract chance
    # coincidence before judging the regularity of the source.
    baseline=.021*np.sqrt(2*np.pi)/beat
    lock=max(0.,(a-baseline)/(1.-baseline))
    confidence=lock*.87+min(cov,1.)*.055+min(v,1.)*.40
    return Grid(float(bpm),float(first),int(meter),float(min(1,confidence)),float(max(0,accent)))

def measure_grid(data,sr=44100):
    import soxr
    x=soxr.resample(data,sr,12000).astype('f4')
    if x.ndim==1:x=x[:,None]
    ch=[x[:,0]]
    if x.shape[1]==2 and np.std(x[:,0]-x[:,1])>np.std(x)*.05:
        ch.append(x[:,1])
        if np.std(x[:,0]-x[:,1])<np.std(x)*.72:ch.append(x[:,0]-x[:,1])
    fluxes=[flux_track(v) for v in ch]
    curves=[]
    for f in fluxes:
        curves.extend([f.mean(0),f[0],.65*f[2]+.35*f[3],f[1]])
    return grid_from_curves(curves,len(x)/12000)
