"""Source transcription workspace. Time is integer ticks, with explicit meter and tempo changes."""
from __future__ import annotations
from dataclasses import dataclass,asdict,field
from pathlib import Path
from collections import defaultdict,Counter
import math, json, itertools,bisect
from studio import BARS,SHORT,STARTS,WORK,NAMES,name
from fingering import TUNINGS,validate
from transcribe import Note
TPQ=24
SYMS='0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefg'
def tone(c):
    return SYMS.index(c)+28
def char(m):
    return SYMS[m-28]
def seconds(i,tick):
    bars=BARS[i]
    bar=bars[max(0,bisect.bisect_right([b.tick for b in bars],tick)-1)]
    return bar.sec(tick-bar.tick)-bars[0].time
@dataclass
class Hit:
    tick:int
    off:int
    midi:int
    bar:int
    local:int
    string:int=0
    fret:int=-1
    effect:str=''
    staccato:bool=False
    hint:int=0
    def timed(self,i,lead=0.):
        return Note(seconds(i,self.tick)+lead,seconds(i,self.off)+lead,self.midi,1.,self.string,self.fret)
    @property
    def duration(self):return self.off-self.tick
    def pack(self):
        return asdict(self)

class Chart:
    def __init__(self,i):
        self.i=i;self.bars=BARS[i];self.rows={}
        self.hints={};self.tech={}
        self.tags={};self.sync={}
    def set(self,n,pattern,overwrite=False):
        if isinstance(n,(list,tuple,range)):
            for j in n:self.set(j,pattern,overwrite)
            return self
        assert 1<=n<=len(self.bars)
        assert overwrite or n not in self.rows,(self.i,n,self.rows.get(n),pattern)
        if not pattern:pattern='.'*int(self.bars[n-1].length*4)
        if isinstance(pattern,str):
            pattern=pattern.replace(' ','').replace('|','')
            units=self.bars[n-1].ticks/len(pattern)
            if units not in [3,4,6,8,12,24]:
                raise ValueError((self.i,n,pattern,len(pattern)))
            ev=[(int(units)*idx,c) for idx,c in enumerate(pattern)]
        else:
            ev=[(round(x*6),c) for x,c in pattern]
        assert len(ev)>0
        assert all(0<=k<self.bars[n-1].ticks and (c in SYMS or c in '.-') for k,c in ev),(n,ev)
        assert all(a[0]<b[0] for a,b in zip(ev,ev[1:])),(n,ev)
        self.rows[n]=ev
        return self
    def seq(self,n,*patterns):
        for j,pat in enumerate(patterns):self.set(n+j,pat)
        return self
    def edit(self,n,pat):
        return self.set(n,pat,True)
    def hint(self,n,idx,string):
        for bar in (n if isinstance(n,(list,tuple,range)) else [n]):
            for pos in (idx if isinstance(idx,(list,tuple,range)) else [idx]):
                self.hints[bar,round(6*pos)]=string
        return self
    def fx(self,n,idx,effect):
        for bar in (n if isinstance(n,(list,tuple,range)) else [n]):
            for pos in (idx if isinstance(idx,(list,tuple,range)) else [idx]):
                self.tech[bar,round(6*pos)]=effect
        return self
    def save(self):
        hits=[];prev=None;seen=set()
        for b in self.bars:
            m=b.number
            for k,c in self.rows.get(m,[(0,'.')]):
                x=b.tick+k
                if c=='-':
                    assert prev is not None,(m,k)
                    continue
                if prev is not None:
                    prev.off=x;prev=None
                if c!='.':
                    seen.add((m,k))
                    fx=self.tech.get((m,k),'')
                    prev=Hit(x,-1,tone(c),m,k,hint=self.hints.get((m,k),0),effect='' if fx=='stacc' else fx,staccato=fx=='stacc')
                    hits.append(prev)
        if prev is not None:prev.off=b.tick+b.ticks
        assert not set(self.hints)-seen,sorted(set(self.hints)-seen)
        assert not set(self.tech)-seen,sorted(set(self.tech)-seen)
        assert all(h.duration>=3 for h in hits)
        positions(self.i,hits)
        write(self.i,hits)
        return hits

