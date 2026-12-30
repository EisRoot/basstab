"""Interchange files and import tests, using the same quantized data as the videos."""
from __future__ import annotations
import csv, json, io, math, sys
from collections import Counter
from pathlib import Path
import numpy as np
import mido
import guitarpro
from guitarpro import models as gp
from studio import STARTS,CUTS
from edition import (BARS, SHORT, STEMS, CUES, ROOT, WORK, stamp, mmss, pitch, qlen, technique, notevalue)
from engrave import KEYS
from fingering import TUNINGS
from rhythm import Score

TIMESCALE=40
Q=960
CHROMA=gp.Color(0,105,94)
KEY_WORDS={-4:'Fm',-3:'Cm',-2:'Gm',-1:'Dm',0:'Am',1:'Em',2:'Bm',3:'F#m',4:'C#m'}
def gp_title(i):return {1:'An Duo',4:'Liang Zhi Lao Hu'}.get(i,SHORT[i])
def target(i,kind,ext=None):
    p=ROOT/kind;p.mkdir(exist_ok=True,parents=True)
    return p/(STEMS[i]+'.'+(ext or kind))
def get_key(i,m):
    mp=KEYS[i]
    return mp[max(k for k in mp if k<=m)]
def gp_tech(s,p):
    k=s.tech(p)
    return (k in ('H','P'),{'slide':[gp.SlideType.legatoSlideTo], 'down':[gp.SlideType.outDownwards],
                           'up':[gp.SlideType.outUpwards], 'scoop':[gp.SlideType.intoFromBelow]}.get(k,[]))
def guitar(s):
    i=s.i;dest=target(i,'gp5')
    song=gp.Song(title=gp_title(i),subtitle='Electric bass  /  E A D G',artist='THERE THERE' if i in (2,3,5,6) else '',
                tempoName='',tempo=s.bars[0].bpm,key=gp.KeySignature((get_key(i,1),1)))
    song.measureHeaders.clear()
    track=song.tracks[0]
    track.measures.clear()
    track.name='Electric Bass';track.channel.instrument=33;track.color=CHROMA;track.indicateTuning=True
    track.strings=[gp.GuitarString(k,midi) for k,midi in enumerate(TUNINGS['EADG'],1)]
    for k,b in enumerate(s.bars):
        beams={(4,4):[2,2,2,2],(6,4):[3,3,3,3],(6,8):[3,3,0,0]}[b.num,b.den]
        signature=gp.TimeSignature(b.num,gp.Duration(b.den),beams)
        key=gp.KeySignature((get_key(i,b.number),1))
        header=gp.MeasureHeader(number=b.number,start=Q+b.tick*TIMESCALE,timeSignature=signature,keySignature=key)
        if b.number in CUES[i]:
            header.marker=gp.Marker(f'{b.number:03d}  '+mmss(stamp(i,b.tick)),CHROMA)
        song.measureHeaders.append(header)
        m=gp.Measure(track,header)
        track.measures.append(m)
        v=m.voices[0]
        for j,p in enumerate(s.parts[k]):
            dur=gp.Duration(value=p.den,isDotted=p.dotted)
            if p.tri:dur.tuplet=gp.Tuplet(3,2)
            assert dur.time==p.value*TIMESCALE
            beat=gp.Beat(v,start=Q+p.tick*TIMESCALE,duration=dur,status=gp.BeatStatus.rest if p.rest else gp.BeatStatus.normal)
            if k and j==0 and b.bpm!=s.bars[k-1].bpm:
                beat.effect.mixTableChange=gp.MixTableChange(tempo=gp.MixTableItem(value=b.bpm),hideTempo=False)
            if not p.rest:
                n=s.hits[p.note]
                item=gp.Note(beat,value=n.fret,string=n.string,type=gp.NoteType.normal if p.head else gp.NoteType.tie)
                item.effect.hammer, item.effect.slides=gp_tech(s,p)
                if n.midi%12==10 and i in (2,3,4):item.swapAccidentals=True
                if n.midi%12==3 and i==3:item.swapAccidentals=True
                beat.notes.append(item)
            v.beats.append(beat)
    guitarpro.write(song,str(dest),version=(5,1,0))
    readgp(s,dest)
    return dest

def readgp(s,dest):
    doc=guitarpro.parse(str(dest));t=doc.tracks[0]
    assert len(t.measures)==len(s.bars)
    assert tuple(u.value for u in t.strings)==TUNINGS['EADG'] and t.channel.instrument==33
    attacks=[];tempo=doc.tempo
    for k,(m,b) in enumerate(zip(t.measures,s.bars)):
        assert (m.timeSignature.numerator,m.timeSignature.denominator.value)==(b.num,b.den),(k,m)
        assert m.start==Q+TIMESCALE*b.tick
        assert m.keySignature.value[0]==get_key(s.i,b.number)
        ps=s.parts[k];beats=m.voices[0].beats
        assert len(ps)==len(beats) and sum(bt.duration.time for bt in beats)==b.ticks*TIMESCALE
        assert not m.voices[1].beats
        for p,bt in zip(ps,beats):
            event=bt.effect.mixTableChange
            if event and event.tempo:tempo=event.tempo.value
            assert tempo==b.bpm
            assert bt.duration.time==p.value*TIMESCALE and bt.start==Q+TIMESCALE*p.tick
            if p.rest:
                assert bt.status==gp.BeatStatus.rest and not bt.notes
                continue
            assert bt.status==gp.BeatStatus.normal and len(bt.notes)==1
            note=bt.notes[0];h=s.hits[p.note]
            assert (note.string,note.value,note.realValue)==(h.string,h.fret,h.midi),(b.number,h,note.value,note.string,note.realValue)
            assert (note.effect.hammer,note.effect.slides)==gp_tech(s,p),(h,note.effect.slides)
            if note.type==gp.NoteType.normal:
                assert p.head
                attacks.append([p.tick,p.end,note.realValue,note.string,note.value])
            else:
                assert not p.head and note.type==gp.NoteType.tie
                attacks[-1][1]=p.end
    assert attacks==[[h.tick,h.off,h.midi,h.string,h.fret] for h in s.hits]

