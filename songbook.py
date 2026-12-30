"""Performer's score. A4, linked index and rehearsal points keyed to the videos."""
from __future__ import annotations
import bisect, io, os, json, math, hashlib, textwrap
from pathlib import Path
from collections import Counter
from functools import lru_cache
import fitz
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from fontTools import subset
from fontTools.ttLib import TTFont
from edition import (BARS, ROOT, WORK, STEMS, SHORT, CUES, PLAN, R, mmss, stamp, duration, load)
from engrave import TEMPDIR
from inspect_print import validate_print

PD=ROOT/'pdf'
PD.mkdir(exist_ok=True,parents=True)
INK='#122A2C';ACC='#00695E';MUTED='#475F60';LIGHT='#D7E4E0';WASH='#EFF6F3'; WHITE='#FFFFFF'
X=39.6;RIGHT=555.7;PW=595.28;PH=841.89
FONTS=TEMPDIR/'fonts';FONTS.mkdir(exist_ok=True)
FONTFILES={
    'CNR':'opentype/noto/NotoSansCJK-Regular.ttc','CNB':'opentype/noto/NotoSansCJK-Bold.ttc',
    'AM':'truetype/dejavu/DejaVuSansMono.ttf','AB':'truetype/dejavu/DejaVuSansMono-Bold.ttf',
    'HB':'truetype/open-sans/OpenSans-Bold.ttf', 'HR':'truetype/open-sans/OpenSans-Regular.ttf',
}
def truetype(f,key):
    # Convert the subset outlines to quadratic splines. This preserves CID glyph
    # shapes under Type0 Identity-H in viewers which do not follow CFF CID maps.
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.fontBuilder import FontBuilder
    builder=FontBuilder(f['head'].unitsPerEm,isTTF=True)
    builder.setupGlyphOrder(f.getGlyphOrder())
    builder.setupCharacterMap(f.getBestCmap())
    glyphs={}
    source=f.getGlyphSet()
    for name in f.getGlyphOrder():
        pen=TTGlyphPen(None)
        source[name].draw(Cu2QuPen(pen,1.0,reverse_direction=True))
        glyphs[name]=pen.glyph()
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics(f['hmtx'].metrics)
    builder.setupHorizontalHeader(ascent=f['hhea'].ascent,descent=f['hhea'].descent)
    kind='Bold' if key=='CNB' else 'Regular'
    builder.setupNameTable({'familyName':'Noto Sans SC Bass '+kind,'styleName':kind,
                            'fullName':'Noto Sans SC Bass '+kind, 'psName':'NotoSansSCBass-'+kind})
    builder.setupOS2(sTypoAscender=f['OS/2'].sTypoAscender,sTypoDescender=f['OS/2'].sTypoDescender,
                     usWinAscent=f['OS/2'].usWinAscent, usWinDescent=f['OS/2'].usWinDescent,
                     usWeightClass=f['OS/2'].usWeightClass)
    builder.setupPost()
    return builder.font
def init_fonts():
    sample=''.join((R/name).read_text() for name in ['edition.py','songbook.py','studio.py'])
    sample+=''.join(chr(k) for k in range(32,127))+' → × – − · ↓ ① ② ③ ④'
    for key,path in FONTFILES.items():
        original=Path('/usr/share/fonts')/path
        fontfile=FONTS/(key+'.ttf')
        tag=FONTS/(key+'.txt')
        test=hashlib.sha256(sample.encode()).hexdigest()
        if not tag.exists() or tag.read_text()!=test or not fontfile.exists():
            f=TTFont(original,fontNumber=2 if path.endswith('.ttc') else 0)
            options=subset.Options();options.layout_features=[];options.hinting=False;options.notdef_outline=True
            supp=subset.Subsetter(options=options)
            supp.populate(text=sample)
            supp.subset(f)
            if 'CFF ' in f:f=truetype(f,key)
            f.save(fontfile)
            tag.write_text(test)
        FONTFILES[key]=str(fontfile)
def rgb(c):
    return tuple(int(c[s:s+2],16)/255 for s in (1,3,5))
@lru_cache
def family(name):
    return fitz.Font(fontfile=FONTFILES[name])
class Page:
    def __init__(self,page):
        self.page=page;self.buf=io.BytesIO()
        self.can=canvas.Canvas(self.buf,pagesize=(page.rect.width,page.rect.height))
        self.h=page.rect.height
        self.strings=[]
    def line(self,x,y,x1,y1,w=.5,col=LIGHT):
        c=self.can;c.setLineWidth(w);c.setStrokeColor(HexColor(col))
        c.line(x,self.h-y,x1,self.h-y1)
    def rect(self,x,y,w,h,col=ACC,rad=0):
        c=self.can;c.setFillColor(HexColor(col))
        c.roundRect(x,self.h-y-h,w,h,rad,stroke=0,fill=1)
    def txt(self,x,y,s,size=10,key='CNR',color=INK,align='left',maxw=None):
        s=str(s)
        f=family(key);length=f.text_length(s,fontsize=size)
        if maxw and length>maxw:size*=maxw/length;length=maxw
        if align=='right':x-=length
        if align=='center':x-=length/2
        assert x>13 and x+length<580,(s,x,length)
        missing=[c for c in s if not f.has_glyph(ord(c))]
        assert not missing,(s,missing,key)
        self.strings.append((x,y,s,size,key,color));return x+length
    def logo(self,x,y,scale=1):
        for j,w in enumerate([7,13,18,10,6]):
            self.rect(x+4.4*j*scale,y-scale*w/2,2.5*scale,w*scale,ACC,1.24*scale)
    def finish(self):
        self.can.showPage();self.can.save()
        with fitz.open('pdf',self.buf.getvalue()) as shapes:
            self.page.show_pdf_page(self.page.rect,shapes,0)
        for x,y,s,size,key,color in self.strings:
            self.page.insert_text((x,y),s,fontsize=size,fontname=key,fontfile=FONTFILES[key],color=rgb(color))
