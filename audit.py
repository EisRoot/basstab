from studio import *
from functools import lru_cache
CACHED=WORK/'analysis'
def rawspec(i):
    fn=CACHED/f'sp{i}.npz'
    if fn.exists():return dict(np.load(fn))
    sr=4000;H=40
    nfft=2048
    x=sound(CUTS[i-1],CUTS[i],sr);y=bass(i,sr)
    size=round(.126*sr)
    win=signal.windows.hann(size).astype('f')
    bands=[];mags=[];pitches=[]
    for z in (x,y):
        w=np.lib.stride_tricks.sliding_window_view(np.pad(z,(size//2,size)),size)[::H]
        buf=[]
        for p in range(0,len(w),512):
            r=fft.rfft(w[p:p+512]*win,n=nfft)
            v=abs(r[:,:480])*(2./win.sum())
            buf.append(v.astype('f'))
        mag=np.concatenate(buf)
        mags.append(mag)
        bands.append(np.stack([db(np.sqrt(np.sum(mag[:,a:b]**2,axis=1)/(nfft*1.5/size))) for a,b in [(16,45),(45,90),(90,170),(170,430),(16,170)]],axis=1))
    notes=np.arange(23,65);harm=np.arange(1,9)
    freqs=hz(notes[:,None])*harm[None,:]
    inds=np.rint(freqs*nfft/sr).astype(int).clip(0,479)
    fs=sr/nfft
    peaks=indi=0
    for mag in mags:
        acc=[]
        for p in range(0,len(mag),512):
            spec=mag[p:p+512]
            mx=spec.max(axis=1)
            q=ndi.maximum_filter1d(spec,3,axis=1)
            pk=(spec>=q)&(spec>mx[:,None]*.027)&(spec>.0006)
            pk[:,:14]=False;pk[:,-1]=False
            j,k=np.where(pk)
            v=spec[j,k]
            a,b,c=[np.log(spec[j,k+u]+1e-8) for u in [-1,0,1]]
            df=.5*(a-c)/np.minimum(-.000001,a-2*b+c)
            freq=(k+df)*fs
            mid=69+12*np.log2(freq/440)
            intensity=(v/(mx[j]+1.e-8))**.7 * np.clip((370/freq)**.45,.42,1.)
            total=np.bincount(j,intensity,minlength=len(spec))
            width=np.minimum(.64,.26+13/freq)
            res=np.zeros((len(spec),len(notes)))
            for h in range(1,9):
                guess=mid-12*np.log2(h)-23
                n=np.rint(guess-.034).astype(int)
                for d in [0,1,-1]:
                    u=n+d
                    use=(u>=0)&(u<len(notes))
                    amp=(intensity/(h**.33))*np.exp(-.5*((guess-u-.034)/width)**2)
                    np.add.at(res,(j[use],u[use]),amp[use])
            acc.append((res/(.055+total[:,None])).astype('f'))
        pitches.append(np.concatenate(acc))
    # Pick transients on stem and raw after rejecting click / hats
    onset=[]
    for audio in (x,y):
        n=192
        window=signal.windows.hann(n).astype('f')
        w=np.lib.stride_tricks.sliding_window_view(np.pad(audio,(n//2,n)),n)[::H]
        spec=abs(fft.rfft(w*window,n=256))[:,:60]
        logs=np.log1p(spec*9)
        diff=logs-np.roll(logs,2,axis=0)
        diff[:2]=0
        flux=np.maximum(0,diff[:,3:]).sum(1)
        flux=flux-.5*ndi.uniform_filter1d(flux,10)
        flux=np.clip(flux/np.percentile(flux,97.5),0,2.)
        onset.append(flux)
    spec=mags[0][:,:225]
    L=min(len(x) for x in bands+pitches+onset)
    data=dict(amp=np.stack([b[:L] for b in bands]),pitch=np.stack([b[:L] for b in pitches]),flux=np.stack([b[:L] for b in onset]),mag=spec[:L])
    np.savez(fn,**data)
    return data

@lru_cache(maxsize=2)
def material(i):
    a=rawspec(i); b=ev(i)
    return a,b
def fragment(i,m,s=0,l=1,steps=4,compact=False):
    sp,e=material(i)
    b=BARS[i][m-1]
    t0=b.time-CUTS[i-1]
    for j in range(round(s*steps),round((s+l)*steps)):
        t=t0+j*b.tempo/steps
        beg=round(t*100);end=round((t+b.tempo/steps)*100)
        if beg<0:continue
        mid=slice(beg+1,end-1)
        def ranks(zz,n=2):
            zz=zz[mid].mean(0)
            return ' '.join(f'{name(k+23):3}{zz[k]:.2f}' for k in zz.argsort()[::-1][:n])
        def pp():
            v=sp['mag'][mid].mean(0);p=signal.find_peaks(v)[0];idx=p[np.argsort(-v[p])[:4]]
            return ' '.join(f'{round(w*4000/2048)}/{-round(db(v[w]))}' for w in idx)
        w=slice(beg-4,beg+4)
        msg=f"{j:2} {j/steps:.2f} "+' '.join(f"{int(round(a[mid,4].mean())):3d}" for a in sp['amp'])+' '
        msg+=' '.join(f"{max(a[w]):.1f}" for a in list(sp['flux'])+[e['flux']])+' '
        msg+=ranks(e['pitch'])+' | '+ranks(sp['pitch'][0])+' '+pp()
        print(msg)
def units(i,m,steps=4,offset=0):
    b=BARS[i][m-1];sp,e=material(i)
    t0=b.time-CUTS[i-1]+offset
    out=[]
    for j in range(round(b.length*steps)):
        t=t0+j*b.tempo/steps
        beg=round(t*100);end=round((t+b.tempo/steps)*100)
        if beg<0 or beg>=len(e['rms'])-6:
            out.append(('',0,0,0,0,'','',''));continue
        mid=slice(beg+1,end-1)
        y=e['pitch'][mid].mean(0)
        raw=sp['pitch'][0,mid].mean(0)
        bass=sp['pitch'][1,mid].mean(0)
        low=sp['amp'][0,mid,4].mean()
        stem=sp['amp'][1,mid,4].mean()
        final=2.5*raw+1.5*bass+y*.59
        key=final.argmax()
        w=slice(max(0,beg-5),beg+5)
        v=.46*sp['flux'][0,w]+.5*sp['flux'][1,w]+.32*e['flux'][w]
        u=db(np.max(sp['mag'][mid],axis=1)).mean()
        strong=round(max(v)*6)
        out.append((name(key+23),strong,round(low),round(stem),round(final[key],1),name(raw.argmax()+23),name(y.argmax()+23),name(bass.argmax()+23)))
    return out
def gridline(i,m,steps=4,offset=0):
    v=units(i,m,steps,offset)
    note='';h='';p='';a=''
    for j,(n,att,db0,db1,qual,raw,old,bass_) in enumerate(v):
        if j%steps==0:p+=' ';h+=' ';a+=' '
        if not n or db0<-35 or (db0<-27 and db1<-40):n='.'
        elif qual<1.9:n='?'
        if n==note and n not in ['.','?']:c='-'
        else:c=n
        p+=f'{c:3}'; h+=f'{att if att>0 else ".":<3}'; a+=f'{-db0:<3}'
        note=n
    return p,h,a
def gridshow(i,l,r,steps=4,attacks=1,offset=0):
    for m in range(l,r+1):
        p,h,a=gridline(i,m,steps,offset)
        print(f'{m:3}',p)
        if attacks: print('   ',h)
        if attacks>1: print('   ',a)
if __name__=='__main__':
    for i in range(1,8):
        print(i)
        rawspec(i)
        import contextlib
        with open(WORK/f'grid{i}.txt','w') as fh,contextlib.redirect_stdout(fh):gridshow(i,1,len(BARS[i]),attacks=2)
def phase(i):
    p=CACHED/f'ph{i}.npy'
    if p.exists():return np.load(p)
    sp,e=material(i)
    sr=4000
    x=sound(CUTS[i-1],CUTS[i],sr);y=bass(i,sr)
    freqs=hz(np.arange(23,65)+float(e['tune']))
    # Predict each stable tone one period in advance. A sudden loss of periodicity is evidence of a fresh attack.
    sm=signal.butter(5,295,btype='lowpass',fs=sr,output='sos')
    cols=[]
    for z in [x,y]:
        f=signal.sosfiltfilt(sm,z).astype('f')
        tot=ndi.uniform_filter1d(f*f,102)
        tones=[]
        for freq in freqs:
            d=sr/freq;k=int(d);ad=d-k
            af=ndi.shift(f,0,order=0) if False else np.roll(f,k)
            g=(1-ad)*af+ad*np.roll(af,1)
            err=ndi.uniform_filter1d((f-g)**2,102)
            score=err/(tot+np.roll(tot,k)+.00025)
            tones.append(np.roll(score,-round(d/2))[::10].clip(0,2))
        cols.append(np.stack(tones,1))
    h=min(len(xx) for xx in cols)
    out=np.stack([xx[:h] for xx in cols])
    np.save(p,out.astype('f2'))
    return out
from functools import lru_cache
@lru_cache(maxsize=2)
def phload(i):
    return phase(i).astype('f')
NT='0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefg'
def ch(m):return NT[m-28] if len(NT)+28>m>=28 else '?'
def simple(i,m,step=4,dt=0.0):
    b=BARS[i][m-1];sp,e=material(i);ph=phload(i)
    t0=b.time-CUTS[i-1]+dt
    keys=[];pw=[];fx=[];amps=[];mags=[];sta=[]
    for j in range(round(b.length*step)):
        t=t0+j*b.tempo/step
        beg=round(t*100);end=round((t+b.tempo/step)*100)
        if beg<0 or end>=min(len(e['rms']),len(ph[0])//4):
            for v in (keys,pw,fx,amps,mags,sta):v.append(' ')
            continue
        mid=slice(beg+1,end-1)
        y=e['pitch'][mid].mean(0)
        raw=sp['pitch'][0,mid].mean(0)
        bass=sp['pitch'][1,mid].mean(0)
        low=sp['amp'][0,mid,4].mean()
        stem=sp['amp'][1,mid,4].mean()
        final=2.5*raw+1.5*bass+y*.59
        k=final.argmax()
        w=slice(max(0,beg-5),beg+5)
        v=.46*sp['flux'][0,w]+.5*sp['flux'][1,w]+.32*e['flux'][w]
        strong=round(max(v)*6)
        n=ch(k+23)
        if low<-34 or (low<-25 and stem<-38):n='.'
        elif final[k]<1.8:n='?'
        keys.append(n)
        fx.append('0123456789ABCDE'[min(strong,14)])
        amps.append(str(int(np.clip(round((low+39)/3),0,9))))
        xx=.5*(ph[0,:,k][max(0,4*beg-32):4*end]+ph[1,:,k][max(0,4*beg-32):4*end])
        sm=np.percentile(xx[34:],20) if len(xx)>35 else 0
        raw=np.max(xx[:58])-sm*.64
        pw.append(str(min(9,max(0,round(raw*7)))))
        sta.append(str(min(9,max(0,round(sm*11)))))
        mag=sp['mag'][mid].mean(0)
        peak=mag[16:100].argmax()+16
        pk=round(69+12*np.log2(peak*4000/2048/440))
        mags.append(ch(pk))
    return [''.join(w) for w in (keys,fx,pw,amps,mags,sta)]
def sshow(i,l=1,r=None,step=4,opts='0123',dt=0):
    for m in range(l,(r or len(BARS[i]))+1):
        k=simple(i,m,step,dt)
        print(f'{m:3}',*(k[int(o)] for o in opts))
def pks(i,l,r,step=4):
    sp,e=material(i);ph=phload(i)
    for b in BARS[i][l-1:r]:
        t0=b.time-CUTS[i-1]
        s=round(t0*400);end=round((t0+b.length*b.tempo)*400)
        low=sp['amp'][0,:,4]
        T=np.arange(s-70,end+70)
        y=(sp['pitch'][0,T//4]+sp['pitch'][1,T//4]+e['pitch'][T//4]*.2)
        k=ndi.maximum_filter1d(ndi.uniform_filter1d(y,size=23,axis=0),size=35,axis=0).argmax(1)
        u=ph[0,T,k];v=ph[1,T,k]
        score=ndi.gaussian_filter1d(.52*u+.48*v,3)
        place=signal.find_peaks(score,prominence=.18,height=.225,distance=34)[0]
        print(f"{b.number:3}",' '.join(f'{(T[j]-s)/400/b.tempo:.2f}/'+('%d'%min(9,round(score[j]*7))) for j in place if s-15<=T[j]<end-15 and low[T[j]//4]>-32))
def spectab(i,ms,div=2,first=0,limit=None,count=4,short=False):
    for m in ms:
        b=BARS[i][m-1]
        out=[]
        for j in range(first,min(round(b.length*div),limit or 100)):
            a=b.time+j*b.tempo/div;t=min(b.tempo/div,.27)
            z=sound(a+.014,a+t-.008,4000)
            vals=peaks(z,4000,cap=count,hi=440,lo=24)
            li=[str(round(v[0])) if short else f'{round(v[0])}.{round(-v[1])}' for v in vals if v[1]>-41]
            out.append('/'.join(li) or '-')
        print(m,*out)
def jumps(i,m,k,offset=0,l=1,harm=2,cut=.29):
    a=BARS[i][m-1];b=BARS[i][m+l-2]
    sr=2000
    y=sound(a.time-.25,b.stop+.25,sr).astype('d')
    t=np.arange(len(y))/sr-.25
    x=np.exp(2j*np.pi*hz(k)*harm*t)*y
    win=signal.windows.hann(246)
    theta=signal.fftconvolve(x,win/win.sum(),mode='same')
    lag=145
    mid=np.maximum(np.abs(theta)+np.roll(abs(theta),lag),.018)
    z=abs(theta-np.roll(theta,lag))/mid
    peaks_=signal.find_peaks(z,distance=int(sr*.094),prominence=cut)[0]
    print(f'{m} {name(k)} x{harm}', ' '.join(f'{(t[j]-lag/(2*sr))/a.tempo:.2f}' for j in peaks_ if offset < (t[j]-lag/(2*sr))/a.tempo < l*a.length-.04))
