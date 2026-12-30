from studio import *
def getclicks():
 p=WORK/'clicks.npy'
 if p.exists():return np.load(p)
 out=[]
 for a in np.arange(0,len(D)/FS,40):
    z=sound(a,a+40,sr=4000)
    n=80; hop=8
    Z=np.lib.stride_tricks.sliding_window_view(np.pad(z,(n//2,n)),n)[::hop][:len(z)//hop]
    win=np.hanning(n)/n*4
    sp=[np.abs(Z@(win*np.exp(2j*np.pi*i/4000*np.arange(n)))) for i in [1046,1567,950,1120,1450,1670]]
    out.append(np.stack(sp,1))
 yy=np.concatenate(out)
 np.save(p,yy)
 return yy
def timing():
 c=getclicks()
 r=db(c[:,0])
 d=db(c[:,1])
 pks=signal.find_peaks(r,height=-32,distance=65,prominence=10)[0]
 mask=(c[pks,0]>np.max(c[pks,2:4],axis=1)*2.3)
 for p in pks[mask]:
   pk=p+np.flatnonzero(r[max(0,p-32):p+1]>r[p]-8)[0]-32
   gr=d[pk:pk+40].max()
   gdr=db(np.maximum(c[pk:pk+40,4],c[pk:pk+40,5]).max())
   print('%8.3f %5.1f %5.1f %5.1f %3d'%(pk*.002,r[p],gr,gdr,int(gr>-32 and gr-gdr>5)))
if __name__=='__main__':timing()