def time_sig(i,first=1,last=None):
    bars=BARS[i][first-1:last]
    def series(a):
        return ' → '.join(v for j,v in enumerate(a) if not j or a[j-1]!=v)
    return (series([f'{b.bpm}' for b in bars]),series([f'{b.num}/{b.den}' for b in bars]))
def first_note(i):
    return load(i)[0]
def mark_position(h):
    if h.bar==4 and h.local==84:return '第 4 小节第 4 拍后半拍'
    return f'第 {h.bar} 小节第 1 拍'
def title_name(i):
    return ('THERE THERE  /  ' if i in (2,3,5,6) else '')+SHORT[i]
def index_page(p,starts,counts,total):
    d=Page(p)
    d.logo(X,36)
    d.txt(71,39.7,'THERE THERE',11,'HB',ACC)
    d.txt(RIGHT,39.7,'BASS   /   E A D G',10,'AB',ACC,'right')
    d.line(X,54,RIGHT,54,1,ACC)
    d.txt(X-1,100,'贝斯跟弹谱',32,'CNB',INK)
    d.txt(X,124,'四弦贝斯   ·   五线谱与四线谱',12,'CNR',MUTED)
    d.txt(RIGHT,99,'07',34,'AB',ACC,'right')
    d.txt(RIGHT,123,'分曲视频同步版',10.6,'CNB',MUTED,'right')
    d.rect(X,150,RIGHT-X,27,INK)
    cols=[(X+12,'曲目','left'),(231,'速度 BPM','center'),(327,'拍号','center'),(406,'首音小节','center'),(473,'首音时间','center'),(540,'页码','right')]
    for x,v,align in cols:d.txt(x,168,v,9.5,'CNB',WHITE,align)
    for j in range(7):
        i=j+1;y=177+j*41.5
        if j%2==0:d.rect(X,y,RIGHT-X,41.5,WASH)
        mid=y+25
        d.txt(52,mid,f'{i:02d}',10,'AB',ACC)
        d.txt(79,mid,SHORT[i],12.3,'CNB' if i in (1,4) else 'HB',INK,maxw=102)
        bpm,meter=time_sig(i)
        h=first_note(i)
        d.txt(231,mid,bpm,10.2,'CNR',INK,'center',84)
        d.txt(327,mid,meter,10.2,'CNR',INK,'center',95)
        d.txt(406,mid,str(h.bar),10.2,'AM',INK,'center')
        d.txt(473,mid,mmss(stamp(i,h.tick),True),10.1,'AM',INK,'center')
        d.txt(540,mid,f'{starts[i]+1:02}',11.5,'AB',ACC,'right')
        d.line(X,y+41.5,RIGHT,y+41.5,.45,LIGHT)
        p.insert_link({'kind':fitz.LINK_GOTO,'from':fitz.Rect(X,y,RIGHT,y+41.5),'page':starts[i],'to':fitz.Point(0,0)})
    d.txt(X,489,'点曲名跳到分谱，点页眉的曲号返回。时间从每首视频的开头算起，速度按四分音符计。',9.6,'CNR',MUTED)
    d.txt(X,531,'读谱与指法',15.5,'CNB',INK)
    d.line(X,544,RIGHT,544,.9,ACC)
    for n,(letter,tune) in enumerate(zip('GDAE',('G2','D2','A1','E1'))):
        y=569+n*16.5
        d.txt(40,y+3,f'{n+1} 弦',9.1,'CNR',MUTED)
        d.txt(80,y+3.5,tune,9.6,'AB',ACC if n==3 else INK)
        d.line(101,y,179,y,.52+n*.22,ACC if n==3 else MUTED)
    d.line(101,569,101,618.5,1.5,INK)
    d.line(179,569,179,618.5,.6,INK)
    d.txt(202,571,'数字指品位，0 表示空弦。最下方是第 4 弦。',10.7,'CNB',INK)
    d.txt(202,593,'E1 到 B1 都放在第 4 弦。其余音按前后乐句选弦，',10.2,'CNR',MUTED)
    d.txt(202,612,'换把时可以提前看视频里的“下一音”和指板空心圈。',10.2,'CNR',MUTED)
    lines=[
        ('延音与休止','同音连线或括号品位表示保持前音，不再拨弦。长休止上方的数字为小节数。'),
        ('击弦与滑音','H 表示击弦，P 表示勾弦。斜线连接两个品位，sl. in、up、down 表示滑入、上滑或下滑。'),
        ('时值与弱起','以十六分为基础，保留三连音与更短的经过音。《The Cry》从第 4 小节第 4 拍后半拍进入。'),
        ('跟弹提示','谱面取录音中主要的单音贝斯线。快速滑音、重叠八度和鼓声较重处，建议放慢视频核对。')]
    for j,(a,b) in enumerate(lines):
        y=657+j*31.5
        d.txt(X,y,a,10.3,'CNB',ACC)
        d.txt(124,y,b,10.0,'CNR',INK,maxw=RIGHT-124)
    d.line(X,794,RIGHT,794,.65,LIGHT)
    d.txt(X,816,'BASS TAB     /     01  –  07',9.1,'AB',ACC)
    d.txt(RIGHT,816,f'01  /  {total:02d}',9.2,'AM',INK,'right')
    d.finish()

