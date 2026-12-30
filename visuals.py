"""Wide-format, source-timed bass tablature and position display."""
from __future__ import annotations
import bisect, functools, math
from pathlib import Path
from dataclasses import dataclass
from PIL import Image,ImageDraw,ImageFont
import numpy as np
import av

from structure import Grid, NAMES
from transcribe import Note,nname
from fingering import TUNINGS,assign,position,validate

W,H=1920,1080
FPS=25
INK='#0B1519'
SURFACE='#122329'
MUTED='#91A9AC'
FADE='#728B8F'
LINE='#40575B'
PALE='#ECF4F0'
GREEN='#BEF36C'
TEAL='#69DECF'
WARN='#FFC072'
SHOW='#C8D9D8'
BLACK='#101F1F'
Y1,Y2=262,460
X0,X1=220,1816
BAR=159
PROGX0,PROGX1=76,1844
@functools.lru_cache(maxsize=128)
def font(px,style='b'):
    base=Path('/usr/share/fonts/')
    if style in ('cn','cnr'):
        f=base/'opentype/noto'/('NotoSansCJK-Bold.ttc' if style=='cn' else 'NotoSansCJK-Regular.ttc')
        return ImageFont.truetype(str(f),px,index=2)
    name={'b':'DejaVuSans-Bold','r':'DejaVuSans','m':'DejaVuSansMono','mb':'DejaVuSansMono-Bold','c':'DejaVuSansCondensed-Bold'}[style]
    return ImageFont.truetype(str(base/'truetype/dejavu'/(name+'.ttf')),px)
def text(d,x,y,s,size,color,style='b',anchor='lm'):
    d.text((round(x),round(y)),str(s),font=font(size,style),fill=color,anchor=anchor)
def mid(d,x,y,s,size,color,style='b'):
    text(d,x,y,s,size,color,style,'mm')
def rtext(d,x,y,s,size,color,style='b'):
    text(d,x,y,s,size,color,style,'rm')
def clock(s):
    t=max(0,int(s+.0001))
    return f'{t//60:02d}:{t%60:02d}'
def pill(d,x,y,w,h,fill):
    d.rounded_rectangle((round(x),round(y),round(x+w),round(y+h)),radius=round(h/2),fill=fill)
def dot(d,x,y,r,fill,outline=None,width=1):
    d.ellipse((round(x-r),round(y-r),round(x+r),round(y+r)),fill=fill,outline=outline,width=width)
def tuning_name(name):
    return ' '.join(name)
def bpm_text(g):
    return f'{g.bpm:.1f}'.rstrip('0').rstrip('.') if g.exact else '自由'
