"""Package the independently checked videos and matching scores for the rehearsal set."""
from __future__ import annotations
import os, sys, re, json, secrets, hashlib, zipfile, shutil, math
from pathlib import Path
from collections import Counter
from studio import JOB, NAMES, PLAN, R, WORK, STARTS
from edition import (SHORT, CUES, STEMS, ROOT, BARS, PRE, load, mmss, stamp,
                     duration, limits, chapters, timemap, barlabel)
from songbook import time_sig,mark_position

ALL=ROOT/'Bass-Set.zip'
SCORES=ROOT/'Bass-Scores.zip'
BOOK=ROOT/'pdf'/'Bass-Collection.pdf'
TYPES={'pdf':'pdf','gp5':'gp5','mid':'midi','musicxml':'musicxml','csv':'csv','mp4':'videos'}
def asset(i,ext):
    return ROOT/TYPES[ext]/(STEMS[i]+'.'+ext)
def guide(full):
    lines=['THERE THERE   /   七首排练曲 · 四弦贝斯跟弹谱','',
           '打开 pdf/Bass-Collection.pdf 查看完整曲谱。目录可点击，侧栏书签按乐句标出视频时间。每首也有单独的 A4 分谱。']
    if full:
        lines+=['完整解压后，用浏览器打开 Play-Bass.html。可选曲、慢放、跳到指定小节、循环练习。离线可用。','也可以直接打开 videos 文件夹中的七个 MP4，支持章节的播放器可按段跳转。']
    lines+=['','曲序与首次进入','']
    for i in range(1,8):
        n=load(i)[0]
        lines.append(f'{i:02d}  {SHORT[i]}   {mmss(stamp(i,n.tick),True)}   {mark_position(n)}   {n.string} 弦 '+('空弦' if n.fret==0 else f'{n.fret} 品'))
    lines+=['','看谱','',
            '从低到高调成 E1、A1、D2、G2。最下方是第 4 弦，0 为空弦。E1 至 B1 均用第 4 弦，其他音根据前后衔接安排。',
            '上方五线谱用低音谱号加下方 8，实音低于谱面一个八度。下方四线谱直接标品位。视频和逐音表均写实音。',
            '绿色实心点表示当前按弦位置，青色空心圈提示下一音。长横线表示延音，箭头表示滑音。H 是击弦，P 是勾弦。',
            '括号中的品位为前一音的延续。休止符上方的整数表示需要空出的小节数。各首的预备拍和前奏均计入小节编号。',
            '时间从分曲视频开头算起。谱上的分秒标记定位到该小节开头，目录中的首音时间定位到实际弹奏入口。',
            '《Stripped》第 45 小节转 6/8，第 115 小节回到 4/4。四分音符速度仍为 118，6/8 按 3+3 数。',
            '《Green》第 69 小节从 65 转为 130，第 101 小节回到 65，第 117 小节转 6/4。第 93–95 小节注意三连音和十六分的转换。',
            '《两只老虎》第 53 小节有附点十六分节奏。《The Cry》第 4 小节最后一个八分音符弱起。',
            '谱面按原录音的节拍量化，主要细分到十六分，保留三连音、附点和特殊细分。原录音保留演奏时的松紧和尾音。','',
            '编辑与导入','',
            'gp5 文件可用于 Guitar Pro 等制谱软件，含建议弦品、连音、滑音和变速。因旧版字符编码限制，两首中文曲名在 GP5 内用拼音。',
            'musicxml 文件为 MusicXML 4.0 四弦贝斯谱。若软件按五线谱显示，可切换到 TAB 谱表并选用 E A D G 四弦调弦。',
            'midi 文件是实音音高的单音贝斯轨，包含速度、拍号和分段标记。MIDI 不保存弦品和滑音轨迹，指法请看 GP5 或 PDF。',
            '可编辑文件从第 1 小节第 1 拍开始。若与分曲视频一起导入工程，请把谱的第 1 拍对齐视频 0.120 秒。导入 MIDI 时保留速度图。',
            'csv 为 UTF-8 逐音表，弦号从最高弦开始，拍位从 1 起算。四分音符为时值单位，起止秒数直接对应视频。','',
            '校订说明','',
            '按提供的录音整理主要单音贝斯声部。弦品和奏法是演奏建议，同音可替换到其他把位。',
            '《Stripped》第 37–44 小节有低音延响。《balahood》第 53–60 小节的弱音、《TELL 1025》第 114–137 小节的重叠八度和第 162–165 小节的密集重复音建议慢放核对。']
    return ('\r\n'.join(lines)+'\r\n').encode('utf-8-sig')

