"""Quantized, variable-meter pages with position, techniques and entry cues."""
from __future__ import annotations
from dataclasses import dataclass
import bisect, math
from PIL import ImageDraw
from visuals import (ScoreView, Grid, text, mid, rtext, pill, font, nname, clock, dot, position,
                     INK, SURFACE, PALE, MUTED, TEAL, GREEN, SHOW, FADE, LINE, BLACK, X0, X1)
from fingering import TUNINGS, validate
from edition import (PRE, BARS, SHORT, NAMES, WORK, load, seconds, duration, mmss,
                    pitch, technique, barlabel, notevalue, triplets)
MARGIN=240
END=1808

@dataclass
class StaffLine:
    t0:float
    t1:float
    left:int
    right:int
    bars:list
    @property
    def first(self):return self.bars[0]
    def x(self,t):
        return round(MARGIN+(END-MARGIN)*(t-self.t0)/(self.t1-self.t0))
    def span(self):
        n=self.first.number
        return f'{n:03d}' if len(self.bars)==1 else f'{n:03d} – {self.bars[-1].number:03d}'
    def tag(self):
        return (self.first.bpm,self.first.num,self.first.den)

def make_lines(i, hits):
    raw=BARS[i]
    lines=[];ons=[h.tick for h in hits]
    firsts={hits[0].bar}
    for a,b in zip(hits,hits[1:]):
        if b.tick-a.off>=144:firsts.add(b.bar)
    def dense(bar):
        return (bar.bpm<75 or
                (i==3 and 93<=bar.number<=99) or
                (i==4 and 45<=bar.number<=53) or
                (i==5 and 21<=bar.number<=28) or
                (i==6 and 133<=bar.number<=140) or
                (i==7 and 162<=bar.number<=165))
    p=0
    while p<len(raw):
        b=raw[p]
        k=1
        if (not dense(b) and p+1<len(raw) and not dense(raw[p+1])
            and raw[p+1].number not in firsts and b.num==raw[p+1].num and b.den==raw[p+1].den and b.bpm==raw[p+1].bpm):
            k=2
        for count in (k,1):
            end=b.tick+b.ticks*count
            left=bisect.bisect_left(ons,b.tick)
            right=bisect.bisect_left(ons,end)
            row=StaffLine(seconds(i,b.tick)+PRE,seconds(i,end)+PRE,left,right,raw[p:p+count])
            prev={};ok=True
            for hit in hits[left:right]:
                x=round((hit.tick-b.tick)*(END-MARGIN)/(end-b.tick))
                sz=34 if hit.fret>=10 else 21
                if x-prev.get(hit.string,-100)<sz+3:ok=False
                if END-MARGIN-x<sz:ok=False
                prev[hit.string]=x+sz
            if ok:break
        assert ok,(i,p)
        lines.append(row);p+=count
    return lines

def idx_gap(notes,pos):
    return notes[pos].start-(notes[pos-1].end if pos else 0.)