def decorate(page,i,k,first,last,pg,total,combined):
    d=Page(page)
    d.rect(X,23.5,29,29,ACC,4)
    d.txt(X+14.5,42.2,f'{i:02d}',11,'AB',WHITE,'center')
    x=d.txt(80,45.8,SHORT[i],19.2,'CNB' if i in (1,4) else 'HB',INK,maxw=139)
    if i in (2,3,5,6):d.txt(x+10,45,'THERE THERE',8.6,'HB',MUTED)
    b,m=time_sig(i,first,last)
    d.txt(RIGHT,32.3,f'{b} BPM    /    {m}',9.3,'CNB',ACC,'right',220)
    start=stamp(i,BARS[i][first-1].tick) if first!=1 else 0.
    d.txt(RIGHT,49,f'第 {first} – {last} 小节   ·   {mmss(start)}',9.9,'CNR',MUTED,'right')
    d.line(X,62,RIGHT,62,.9,ACC)
    d.line(X,798,RIGHT,798,.6,LIGHT)
    d.txt(X,817,'E A D G',9.3,'AB',ACC)
    d.txt(94,817,'低 → 高',8.6,'CNR',MUTED)
    desc='0  空弦      H  击弦      P  勾弦      斜线  滑音      括号  延音'
    d.txt(171.5,817,desc,8.8,'CNR',MUTED)
    d.txt(RIGHT,817,f'{pg:02d}  /  {total:02d}',9.3,'AM',INK,'right')
    d.finish()
    if combined:page.insert_link({'kind':fitz.LINK_GOTO,'from':fitz.Rect(X,15,237,61),'page':0,'to':fitz.Point(0,0)})

def make(scores,indices):
    combined=len(indices)>1
    doc=fitz.open()
    if combined:doc.new_page(width=PW,height=PH)
    starts={};counts={};toc=[]
    for i in indices:
        starts[i]=len(doc)
        with fitz.open(TEMPDIR/(STEMS[i]+'.pdf')) as src:
            counts[i]=len(src)
            doc.insert_pdf(src)
    total=len(doc)
    if combined:
        index_page(doc[0],starts,counts,total)
        toc.append([1,'目录与读谱说明',1])
    for i in indices:
        pages=scores[i]
        assert len(pages)==counts[i]
        toc.append([1,f'{i:02d}   '+SHORT[i],starts[i]+1])
        for m,title in CUES[i].items():
            p=bisect.bisect_right(pages,m)-1
            bm=mmss(stamp(i,BARS[i][m-1].tick))+f'    {m:03d}   '+title
            toc.append([2,bm,starts[i]+p+1])
        for k,b1 in enumerate(pages):
            page=starts[i]+k
            b2=pages[k+1]-1 if k+1<len(pages) else len(BARS[i])
            decorate(doc[page],i,k,b1,b2,page+1,total,combined)
    doc.set_toc(toc,collapse=1)
    name='贝斯跟弹谱合集' if combined else title_name(i)+'  ·  四弦贝斯谱'
    doc.set_metadata({'title':name,'subject':'E A D G  |  五线谱与四线谱','creator':'LilyPond · ReportLab · PyMuPDF','keywords':'bass, tablature, 四弦贝斯, 量化谱'})
    path=PD/(('Bass-Collection' if combined else STEMS[i])+'.pdf')
    doc.save(path,garbage=4,deflate=True,clean=True)
    doc.close()
    print(path.name,total,'pages',path.stat().st_size,'bytes')
    with fitz.open(path) as doc:
        assert len(doc)==total
        if combined:
            assert len(doc[0].get_links())==7
            for j,t in enumerate(doc):
                assert len(t.get_links())== (1 if j else 7)
                t.get_pixmap(matrix=fitz.Matrix(1.5,1.5)).save(str(TEMPDIR/f'print-{j+1:02d}.png'))
if __name__=='__main__':
    scores={i:validate_print(i) for i in range(1,8)}
    (WORK/'pages.json').write_text(json.dumps(scores))
    init_fonts()
    make(scores,range(1,8))
    for i in range(1,8):make(scores,[i])
