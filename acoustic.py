from arrange import *
from audit import material,phload,ch
from studio import *
from itertools import groupby
def review(i):
    hits=load(i)
    raw,e=material(i)
    L=min(len(raw['pitch'][0]),len(e['pitch']))
    T=np.arange(L)/100+CUTS[i-1];Q=raw['pitch'][0,:L];S=raw['pitch'][1,:L];Y=e['pitch'][:L]
    key=.35*Y+1.9*Q+S
    floor=raw['amp'][0,:L,4];st=raw['amp'][1,:L,4]
    found=np.zeros(L,dtype=int)-1
    for j,n in enumerate(hits):
        t=n.timed(i,STARTS[i]);a=round((t.start-CUTS[i-1])*100);b=round((t.end-CUTS[i-1])*100)
        found[a:b]=j
        mid=slice(a+2,max(a+3,b-3));k=n.midi-23
        pred=key[mid].mean(0);peak=pred.argmax()
        if peak!=k and (pred[peak]-pred[k]>.55) and n.effect not in ['slide','down']:
            print(f'{n.bar:3}+{n.local/6:4g} {name(n.midi):>3} {pred[k]:.1f} vs {name(peak+23):>3} {pred[peak]:.1f} err {pred[peak]-pred[k]:.1f}  {floor[mid].mean():.0f}dB')
    notated=np.where(found==-1,0,np.array([n.midi for n in hits])[found])
    best=key.argmax(1)+23
    supported=(key.max(1)>1.8)&(floor>-27)&(st>-31)
    unaccounted=(found==-1)&supported
    for a,b in np.flatnonzero(np.diff(np.r_[0,unaccounted,0])).reshape(-1,2):
        if b-a<10:continue
        num=barno(i,T[a]);bar=BARS[i][num-1]
        print(f'{num:3}+{(T[a]-bar.time)/bar.tempo*4:4.1f} rest {b-a:4} cs',name(key[a:b].mean(0).argmax()+23),round(float(floor[a:b].mean())))
    mismatches=(best!=notated)&(found>=0)&supported&(key.max(1)-key[np.arange(L),np.maximum(notated.astype(int)-23,0)]>.9)
    for a,b in np.flatnonzero(np.diff(np.r_[0,mismatches,0])).reshape(-1,2):
        if b-a<22:continue
        num=barno(i,T[a]);bar=BARS[i][num-1];n=hits[found[(a+b)//2]]
        if n.effect in ('slide','down'): continue
        print(f'{num:3}+{(T[a]-bar.time)/bar.tempo*4:4.1f} long {b-a:4} cs',name(n.midi),'v',name(key[a:b].mean(0).argmax()+23),round(float(floor[a:b].mean())))
    print('Coverage',(found[supported]>=0).mean().round(3),'Agreement',(notated[supported]==best[supported]).mean().round(3))
if __name__=='__main__':
    import sys
    review(int(sys.argv[1]))
