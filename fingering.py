"""Assign playable strings without changing the observed octave."""
from dataclasses import dataclass
import math
from transcribe import Note,nname

TUNINGS={'EADG':(43,38,33,28),'DADG':(43,38,33,26),'BEADG':(43,38,33,28,23)}

def choose_tuning(notes,choice='auto'):
    low=min((n.midi for n in notes),default=28)
    if choice not in TUNINGS or min(TUNINGS[choice])>low:
        choice='EADG' if low>=28 else ('DADG' if low>=26 else 'BEADG')
    return choice

def assign(notes,choice='auto'):
    """Dynamic programming over string, fret, and approximate index-finger position.
    An open note permits a hand shift while ringing. Short repeated notes stay put.
    Strings are numbered 1 (highest, top of the tab) to 4 or 5 (lowest).
    """
    choice=choose_tuning(notes,choice)
    if not notes:return choice
    tuning=TUNINGS[choice]
    states=[]
    for note in notes:
        valid=[]
        for i,base in enumerate(tuning):
            f=note.midi-base
            if not 0<=f<=22:continue
            for hand in (range(1,16) if f==0 else range(max(1,f-3),f+1)):
                natural=.07*abs(hand-3)+.18*max(hand-5,0)+.22*max(f-9,0)+.15*max(f-13,0)
                natural+=.105*max(f-hand-1,0)+.075*(f==1)
                if f==0:natural-=.07
                valid.append((i+1,f,hand,natural))
        if not valid:raise ValueError(f'无法在所选调弦上演奏 {nname(note.midi)}')
        states.append(valid)
    cost=[st[3] for st in states[0]]
    back=[]
    for k in range(1,len(notes)):
        prev,n=notes[k-1],notes[k]
        interval=n.start-prev.start
        gap=max(0.,n.start-prev.end)
        speed=(1.34 if interval<.19 else 1.)*max(0.,1.-gap/.78)
        choices=[];links=[]
        for s,f,h,p in states[k]:
            best=(1e7,0)
            for j,(ps,pf,ph,_) in enumerate(states[k-1]):
                span=abs(h-ph)
                jump=abs(s-ps)
                string=.18*jump+.40*max(jump-1,0)
                shift=(.7*span+.24*max(span-2,0)**1.35)
                if f==0 or pf==0:shift*=.27
                extension=.035*abs(f-pf) if f and pf else 0.
                awkward=.18*(jump>=1 and f==pf and f>0)
                if n.midi==prev.midi and s!=ps:awkward+=3.
                val=cost[j]+p+speed*(string+shift+extension+awkward)
                if val<best[0]:best=(val,j)
            choices.append(best[0]);links.append(best[1])
        cost=choices;back.append(links)
    which=min(range(len(cost)),key=cost.__getitem__)
    for k in range(len(notes)-1,-1,-1):
        notes[k].string,notes[k].fret=states[k][which][:2]
        if k:which=back[k-1][which]
    validate(notes,choice)
    return choice

def validate(notes,choice):
    last=0
    for n in notes:
        assert n.start>=last-1.e-4 and n.end>n.start and n.fret>=0 and n.fret<=22
        assert 1<=n.string<=len(TUNINGS[choice])
        assert n.fret+TUNINGS[choice][n.string-1]==n.midi
        last=n.end

def position(note):
    return f'{note.string} 弦  ·  '+('空弦' if note.fret==0 else f'{note.fret} 品')
