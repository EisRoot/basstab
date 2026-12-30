"""Recover string and fret numbers from the actual vector PDF pages."""
from __future__ import annotations
import re
import json
from collections import Counter
from pathlib import Path
from itertools import groupby
import fitz
from engrave import TEMPDIR
from edition import STEMS, ROOT, WORK, CUES, BARS, mmss, stamp
from rhythm import Score

def page_scan(page):
    ys=sorted([d['rect'].y0 for d in page.get_drawings() if d['rect'].width>450 and d['rect'].height<.1 and d['color'] and abs(d['color'][0]-.25)<.001])
    assert len(ys)%4==0
    rows=[{'bars':[], 'notes':[], 'y':y} for y in ys[::4]]
    spans=[s for b in page.get_text('dict')['blocks'] for l in b.get('lines',[]) for s in l['spans']]
    hp=[];cues=[]
    for s in spans:
        x,y=s['origin'];text=s['text'].strip()
        if s['color']==0x335254 and s['font']=='NimbusSans-Regular':
            idx=min(range(len(rows)),key=lambda j:abs(y+52-rows[j]['y']))
            for v in text.split():
                if v.isdigit():rows[idx]['bars'].append(int(v))
        if s['font']=='C059-Bold':
            idx=min(range(len(ys)),key=lambda j:abs(y-3.4-ys[j]))
            assert abs(y-ys[idx]-3.4)<.8,(x,y,text,y-ys[idx])
            for match in re.finditer(r'\d+',text):
                rows[idx//4]['notes'].append((x+match.start()*5.9,idx%4+1,int(match[0])))
        if s['font']=='NimbusSans-Bold':
            if text in ['H','P']:hp.append(text)
            if re.fullmatch(r'\d\d:\d\d',text):cues.append(text)
    for r in rows:
        r['notes'].sort();r['bars'].sort()
        assert r['bars']
    return rows,cues,hp

def validate_print(i,full=False,verbose=False):
    sc=Score(i)
    doc=fitz.open((ROOT/'pdf' if full else TEMPDIR)/(STEMS[i]+'.pdf'))
    pages=[]; cues=[];hh=[]; lines=[];actual_count=0
    for page in doc:
        groups,times,hp=page_scan(page)
        lines.extend(groups);cues+=times;hh+=hp
        pages.append(groups[0]['bars'][0])
    expected=[];k=0
    while k<len(sc.bars):
        expected.append(k+1);k+=max(1,sc.mrest(k))
    assert [m for group in lines for m in group['bars']]==expected
    for j,r in enumerate(lines):
        m=r['bars'][0]
        a=sc.bars[m-1].tick;e=sc.bars[lines[j+1]['bars'][0]-1].tick if j+1<len(lines) else sc.bars[-1].tick+sc.bars[-1].ticks
        notes=[(n.string,n.fret) for n in sc.hits if a<=n.tick<e]
        actual_count+=len(notes)
        display=[(s,f) for _,s,f in r['notes']]
        exp=[]
        for mparts in sc.parts:
            for part in mparts:
                if not a<=part.tick<e or part.rest:continue
                h=sc.hits[part.note]
                if part.head or part.tick==a or sc.tech(part) in ('H','P','slide'):
                    exp.append((h.string,h.fret))
        if display!=exp:
            print('mismatch',i,m,'to',r['bars'][-1],len(display),len(exp))
            print(display)
            print(exp)
            if not verbose:raise AssertionError('Incorrect tabs in printed score')
    assert actual_count==len(sc.hits)
    assert Counter(hh)==Counter(sc.tech(p) for group in sc.parts for p in group if sc.tech(p) in ('H','P'))
    assert Counter(cues)==Counter(mmss(stamp(i,sc.bars[m-1].tick)) for m in CUES[i]),(i,cues)
    print('Checked',i,len(lines),'systems,',actual_count,'attacks,',len(hh),'H/P,',len(cues),'times. Starts',pages)
    doc.close()
    return pages

if __name__=='__main__':
    import sys
    for i in range(1,8):
        validate_print(i,full='--full' in sys.argv,verbose='--detail' in sys.argv)
