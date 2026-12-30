"""MusicXML 4.0 tablature with explicit strings, tuning, sustained notes and technique."""
from __future__ import annotations
from functools import lru_cache
from pathlib import Path
import lxml.etree as ET
from edition import SHORT,ROOT,WORK,STEMS,mmss,stamp,CUES,technique,pitchnames
from engrave import KEYS
from rhythm import Score
from editable import target
TYPES={1:'whole',2:'half',4:'quarter',8:'eighth',16:'16th',32:'32nd'}

def tag(parent,name,value=None,**attrs):
    c=ET.SubElement(parent,name,**{k.replace('_','-'):str(v) for k,v in attrs.items()})
    if value is not None:c.text=str(value)
    return c
@lru_cache
def schema():
    path=WORK/'validation'
    root=ET.parse(str(path/'w3c-musicxml.xsd'))
    for item in root.findall('{http://www.w3.org/2001/XMLSchema}import'):
        loc=item.get('schemaLocation').split('/')[-1]
        item.set('schemaLocation',str(path/('w3c-xml.xsd' if loc=='xml.xsd' else loc)))
    return ET.XMLSchema(root)
def piece(s,m,p):
    e=tag(m,'note')
    if p.rest:
        tag(e,'rest')
    else:
        h=s.hits[p.note]
        spelling=pitchnames(s.i)[h.midi%12]
        a=tag(e,'pitch')
        tag(a,'step',spelling[0])
        if len(spelling)>1:tag(a,'alter',1 if spelling[1]=='#' else -1)
        tag(a,'octave',h.midi//12-1)
    tag(e,'duration',p.value)
    if not p.rest:
        if not p.head:tag(e,'tie',type='stop')
        if not p.tail:tag(e,'tie',type='start')
    tag(e,'voice',1)
    tag(e,'type',TYPES[p.den])
    if p.dotted:tag(e,'dot')
    if p.tri:
        tm=tag(e,'time-modification')
        tag(tm,'actual-notes',3);tag(tm,'normal-notes',2)
        tag(tm,'normal-type','eighth')
    if p.rest and not p.tri:return
    z=tag(e,'notations')
    if p.tri:
        if p.tick%24==0:tag(z,'tuplet',type='start',number=1)
        if p.end%24==0:tag(z,'tuplet',type='stop',number=1)
    if p.rest:return
    if not p.head:tag(z,'tied',type='stop')
    if not p.tail:tag(z,'tied',type='start')
    if p.head and p.note>0 and s.hits[p.note-1].effect=='slide':tag(z,'slide',type='stop',number=1)
    if s.tech(p)=='slide':tag(z,'slide',type='start',number=1)
    if s.tech(p) in ['down','up','scoop']:
        arts=tag(z,'articulations');tag(arts,{'down':'falloff','up':'doit','scoop':'scoop'}[s.tech(p)])
    tech=tag(z,'technical')
    if s.close(p):
        fx='hammer-on' if h.fret>s.hits[p.note-1].fret else 'pull-off'
        tag(tech,fx,type='stop',number=1)
    if s.tech(p) in ('H','P'):
        tag(tech,'hammer-on' if s.tech(p)=='H' else 'pull-off',s.tech(p),type='start',number=1)
    tag(tech,'string',h.string);tag(tech,'fret',h.fret)

def create(s):
    i=s.i
    root=ET.Element('score-partwise',version='4.0')
    tag(tag(root,'work'),'work-title',SHORT[i])
    tag(root,'movement-title',SHORT[i])
    identity=tag(root,'identification')
    tag(tag(identity,'encoding'),'software','Bass TAB / EADG')
    listing=tag(root,'part-list')
    sp=tag(listing,'score-part',id='P1')
    tag(sp,'part-name','Electric Bass')
    tag(sp,'part-abbreviation','Bass')
    ins=tag(sp,'score-instrument',id='P1-I1')
    tag(ins,'instrument-name','Electric Bass')
    tag(ins,'instrument-sound','pluck.bass.electric')
    md=tag(sp,'midi-instrument',id='P1-I1')
    tag(md,'midi-channel',1);tag(md,'midi-program',34)
    part=tag(root,'part',id='P1')
    prev=None
    for k,b in enumerate(s.bars):
        m=tag(part,'measure',number=b.number)
        tm=not prev or (prev.num,prev.den)!=(b.num,b.den)
        if tm or b.number in KEYS[i]:
            attrs=tag(m,'attributes')
            if k==0:tag(attrs,'divisions',24)
            if b.number in KEYS[i]:
                a=tag(attrs,'key');tag(a,'fifths',KEYS[i][b.number]);tag(a,'mode','minor')
            if tm:
                a=tag(attrs,'time');tag(a,'beats',b.num);tag(a,'beat-type',b.den)
            if k==0:
                a=tag(attrs,'clef');tag(a,'sign','TAB');tag(a,'line',3)
                a=tag(attrs,'staff-details');tag(a,'staff-lines',4)
                for n,(name,octave) in enumerate([('E',1),('A',1),('D',2),('G',2)],1):
                    t=tag(a,'staff-tuning',line=n);tag(t,'tuning-step',name);tag(t,'tuning-octave',octave)
        if prev is None or b.bpm!=prev.bpm:
            d=tag(m,'direction',placement='above')
            t=tag(tag(d,'direction-type'),'metronome')
            tag(t,'beat-unit','quarter');tag(t,'per-minute',b.bpm)
            tag(d,'sound',tempo=b.bpm)
        if b.number in CUES[i]:
            d=tag(m,'direction',placement='above')
            tag(tag(d,'direction-type'),'words',mmss(stamp(i,b.tick))+'  '+CUES[i][b.number])
        if b.number in s.empty:
            n=tag(m,'note');tag(n,'rest',measure='yes');tag(n,'duration',b.ticks);tag(n,'voice',1)
        else:
            for p in s.parts[k]:piece(s,m,p)
        if b.number==len(s.bars):tag(tag(m,'barline',location='right'),'bar-style','light-heavy')
        prev=b
    schema().assertValid(root)
    dest=target(i,'musicxml')
    ET.ElementTree(root).write(str(dest),encoding='UTF-8',pretty_print=True,xml_declaration=True)
    tree=ET.parse(str(dest))
    schema().assertValid(tree)
    for m,b in zip(tree.findall('part/measure'),s.bars):
        assert sum(int(n.text) for n in m.findall('note/duration'))==b.ticks
    assert len(tree.xpath('//note[pitch and not(tie[@type="stop"])]'))==len(s.hits)
    print(dest.name,dest.stat().st_size,'schema and durations OK')
if __name__=='__main__':
    for i in range(1,8):create(Score(i))