def write_zip(full=False):
    dest=ALL if full else SCORES
    items=[BOOK]+[asset(i,ext) for ext in TYPES if full or ext!='mp4' for i in range(1,8)]
    pending=dest.with_suffix('.tmp')
    with zipfile.ZipFile(pending,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        z.writestr('Readme-使用说明.txt',guide(full))
        if full:z.write(ROOT/'Play-Bass.html','Play-Bass.html')
        for p in items:
            assert p.is_file() and p.stat().st_size>100
            z.write(p,p.relative_to(ROOT).as_posix(),compress_type=zipfile.ZIP_STORED if p.suffix=='.mp4' else zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(pending) as z:
        assert z.testzip() is None
        assert len(z.namelist())==len(items)+1+int(full)
        for p in items:assert z.getinfo(p.relative_to(ROOT).as_posix()).file_size==p.stat().st_size
    pending.replace(dest)
    print(dest.name,dest.stat().st_size,'bytes',len(items)+1+int(full),'files')
def metadata(i,check=True):
    h=load(i)
    d=WORK/f'results/{i:02d}'
    if check:
        info=json.loads((d/'check.json').read_text())
        assert info['events_sha256']==hashlib.sha256((d/'events.json').read_bytes()).hexdigest()
        assert info['sha256']==hashlib.sha256(asset(i,'mp4').read_bytes()).hexdigest()
        assert info['attacks']==len(h) and abs(info['seconds']-duration(i))<.041
    else:info={'seconds':math.ceil(duration(i)*25)/25}
    b=BARS[i][0]
    bpm,meters=time_sig(i)
    return dict(index=i,title=NAMES[i],short=SHORT[i],stem=STEMS[i],filename=STEMS[i]+'.mp4',
                position=limits(i)[0],seconds=duration(i),lead=0,notes=len(h),tuning='EADG',
                grid=dict(bpm=b.bpm,first=PRE,meter=b.num,confidence=1,accent=1),speed=bpm,meters=meters,
                warning=0,check=info,entry=round(stamp(i,h[0].tick),5),first=h[0].bar,
                bars=[round(stamp(i,x.tick),6) for x in BARS[i]]+[round(BARS[i][-1].stop-STARTS[i]+PRE,6)],
                sections=[[round(t,5),b,title] for t,b,title in chapters(i)])

def page(rows,prefix=''):
    keys=['index','short','speed','meters','stem','first','entry','bars','sections']
    tracks=[dict({k:r[k] for k in keys},seconds=r['check']['seconds']) for r in rows]
    data=json.dumps(dict(tracks=tracks,prefix=prefix),ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    page=(R/'practice.html').read_text()
    assert page.count('/*SET_DATA*/null')==1
    return page.replace('/*SET_DATA*/null',data)
def savejson(path,x):
    tmp=path.with_suffix('.new')
    tmp.write_text(json.dumps(x,ensure_ascii=False),encoding='utf-8')
    tmp.replace(path)
def stage(rows):
    # Keep the original automated edition and its links intact.
    newkey=WORK/'publication.json'
    if not newkey.exists():savejson(newkey,{'key':secrets.token_hex(12)})
    key=json.loads(newkey.read_text())['key']
    assert re.fullmatch('[0-9a-f]{24}',key) and key!=JOB.name
    dst=R/'outputs'/key
    info=JOB.parent/key
    for folder in [dst,info]:folder.mkdir(exist_ok=True,parents=True,mode=0o700)
    for src in [BOOK,ALL,SCORES]+[asset(i,ext) for i in range(1,8) for ext in TYPES]:
        target=dst/src.name
        if not target.exists() or not src.samefile(target):
            temp=dst/(src.name+'.partial')
            if temp.exists():temp.unlink()
            os.link(src,temp);temp.replace(target)
    (dst/'practice.html').write_text(page(rows,'/result/'+key+'/'))
    orig=json.loads((JOB/'request.json').read_text())
    struct=json.loads((JOB/'structure.json').read_text())
    struct['cuts']=[0.]+[r['position'] for r in rows[1:]]+[struct['duration']]
    struct['boundaries']=[dict(time=t,verified=True) for t in struct['cuts'][1:-1]]
    struct['uncertain']=False
    savejson(info/'structure.json',struct)
    savejson(info/'request.json',orig)
    data=dict(key=key,state='ready',index=7,phase='跟弹视频与贝斯谱校订版',percent=100,edition=2,results=rows,
              inputs=orig['files'],bundle=ALL.name,book=BOOK.name,scores=SCORES.name,errors=[])
    savejson(info/'progress.json',data)
    print('Staged',key)
    return key
def publish(key):
    path=R/'work/job.json'
    cur=json.loads(path.read_text()).get('key')
    assert cur in (JOB.name,key), 'Another project is now open. Saved the edition separately.'
    savejson(path,{'key':key})
    print('Activated',key)
def pack():
    rows=[metadata(i) for i in range(1,8)]
    (ROOT/'Play-Bass.html').write_text(page(rows))
    write_zip(False);write_zip(True)
    return stage(rows)
if __name__=='__main__':
    if '--activate' in sys.argv:publish(json.loads((WORK/'publication.json').read_text())['key'])
    else:pack()