def to_yuv(im):
    f=av.VideoFrame.from_ndarray(np.asarray(im),format='rgb24')
    raw=f.to_ndarray(format='yuv420p')
    height=im.height; width=im.width
    return raw.reshape(-1)[:height*width].reshape(height,width),*raw.reshape(-1)[height*width:].reshape(2,height//2,width//2)
def inkvalues(color):
    return tuple(int(p[0,0]) for p in to_yuv(Image.new('RGB',(16,16),color)))
CURSOR=inkvalues(GREEN)
TRAIL=inkvalues('#448176')

@dataclass
class Row:
    t0:float
    t1:float
    left:int
    right:int
    startbeat:int
    beats:int
    number:int
    def x(self,t):
        return round(X0+(X1-X0)*(t-self.t0)/(self.t1-self.t0))

def make_rows(notes,duration,grid):
    """Place the line break in the margin ahead of a beat; do not quantize note onsets."""
    starts=[n.start for n in notes]
    if grid.exact:
        beat=grid.beat
        meter=grid.meter
        count=2*meter if beat*meter<3.65 else meter
        shift=min(.119,beat*.205)
        start=grid.first-shift
        first=0
        while start>1.e-6:
            start-=meter*beat;first-=meter
        while start+meter*beat<-.001:
            start+=meter*beat;first+=meter
    else:
        start=0.;first=0;meter=2;beat=1.;count=4
    # Avoid a nearly empty opening line.
    if start<-.52*count*beat and start+meter*beat<=min(.23,starts[0] if starts else .23):
        start+=meter*beat;first+=meter
    rows=[]
    t=start
    while t<duration-.001:
        slots=count
        locstart=bisect.bisect_left(starts,t)
        def loc_end(slots):return bisect.bisect_left(starts,t+slots*beat)
        def crowding(slots):
            previous={}
            for n in notes[locstart:loc_end(slots)]:
                if n.string in previous:
                    last=previous[n.string]
                    dx=(n.start-last.start)*(X1-X0)/(beat*slots)
                    if dx<(63 if max(last.fret,n.fret)>9 else 43):return True
                previous[n.string]=n
            return False
        if slots>meter and crowding(slots):slots=meter
        if slots==meter and crowding(slots) and slots>=4:slots=2
        t1=t+beat*slots
        rows.append(Row(t,t1,locstart,loc_end(slots),first,slots,len(rows)+1))
        first+=slots
        t=t1
    return rows

class ScoreView:
    def __init__(self,index,notes,duration,grid,tuning=None,title=None,track_count=7):
        self.index=index
        self.duration=float(duration)
        self.notes=notes
        self.tuning=tuning or assign(notes)
        validate(notes,self.tuning)
        self.opens=TUNINGS[self.tuning]
        self.title=title or NAMES[index-1]
        self.track_count=track_count
        self.grid=grid
        self.rows=make_rows(notes,self.duration,grid)
        self.start=[n.start for n in notes]
        self.rowtimes=[row.t0 for row in self.rows]
        self.backdrop=self.header()
        self._page=-1
        self._frame=None
        self._static=None
        self._yuv=None
        self._key=None
        self.lead=2. if self.start and self.start[0]<1.45 else 0.
        self.uncertain={i for i,n in enumerate(notes) if n.confidence<.49}
        self.check_layout()
    def check_layout(self):
        seen=[]
        for row in self.rows:
            for i in range(row.left,row.right):
                n=self.notes[i]
                assert X0<=row.x(n.start)<=X1
                seen.append(i)
        assert seen==list(range(len(self.notes))),('missing',set(range(len(self.notes)))-set(seen))
    def header(self):
        im=Image.new('RGB',(W,H),INK)
        d=ImageDraw.Draw(im)
        d.rounded_rectangle((48,177,1872,518),radius=26,fill=SURFACE)
        d.rectangle((0,827,W,H),fill='#122126')
        d.line((0,827,W,827),fill='#2B3E41',width=2)
        for i,len_ in enumerate((13,24,34,20,11)):
            x=78+i*9
            pill(d,x,44-len_/2,5,len_,GREEN)
        text(d,138,44,'BASS TAB',25,GREEN,'b')
        d.line((307,34,307,54),fill=LINE,width=2)
        text(d,328,44,f'{self.index:02d}',24,SHOW,'mb')
        text(d,367,44,'/',22,FADE,'m')
        text(d,397,44,f'{self.track_count:02d}',24,MUTED,'m')
        fstyle='cn' if any(ord(c)>12287 for c in self.title) else 'c'
        sz=60
        while sz>36 and font(sz,fstyle).getlength(self.title)>925:sz-=2
        text(d,73,103,self.title,sz,PALE,fstyle)
        x=1056
        text(d,x,47,'速度' if self.grid.exact else '时间刻度',22,MUTED,'cnr')
        if self.grid.exact:
            txt=bpm_text(self.grid)
            text(d,x,99,txt,41,PALE,'c')
            text(d,x+font(41,'c').getlength(txt)+10,104,'BPM',20,SHOW,'b')
        else:
            text(d,x,99,'每格 1 秒',32,PALE,'cn')
        d.line((1282,44,1282,116),fill='#32464A',width=2)
        text(d,1324,47,'调弦    低 → 高',22,MUTED,'cnr')
        text(d,1324,99,tuning_name(self.tuning),38,PALE,'mb')
        d.line((1589,44,1589,116),fill='#32464A',width=2)
        rtext(d,1844,47,'播放进度',22,MUTED,'cnr')
        rtext(d,1844,101,' / '+clock(self.duration),26,MUTED,'m')
        d.line((PROGX0,BAR,PROGX1,BAR),fill='#2B4344',width=4)
        for y,main in [(211,True),(560,False)]:
            if main:
                dot(d,87,y,7,GREEN)
                text(d,107,y-1,'本行',23,GREEN,'cn')
            else:
                for j in (0,8):
                    d.line([(81+j,y-6),(86+j,y),(81+j,y+6)],fill=TEAL,width=3,joint='curve')
                text(d,109,y-1,'下一行',23,TEAL,'cn')
        d.line((77,801,1843,801),fill='#253B40',width=1)
        for x,title,col in [(82,'当前音',GREEN),(1516,'下一音',TEAL)]:
            text(d,x,878,title,25,col,'cn')
        for x in (431,1474):d.line((x,870,x,1030),fill='#344B4D',width=2)
        return im
    def ys(self,main):
        return np.rint(np.linspace(Y1 if main else 609,Y2 if main else 759,len(self.opens))).astype(int).tolist()
    def draw_tab(self,d,row,main):
        ys=self.ys(main)
        bg=SURFACE if main else INK
        digit=PALE if main else '#ADC2C3'
        line='#4F666A' if main else '#344B50'
        label=211 if main else 560
        if row is None:
            mid(d,(X0+X1)//2,681,'全曲即将结束',35,FADE,'cnr')
            return
        grid=self.grid
        for k,y in enumerate(ys):
            mid(d,108,y,nname(self.opens[k],False),35 if main else 29,digit,'mb')
            mid(d,157,y,str(k+1),22 if main else 19,FADE,'m')
            d.line((187,y,1838,y),fill=line,width=2+(k>=3))
        for i in range(row.beats):
            b=row.startbeat+i
            t=(grid.first+b*grid.beat) if grid.exact else b
            x=row.x(t)
            bar=grid.bar_known and grid.exact and b%grid.meter==0
            if grid.exact:
                ch=str((b%grid.meter)+1) if grid.bar_known else str(i+1)
                if t<-.04:ch='·'
            else:ch=clock(t)
            if X0-15<=x<X1:
                mid(d,x,label,ch,24 if main else 21,(GREEN if main else TEAL) if bar else MUTED,'mb' if main else 'm')
                d.line((x,ys[0]-19,x,ys[-1]+19),fill=('#486568' if main else '#3A5356') if bar else ('#2C454A' if main else '#213338'),width=3 if bar else 2)
            for j in range(1,4):
                u=row.x(t+j*(grid.beat if grid.exact else 1.)*.25)
                if u>X1:continue
                if j==2:
                    for a in range(ys[0]-11,ys[-1]+12,14):
                        d.line((u,a,u,a+4),fill='#2B4348' if main else '#213236',width=2)
                if main:
                    d.line((u,ys[-1]+25,u,ys[-1]+(35 if j==2 else 30)),fill='#3C585B',width=2)
        d.line((187,ys[0],187,ys[-1]),fill=line,width=3)
        d.line((1838,ys[0],1838,ys[-1]),fill=line,width=3)
        # The horizontal tail is proportional to the measured sounding duration.
        has=False
        for ix in range(max(0,row.left-1),row.right):
            note=self.notes[ix]
            if note.end<=row.t0:continue
            has=True
            y=ys[note.string-1]
            x0=max(X0-14,row.x(note.start))
            x1=min(X1+10,row.x(note.end))-5
            if x1>x0+7:
                pill(d,x0,y-(4 if main else 3),x1-x0,8 if main else 6,'#56867B' if main else '#38615F')
        for ix in range(row.left,row.right):
            self.fret(d,ix,row,main,False)
        if not has:
            width=160
            cy=(ys[0]+ys[-1])/2
            cx=(X0+X1)//2
            pill(d,cx-width/2,cy-27,width,54,bg)
            mid(d,cx,cy-1,'休止',28,MUTED,'cnr')
    def fret(self,d,idx,row,main,highlight):
        n=self.notes[idx]
        y=self.ys(main)[n.string-1]
        x=row.x(n.start)
        h=(51 if main else 43) if len(self.opens)==4 else (45 if main else 36)
        size=(44 if main else 35) if len(self.opens)==4 else (39 if main else 31)
        w=round(font(size,'mb').getlength(str(n.fret)))+13
        if highlight:
            d.rounded_rectangle((x-w//2-2,y-h//2-2,x+w//2+2,y+h//2+2),radius=11,fill=GREEN)
        else:
            d.rounded_rectangle((x-w//2,y-h//2,x+w//2,y+h//2),radius=9,fill=SURFACE if main else INK)
        mid(d,x,y-1,n.fret,size,BLACK if highlight else (PALE if main else '#B6CBCA'),'mb')
        if idx in self.uncertain:dot(d,x+w//2-1,y-h//2+1,4,WARN)
    def draw_page(self,num):
        base=self.backdrop.copy()
        d=ImageDraw.Draw(base)
        self.draw_tab(d,self.rows[num],True)
        nxt=self.rows[num+1] if num+1<len(self.rows) else None
        self.draw_tab(d,nxt,False)
        stop=nxt.right if nxt else self.rows[num].right
        if any(ix in self.uncertain for ix in range(self.rows[num].left,stop)):
            dot(d,505,44,5,WARN)
            text(d,524,42,'待确认音',21,WARN,'cnr')
        self._static=base
        self._page=num
    def fingerboard(self,d,current,nxt):
        high=max([n.fret for n in [current,nxt] if n]+[0])
        low=min([n.fret for n in [current,nxt] if n and n.fret]+[99])
        start=(max(1,min(low,high-11))) if high>12 else 1
        if high-start>11:
            focus=current if current else nxt
            start=max(1,focus.fret-9)
        frets=[0]+list(range(start,start+12))
        x0,x1=512,1426
        top,bot=878,994
        step=(x1-x0)/len(frets)
        def fx(i):return round(x0+step*(i+.5))
        ys=np.linspace(top,bot,len(self.opens))
        for i,fret in enumerate(frets):
            x=fx(i)
            if i!=0:
                bar=round(x0+step*i)
                d.line((bar,top-8,bar,bot+8),fill='#819697' if i==1 else '#30454A',width=5 if i==1 else 2)
            if fret and fret%12 in [3,5,7,9,0]:
                for y in ([(top+bot)/2] if fret%12 else [top+(bot-top)*.32,bot-(bot-top)*.32]):
                    dot(d,x,y,4,'#456164')
            mid(d,x,1033,fret,21,SHOW if fret%12 in [0,3,5,7,9] else FADE,'m')
        for k,y in enumerate(ys):
            mid(d,478,y,nname(self.opens[k],False),21,MUTED,'mb')
            d.line((x0,round(y),x1,round(y)),fill='#617679',width=1+int(k*.82))
        for note,live in [(nxt,False),(current,True)]:
            if not note or note.fret not in frets:continue
            x=fx(frets.index(note.fret))
            y=ys[note.string-1]
            if live:
                dot(d,x,y,17,INK)
                dot(d,x,y,14,GREEN)
            else:
                dot(d,x,y,14,INK,TEAL,4)
    def positions(self,d,now,after,t):
        for item,x,live in ((now,82,True),(after,1516,False)):
            if item:
                val=nname(item.midi)
                name=position(item)
                col=PALE if live else '#C3DEDB'
                text(d,x,943,val,58 if live else 53,col,'b')
                text(d,x+1,1013,name,30,col,'cnr')
            elif live:
                text(d,x,946,'预备' if t<0 else '休止',46,PALE,'cn')
                if after:
                    gap=max(0.,after.start-t)
                    if gap>.8:
                        text(d,x+1,1013,f'还有 {max(1,math.ceil(gap))} 秒进入',26,MUTED,'cnr')
                    else:text(d,x+1,1013,'准备进入',26,GREEN,'cn')
                else:text(d,x+1,1013,'尾声',26,MUTED,'cnr')
            else:text(d,x,956,'—',45,FADE)
        self.fingerboard(d,now,after)
    def get_state(self,t):
        r=max(0,bisect.bisect_right(self.rowtimes,t)-1)
        i=bisect.bisect_right(self.start,t)-1
        live=i if i>=0 and self.notes[i].end>t else -1
        nxt=i+1 if i+1<len(self.notes) else -1
        wait=(math.ceil(self.notes[nxt].start-t) if nxt!=-1 and self.notes[nxt].start-t>.8 else 0) if live==-1 else 0
        return r,live,nxt,wait,max(0,int(t)),t<0
    def draw_state(self,t):
        key=self.get_state(t)
        if self._key==key:return self._yuv
        r,live,nxt,wait,tm,preroll=key
        if r!=self._page:self.draw_page(r)
        im=self._static.copy()
        d=ImageDraw.Draw(im)
        rtext(d,1718,98,clock(tm),36,PALE,'mb')
        row=self.rows[r]
        current=self.notes[live] if live>=0 else None
        after=self.notes[nxt] if nxt>=0 else None
        self.positions(d,current,after,t)
        if current:
            y=self.ys(True)[current.string-1]
            a=max(X0-12,row.x(current.start))
            b=min(X1+10,row.x(current.end))-5
            if b>a+7:
                pill(d,a,y-5,b-a,10,GREEN)
                # Restore the start of a nearby following fret if needed.
                if row.left<=nxt<row.right and self.notes[nxt].string==current.string:
                    self.fret(d,nxt,row,True,False)
            if row.left<=live<row.right:self.fret(d,live,row,True,True)
        self._yuv=to_yuv(im)
        self._key=key
        return self._yuv
    def frame(self,t):
        planes=self.draw_state(t)
        frame=av.VideoFrame(W,H,'yuv420p')
        row=self.rows[self._page]
        pos=max(X0,min(row.x(t),X1))
        pg=round(PROGX0+(PROGX1-PROGX0)*max(0.,min(1.,t/self.duration)))
        protected=[]
        ys=self.ys(True)
        if row.left==row.right and abs(pos-(X0+X1)//2)<74:
            protected.append((331,390))
        # Never draw the playhead over a fret number, even on a very short note.
        for i in range(max(row.left,bisect.bisect_left(self.start,t-.22)),min(row.right,bisect.bisect_right(self.start,t+.22))):
            n=self.notes[i]
            if abs(row.x(n.start)-pos)<(27 if n.fret<10 else 38):
                yy=ys[n.string-1]
                protected.append((yy-29,yy+29))
        for j,(src,p) in enumerate(zip(planes,frame.planes)):
            stride=1 if j==0 else 2
            dst=np.frombuffer(p,dtype=np.uint8).reshape(p.height,p.line_size)[:,:p.width]
            np.copyto(dst,src)
            dst[(BAR-1)//stride:(BAR+3)//stride,PROGX0//stride:pg//stride]=CURSOR[j]
            if t<0:continue
            x=pos//stride
            wid=2//stride
            dst[235//stride:484//stride,x-wid:x+wid]=CURSOR[j]
            for a,b in protected:
                dst[a//stride:b//stride,x-wid:x+wid]=src[a//stride:b//stride,x-wid:x+wid]
            for dy in range(0,12,stride):
                w=(12-dy)//stride
                dst[(227+dy)//stride,x-w:x+w+1]=CURSOR[j]
        return frame
    def still(self,t,path):
        im=self.frame(t).to_image()
        im.save(path)
