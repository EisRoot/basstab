"""Utilities shared by the printed, synchronized and editable editions."""
from __future__ import annotations
from fractions import Fraction
import math
from studio import BARS, STARTS, WORK, R, NAMES, SHORT, FS, PLAN
from arrange import seconds, load

ROOT=R/'output'
STEMS=['','01-Anduo','02-Stripped','03-Green','04-Liang-Zhi-Laohu','05-The-Cry','06-balahood','07-TELL-1025']
PRE=.12
TAIL=[0,1.10,1.42,0.,1.51,0.,0.,0.]
def limits(i):
    return (round((STARTS[i]-PRE)*FS)/FS,round((BARS[i][-1].stop+TAIL[i])*FS)/FS)
def duration(i):
    a,b=limits(i);return b-a
def stamp(i,tick):
    return seconds(i,tick)+PRE
def mmss(t,fine=False):
    # Round tenths for score, truncate seconds for video chapter jumps.
    n=round(t*10) if fine else int(t+.00001)*10
    return f'{n//600:02d}:{n//10%60:02d}'+(f'.{n%10}' if fine else '')
def barlabel(b):
    return f'{b.num}/{b.den}'
def timemap(i):
    return [(b.number, b.bpm,barlabel(b)) for k,b in enumerate(BARS[i]) if not k or (b.bpm,b.num,b.den)!=(BARS[i][k-1].bpm,BARS[i][k-1].num,BARS[i][k-1].den)]
def pitchnames(i):
    base=['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']
    if i in (2,3,4,5,7): base[10]='Bb'
    if i in (3,5,7):base[3]='Eb'
    if i in (5,7):base[8]='Ab'
    return base
def pitch(i,midi,symbols=True):
    n=pitchnames(i)[midi%12]
    if symbols:n=n.replace('b','♭').replace('#','♯')
    return n+str(midi//12-1)
def triplets(i):
    """Quarter beats subdivided in three, indexed by absolute tick."""
    return {e.tick//24*24 for e in load(i) if e.tick%3}
def technique(h,nxt=None):
    if h.effect=='slide':return ('↗' if nxt.midi>h.midi else '↘',f'滑到 {nxt.fret} 品')
    if h.effect=='legato':return ('H',f'击到 {nxt.fret} 品') if nxt.midi>h.midi else ('P',('勾到空弦' if not nxt.fret else f'勾到 {nxt.fret} 品'))
    return {'down':('↘','向下滑出'),'up':('↗','向上滑出'),'scoop':('↗','向上滑入'),'':('','')}[h.effect]
def qlen(t):
    a,b=divmod(t,24)
    return (str(a) if a else '')+('' if not b else (' ' if a else '')+str(Fraction(b,24)))
def notevalue(t):
    return {3:'三十二分',6:'十六分',8:'八分三连音',9:'附点十六分',12:'八分',18:'附点八分',24:'四分',36:'附点四分',48:'二分',72:'附点二分',96:'全音符'}.get(t,qlen(t)+' 拍')

# Named rehearsal points. Markers are the written downbeats, including any rests.
CUES=[{},{
    13:'贝斯进入',21:'切分节奏',37:'跨弦分解',53:'八度跳进',61:'长音滑出',78:'低音过门',
    101:'分句重入',109:'连续八分音符',117:'延音变化',142:'滑入再现',158:'高音回应',177:'收尾'},
    {5:'贝斯进入',21:'动机移位',29:'连续八分音符',37:'低音与高音回应',45:'转入 6/8',59:'三拍分组',75:'三音动机',83:'低把位乐句',
    99:'跨弦乐句',115:'回到 4/4',140:'弱起与滑音',177:'空弦收尾'},
    {5:'贝斯进入',29:'附点与延音',37:'乐句再现',61:'低音过门',69:'速度转为 130',85:'低音重复句',
    93:'三连音转十六分',101:'速度回到 65',109:'高把位滑音',117:'转入 6/4'},
    {9:'贝斯进入',17:'滑音重复句',25:'击勾弦乐句',37:'短句与休止',45:'跨弦过门',53:'半音上行',56:'低音再现',
    73:'滑音与弱起',79:'八度换把',87:'切分与连打',95:'空弦延音'},
    {4:'弱起进入',5:'五音动机',13:'断奏变化',21:'连续十六分音符',29:'短句与休止',35:'切分过门',
    37:'动机再现',45:'延音与休止',52:'弱起再现',69:'低音收束',85:'末尾延音'},
    {13:'贝斯进入',21:'低把位滑出',29:'动机再现',37:'勾弦与滑音',45:'切分乐句',53:'断句过门',61:'低音延长',
    93:'低音重入',101:'主句再现',109:'切分变化',117:'勾弦与滑音',125:'切分再现',133:'连续十六分音符',141:'末尾延音'},
    {26:'贝斯进入',34:'整小节长音',42:'附点节奏',50:'短音与勾弦',58:'勾弦移位',66:'长音与间奏',82:'四分音符推进',
    98:'八分音符推进',106:'低音长句',114:'八度变化',134:'附点再现',138:'高音区短句',146:'切分变化',162:'连续十六分音符',170:'长音收尾'}
]
def chapters(i):
    return [(0.,1,'预备')]+[(stamp(i,BARS[i][b-1].tick),b,n) for b,n in CUES[i].items()]
