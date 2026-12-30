"""Meter-aware rhythm spelling for print, Guitar Pro and MusicXML."""
from __future__ import annotations
from dataclasses import dataclass
from collections import Counter
from functools import lru_cache
from edition import BARS, load, triplets

# Ticks per quarter: 24. Triplet eighths use 8 ticks, straight eighths 12.
VALUES={96:(1,False),72:(2,True),48:(2,False),36:(4,True),24:(4,False),
        18:(8,True),12:(8,False),9:(16,True),8:(8,False),6:(16,False),3:(32,False)}
@dataclass
class Part:
    tick:int
    value:int
    note:int | None
    head:bool
    tail:bool
    @property
    def den(self):return VALUES[self.value][0]
    @property
    def dotted(self):return VALUES[self.value][1]
    @property
    def tri(self):return self.value==8
    @property
    def dur(self):return str(self.den)+('.' if self.dotted else '')
    @property
    def end(self):return self.tick+self.value
    @property
    def rest(self):return self.note is None

def _can_use(start,dur,num,den,rest):
    stop=start+dur
    # Dotted sixteenths in the chromatic run are individually articulated.
    if dur==9:return not rest
    if dur<=6:return True
    if den==8:
        if (stop-1)//36!=start//36:return False
        return start%12==0 and dur in (12,24,36)
    if dur==12:return start%12==0
    if dur==18:return start%24 in (0,6) and not rest
    if dur==24:
        return start%24==0 or (start%48==12 and not rest)
    if dur==36:
        return start%24==0 and not rest and (start%48==0 or num==6)
    if dur==48:
        return start%48==0 or (num==6 and start%24==0)
    if dur==72:
        return start%24==0 and (not rest or num==6) and (num==4 or start%72==0)
    if dur==96:
        return start==0 or (num==6 and start==48 and not rest)
    return False

@lru_cache(maxsize=4096)
def split(start,length,num,den,rest):
    if not length:return ()
    options=[]
    for dur in VALUES:
        if dur==8 or dur>length or not _can_use(start,dur,num,den,rest):continue
        nxt=split(start+dur,length-dur,num,den,rest)
        cand=(dur,)+nxt
        # Prefer the fewest ties. At equal cost end the first segment on a strong beat.
        s=start
        cost=10*len(cand)
        for v in cand[:-1]:
            s+=v
            if den==8:cost+=0 if s%36==0 else 1 if s%12==0 else 3
            else:cost+=0 if s%48==0 else 1 if s%24==0 else 2 if s%12==0 else 3
        cost+=sum(.15 if VALUES[d][1] else 0. for d in cand)
        options.append((cost,tuple(-d for d in cand),cand))
    assert options,(start,length,num,den,rest)
    return min(options)[2]

class Score:
    def __init__(self,i):
        self.i=i;self.hits=load(i);self.bars=BARS[i]
        self.tri=triplets(i);self.parts=[];self.empty=set();self.segments=[]
        k=0
        for b in self.bars:
            t=b.tick;stop=t+b.ticks
            group=[]
            while t<stop:
                while k<len(self.hits) and self.hits[k].off<=t:k+=1
                h=self.hits[k] if k<len(self.hits) else None
                rest=h is None or t<h.tick
                end=min(stop,(h.tick if rest else h.off) if h else stop)
                if t//24*24 in self.tri:
                    assert (end-t)%8==0 and end<=t//24*24+24,(i,b,t,end)
                    ds=(8,)*((end-t)//8)
                else:
                    ds=split(t-b.tick,end-t,b.num,b.den,rest)
                for value in ds:
                    part=Part(t,value,None if rest else k,not rest and t==h.tick,not rest and t+value==h.off)
                    group.append(part);t+=value
            assert t==stop and group
            self.parts.append(group)
            if all(q.rest for q in group):self.empty.add(b.number)
        self.check()
    def check(self):
        k=-1
        last=0
        for b,group in zip(self.bars,self.parts):
            assert sum(p.value for p in group)==b.ticks
            for p in group:
                assert p.tick==last
                last=p.end
                if p.rest:continue
                if p.head:k+=1
                assert p.note==k
                n=self.hits[p.note]
                assert n.tick<=p.tick<p.end<=n.off
                assert p.head==(n.tick==p.tick)
                assert p.tail==(n.off==p.end)
                if n.effect in ['slide','legato']:
                    q=self.hits[p.note+1]
                    assert q.string==n.string and q.tick==n.off and q.fret!=n.fret
        assert k==len(self.hits)-1
    def tech(self,p):
        if p.rest:return ''
        n=self.hits[p.note]
        if n.effect=='scoop' and p.head:return 'scoop'
        if not p.tail:return ''
        if n.effect=='legato':return 'H' if self.hits[p.note+1].fret>n.fret else 'P'
        if n.effect in ('down','up','slide'):return n.effect
        return ''
    def close(self,p):
        return (not p.rest and p.head and p.note and self.hits[p.note-1].effect=='legato')
    def mrest(self,k):
        # number of silent bars starting at zero-based k before a tempo or meter change
        count=0;b=self.bars[k]
        for e in self.bars[k:]:
            if e.number not in self.empty or (e.bpm,e.num,e.den)!=(b.bpm,b.num,b.den):break
            count+=1
        return count

if __name__=='__main__':
    for i in range(1,8):
        s=Score(i)
        print(i,len(s.hits),len(s.empty),len(s.bars),Counter(p.value for m in s.parts for p in m))
        print('ties',sum(not p.tail and not p.rest for m in s.parts for p in m))
        for k,m in enumerate(s.parts):
            if k+1 in [[13,14,21,25,37],[5,6,37,38,45,46,47],[5,6,7,8,93,95,117,120],[25,45,53,54,55],[4,5,21],[13,17,21,61,68],[26,27,42,51,54]][i-1]:
                print(k+1,' '.join(('r' if p.rest else str(s.hits[p.note].fret)+':')+p.dur+('~' if not p.rest and not p.tail else '')+s.tech(p) for p in m))