class PlayAlong(ScoreView):
    def __init__(self,i):
        self.index=i
        self.hits=load(i)
        self.notes=[h.timed(i,PRE) for h in self.hits]
        self.codes=[technique(n,self.hits[k+1] if k+1<len(self.hits) else None) for k,n in enumerate(self.hits)]
        self._idx={id(n):k for k,n in enumerate(self.notes)}
        self.tuning='EADG';validate(self.notes,self.tuning)
        self.opens=TUNINGS[self.tuning]
        self.title=SHORT[i]
        self.track_count=7
        self.duration=duration(i)
        self.grid=Grid(BARS[i][0].bpm,PRE,4,1,1)
        self.tri=triplets(i)
        self.rows=make_lines(i,self.hits)
        self.start=[n.start for n in self.notes]
        self.rowtimes=[row.t0 for row in self.rows]
        self.backdrop=self.header()
        self._page=-1;self._frame=None;self._static=None;self._yuv=None;self._key=None
        self.lead=0.;self.uncertain=set()
        self.check_layout()
    def header(self):
        im=super().header()
        d=ImageDraw.Draw(im)
        d.rectangle((1050,18,1270,138),fill=INK)
        dot(d,1063,53,6,MUTED)
        d.line((1068,53,1068,33),fill=MUTED,width=3)
        text(d,1081,47,'BPM   /   拍号',21,MUTED,'cnr')
        d.rectangle((73,540,203,583),fill=INK)
        # Align a quiet identifier with the short title of the performance.
        if self.index in (2,3,5,6):
            x=73+font(60,'c').getlength(self.title)+30
            text(d,x,115,'THERE THERE',23,FADE,'b')
        return im
    def sounding(self,row):
        return row.left<row.right or (row.left>0 and self.notes[row.left-1].end>row.t0+.0001)
    def draw_tab(self,d,row,main):
        ys=self.ys(main)
        bg=SURFACE if main else INK
        digit=PALE if main else '#B9CECB'
        line='#4F666A' if main else '#354E52'
        label=211 if main else 560
        accent=GREEN if main else TEAL
        if row is None:
            mid(d,958,670,'尾声',34,MUTED,'cnr')
            return
        for k,y in enumerate(ys):
            mid(d,108,y,nname(self.opens[k],False),35 if main else 29,digit,'mb')
            mid(d,157,y,str(k+1),22 if main else 19,FADE,'m')
            d.line((187,y,1838,y),fill=line,width=2+(k>=3))
        for bar in row.bars:
            u0=row.t0+bar.time-row.first.time
            beat=bar.tempo*4/bar.den
            for j in range(bar.num):
                t=u0+beat*j
                x=row.x(t)
                isbar=j==0
                group=(bar.den==8 and j==3)
                col=accent if isbar or group else MUTED
                mid(d,x,label,str(j+1),24 if main else 21,col,'mb')
                if isbar:
                    pill(d,x+22,label-14,70,28,'#243B3E' if main else '#1B3437')
                    mid(d,x+57,label-1,f'{bar.number:03d}',19 if main else 18,'#BDCDCA','mb')
                d.line((x,ys[0]-18,x,ys[-1]+18),fill=('#486568' if main else '#385357') if isbar or group else ('#2C454A' if main else '#213338'),width=3 if isbar else 2)
                tick=bar.tick+round(j*96/bar.den)
                div=2 if bar.den==8 else 3 if tick in self.tri else 4
                if div==3:
                    end=row.x(t+beat)
                    a=x+(103 if isbar else 29);b=end-28
                    ctr=(a+b)//2
                    d.line([(a,label+4),(a,label-2),(ctr-16,label-2)],fill=FADE,width=2)
                    d.line([(b,label+4),(b,label-2),(ctr+16,label-2)],fill=FADE,width=2)
                    mid(d,ctr,label-2,'3',20,TEAL)
                for k in range(1,div):
                    u=row.x(t+k*beat/div)
                    if div==3 or k==div//2:
                        for y in range(ys[0]-10,ys[-1]+12,14):
                            d.line((u,y,u,y+4),fill='#31494D' if main else '#213438',width=2)
                    if main:
                        d.line((u,ys[-1]+25,u,ys[-1]+(34 if k==div//2 else 30)),fill='#3C585B',width=2)
        d.line((187,ys[0],187,ys[-1]),fill=line,width=3)
        d.line((1838,ys[0],1838,ys[-1]),fill=line,width=3)
        for ix in range(max(0,row.left-1),row.right):
            n=self.notes[ix]
            if n.end<=row.t0+.0001:continue
            y=ys[n.string-1]
            x0=max(X0-14,row.x(n.start))
            x1=min(X1+10,row.x(n.end))-5
            if x1>x0+7:
                pill(d,x0,y-(4 if main else 3),x1-x0,8 if main else 6,'#639B8C' if main else '#3B6D69')
        for ix in range(row.left,row.right):
            self.fret(d,ix,row,main,False)
            code=self.codes[ix][0]
            if code:
                x=row.x(self.notes[ix].start)
                y=ys[-1]+(37 if main else 30)
                pill(d,x-17,y-13,34,26,bg)
                mid(d,x,y-1,code,(24 if main else 21) if code not in ('H','P') else (21 if main else 18),TEAL if main else '#88BFB7')
        if not self.sounding(row):
            cy=(ys[0]+ys[-1])/2;cx=(X0+X1)//2
            pill(d,cx-75,cy-27,150,54,bg)
            mid(d,cx,cy-1,'休止',28,MUTED,'cnr')
    def draw_page(self,num):
        base=self.backdrop.copy()
        d=ImageDraw.Draw(base)
        row=self.rows[num]
        bar=row.first
        d.line((451,34,451,54),fill=LINE,width=2)
        text(d,475,42,'小节',22,MUTED,'cnr')
        text(d,535,44,row.span(),24,PALE,'mb')
        x=535+font(24,'mb').getlength(row.span())+19
        text(d,x,44,'/ '+str(len(BARS[self.index])),22,FADE,'m')
        text(d,1055,99,str(bar.bpm),41,PALE,'c')
        text(d,1152,97,'·',31,FADE,'b')
        rtext(d,1247,99,barlabel(bar),33,PALE,'mb')
        self.draw_tab(d,row,True)
        p=num+1
        if not self.sounding(row):
            while p<len(self.rows) and not self.sounding(self.rows[p]):p+=1
            if p==len(self.rows):p=num+1
        nxt=self.rows[p] if p<len(self.rows) else None
        if nxt:
            if nxt.tag()!=row.tag():
                what=barlabel(nxt.first)+' 拍' if nxt.first.bpm==bar.bpm else f'{nxt.first.bpm} BPM'
                text(d,79,558,what,22,TEAL,'cn')
            else:
                text(d,78,558,'预读' if p>num+1 else '下行',23,TEAL,'cn')
        if not self.sounding(row) and row.right<len(self.hits):
            h=self.hits[row.right]
            info=f'第 {h.bar} 小节进入     {mmss(self.notes[row.right].start,True)}'
            rtext(d,991,102,info,24,TEAL,'cn')
        self.draw_tab(d,nxt,False)
        self._static=base;self._page=num
    def positions(self,d,now,after,t):
        for item,x,live in ((now,82,True),(after,1516,False)):
            if item:
                idx=self._idx[id(item)];h=self.hits[idx]
                col=PALE if live else '#C3DEDB'
                val=pitch(self.index,item.midi)
                text(d,x,943,val,58 if live else 53,col,'b')
                text(d,x+1,1013,position(item),30,col,'cnr')
                rtext(d,x+307,877,notevalue(h.duration),22,MUTED,'cnr')
                code,info=self.codes[idx]
                if info:
                    rtext(d,x+310,945,info,22,GREEN if live else TEAL,'cn')
            elif live:
                text(d,x,946,'休止',46,PALE,'cn')
                if after:
                    gap=max(0.,after.start-t)
                    if gap>.8:
                        text(d,x+1,1013,f'还有 {max(1,math.ceil(gap))} 秒进入',26,MUTED,'cnr')
                    elif idx_gap(self.notes,self._idx[id(after)])>.8:
                        text(d,x+1,1013,'准备进入',26,GREEN,'cn')
                else:text(d,x+1,1013,'尾声',26,MUTED,'cnr')
            else:text(d,x,956,'—',45,FADE)
        self.fingerboard(d,now,after)

if __name__=='__main__':
    out=WORK/'previews';out.mkdir(exist_ok=True)
    sample={1:[1,13,16,37,93],2:[37,45,63,114],3:[93,95,109,115,116,119],4:[25,46,53],5:[4,21],6:[37,68],7:[1,26,54,115,162,190]}
    for i in sample:
        view=PlayAlong(i)
        print(i,len(view.rows),view.duration)
        for n in sample[i]:
            b=BARS[i][n-1]
            t=seconds(i,b.tick)+PRE+b.tempo*.66
            if n in (16,37) and i==1:t+=3*b.tempo
            if i==2 and n==63:t+=1.4*b.tempo
            if i==3 and n==109:t-=.5*b.tempo
            if i==4 and n==25:t+=.56*b.tempo
            if i==7 and n==54:t-=.6*b.tempo
            frame=view.frame(t).to_image()
            frame.resize((1152,648)).save(out/f'v{i}-{n}.png')