def velos(s):
    # Level of the isolated bass around each attack. Retain dynamic contrast
    # without encoding the click or a long note's release as a new attack.
    i=s.i
    with np.load(WORK/'analysis'/f'sp{i}.npz') as a:
        amp=a['amp'][1,:,4]
    values=[]
    for h in s.hits:
        x=(STARTS[i]-CUTS[i-1]+stamp(i,h.tick)-.12)
        dur=stamp(i,h.off)-stamp(i,h.tick)
        values.append(np.percentile(amp[round((x+.016)*100):max(round((x+.016)*100)+2,round((x+min(dur,.16))*100))],75))
    values=np.array(values)
    return list(np.clip(np.rint((values-np.median(values))*2.4+90),56,114).astype(int))
def midi(s):
    i=s.i;dest=target(i,'midi','mid')
    seq=mido.MidiFile(type=1,ticks_per_beat=Q)
    meta=mido.MidiTrack();notes=mido.MidiTrack()
    seq.tracks.extend((meta,notes))
    meta.append(mido.MetaMessage('track_name',name=gp_title(i)+' - Tempo',time=0))
    last=0;prev=None
    for b in s.bars:
        pos=b.tick*TIMESCALE
        events=[]
        if prev is None or (b.num,b.den)!=(prev.num,prev.den):
            events.append(mido.MetaMessage('time_signature',numerator=b.num,denominator=b.den,clocks_per_click=36 if b.den==8 else 24))
        if prev is None or b.bpm!=prev.bpm:
            events.append(mido.MetaMessage('set_tempo',tempo=mido.bpm2tempo(b.bpm)))
        if b.number in KEYS[i]:
            events.append(mido.MetaMessage('key_signature',key=KEY_WORDS[get_key(i,b.number)]))
        if b.number in CUES[i]:events.append(mido.MetaMessage('marker',text=f'm{b.number:03d}  '+mmss(stamp(i,b.tick))))
        for e in events:
            e.time=pos-last;last=pos;meta.append(e)
        prev=b
    stop=(b.tick+b.ticks)*TIMESCALE
    meta.append(mido.MetaMessage('end_of_track',time=stop-last))
    notes.append(mido.MetaMessage('track_name',name=gp_title(i)+' - Bass EADG',time=0))
    notes.append(mido.Message('program_change',program=33,channel=0,time=0))
    last=0
    for n,v in zip(s.hits,velos(s)):
        notes.append(mido.Message('note_on',channel=0,note=n.midi,velocity=int(v),time=n.tick*TIMESCALE-last))
        notes.append(mido.Message('note_off',channel=0,note=n.midi,velocity=0,time=n.duration*TIMESCALE))
        last=n.off*TIMESCALE
    notes.append(mido.MetaMessage('end_of_track',time=stop-last))
    seq.save(str(dest))
    seq=mido.MidiFile(str(dest));assert abs(seq.length-(s.bars[-1].stop-STARTS[i]))<.001
    t=0.;k=0
    for e in seq:
        t+=e.time
        if e.type not in ('note_on','note_off'):continue
        is_on=e.type=='note_on'
        h=s.hits[k]
        assert h.midi==e.note and abs(stamp(i,h.tick if is_on else h.off)-.12-t)<.001
        if not is_on:k+=1
    assert k==len(s.hits)
    return dest

def table(s):
    i=s.i;dest=target(i,'csv')
    marks={1:[78,80,82,84],2:list(range(37,45)),3:[78,108,109,112,113,115],
           4:[45,46,47,48,49,50,51,52,53],5:[35,36],6:list(range(53,61))+[133,134,135,136],
           7:list(range(114,138))+[152,153,162,163,164,165,168,169]}
    with dest.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['曲名','小节','拍号','速度（四分音符/分）','拍位（从1算起，按拍号分母）','视频起点（秒）','视频终点（秒）','实音','MIDI音高','弦号（1弦最高）','品位','时值（四分音符数）','时值说明','指法建议','练习提示'])
        for k,h in enumerate(s.hits):
            b=s.bars[h.bar-1]
            pos=1+h.local*b.den/96.
            mark=''
            if h.bar in marks[i]:
                if i==7 and 114<=h.bar<=137:mark='低音与八度有重叠，按主线练习'
                elif i==2:mark='低音有延响，注意高音回应'
                elif i==7 and 162<=h.bar<=165:mark='鼓声重，快速重复音为估计'
                else:mark='建议对照原声慢练'
            w.writerow([SHORT[i],h.bar,f'{b.num}/{b.den}',b.bpm,round(pos,5),f'{stamp(i,h.tick):.4f}',f'{stamp(i,h.off):.4f}',pitch(i,h.midi,False),h.midi,h.string,h.fret,
                        round(h.duration/24,6),notevalue(h.duration),technique(h,s.hits[k+1] if k+1<len(s.hits) else None)[1],mark])
    with dest.open(encoding='utf-8-sig') as f:
        rows=list(csv.reader(f))
        assert len(rows)==1+len(s.hits)
        assert all(len(r)==15 for r in rows)
    return dest

if __name__=='__main__':
    for i in (list(map(int,sys.argv[1:])) or range(1,8)):
        s=Score(i)
        for fn in [guitar,midi,table]:
            path=fn(s);print(path.name,path.stat().st_size,'ok')