def positions(i,hits):
    """Choose one consistent position for each performed note. Keep low-register lines on IV."""
    states=[]
    for note in hits:
        valid=[]
        for s,base in enumerate(TUNINGS['EADG'],1):
            f=note.midi-base
            if note.hint and s!=note.hint:continue
            if f<0 or f>19:continue
            if f==0 and note.effect in ['down','slide','up','scoop']:continue
            for hand in (range(1,16) if f==0 else range(max(1,f-3),f+1)):
                # Strong preference for IV for E1..B1, then adapt C2–D2 to hand shape.
                pitch=note.midi
                favor=(4 if pitch<=35 else 1.15 if pitch==36 else .88 if pitch==37 else .16 if pitch==38 else 0)
                cost=(.024*abs(hand-4)+.036*max(0,hand-6)+.125*max(f-9,0)+.30*max(f-12,0))
                if s!=4 and favor:cost+=favor
                if s==4 and f>10:cost+=.5
                if f-hand==3:cost+=.17 if hand<=3 else .061
                if f-hand==2:cost+=.037
                if f==0 and pitch!=28:cost+=.18
                if s==1:cost+=.06
                valid.append((s,f,hand,cost))
        if not valid:raise ValueError(note)
        states.append(valid)
    price=[v[-1] for v in states[0]]
    back=[]
    for k in range(1,len(hits)):
        note=hits[k];last=hits[k-1]
        delta=seconds(i,note.tick)-seconds(i,last.tick)
        rest=max(0.,seconds(i,note.tick)-seconds(i,last.off))
        speed=(.56+.56*min(1.9,.24/max(delta,.02)))*max(0.,1.-rest/.72)
        if delta>.84:speed*=.52
        costs=[];links=[]
        for s,f,h,p in states[k]:
            best=(1e13,0)
            for j,(a,b,c,_) in enumerate(states[k-1]):
                fretchange=abs(f-b)
                dist=abs(h-c)
                cross=abs(s-a)
                tr=.24*cross+.26*max(0,cross-1)+.35*max(0,cross-2)
                shift=.45*dist+.14*max(0,dist-2)**1.3
                if f==0 or b==0:shift*=.26
                if last.effect=='down' or note.effect=='scoop':shift*=.32
                if f and b:
                    tr+=.04*fretchange+.09*max(fretchange-3,0)
                    if f==b and cross:tr+=.13
                if note.midi==last.midi and s!=a:tr+=8
                if last.effect in ('slide','legato'):
                    if s!=a or (last.effect=='slide' and (not b or not f)):tr+=10000
                    shift*=.17
                if abs(note.midi-last.midi)==12 and cross==2 and abs(f-b)==2:tr-=.73
                if abs(note.midi-last.midi)==7 and cross==1 and abs(f-b)==2:tr-=.29
                cost=price[j]+p+speed*(shift+tr)
                if last.effect in ('slide','legato') and (s!=a or (last.effect=='slide' and (f==0 or b==0))):cost+=1.e6
                if cost<best[0]:best=(cost,j)
            costs.append(best[0]);links.append(best[1])
        back.append(links);price=costs
    j=min(range(len(price)),key=price.__getitem__)
    assert price[j]<1e6,'slide constraint broken'
    for k in reversed(range(len(hits))):
        hits[k].string,hits[k].fret=states[k][j][:2]
        if k:j=back[k-1][j]
    validate([h.timed(i) for h in hits],'EADG')

def write(i,hits):
    p=WORK/f'results/{i:02d}';p.mkdir(exist_ok=True,parents=True)
    (p/'events.json').write_text(json.dumps([h.pack() for h in hits],ensure_ascii=False,indent=1))
    print(i,SHORT[i],len(hits),'min/max',name(min(h.midi for h in hits)),name(max(h.midi for h in hits)), 'IV',sum(h.string==4 for h in hits),'low exceptions',sum(h.midi<=35 and h.string!=4 for h in hits),'max fret',max(h.fret for h in hits))
    c=defaultdict(list)
    for n in hits:c[n.bar].append(n)
    lines=[]
    for b in BARS[i]:
        t=seconds(i,b.tick)
        lines.append(f"{b.number:3} {int(t)//60}:{int(t)%60:02}   "+'  '.join(f"{n.local/6:g}·{name(n.midi)}({n.string}/{n.fret})"+('~' if n.effect else '') for n in c[b.number]))
    (p/'check.txt').write_text('\n'.join(lines)+'\n')
def load(i):
    return [Hit(**h) for h in json.loads((WORK/f'results/{i:02d}/events.json').read_text())]
