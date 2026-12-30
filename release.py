"""Render and check the concert-pitch edition, retaining the user's stereo PGM."""
from __future__ import annotations
import sys, time, hashlib, json, math, subprocess
import soundfile as sf
from studio import sound, FS
from edition import BARS, ROOT, WORK, STEMS, chapters, limits, PRE, SHORT
from playalong import PlayAlong
from encode import render, verify, FPS

def add_markers(path,out,folder,index,seconds):
    points=chapters(index)
    info=[';FFMETADATA1']
    for pos,(t,num,n) in enumerate(points):
        stop=points[pos+1][0] if pos+1<len(points) else seconds
        info+=['[CHAPTER]','TIMEBASE=1/1000',f'START={int(t*1000)}',f'END={int(stop*1000)}',f'title={num:03d}  {n}']
    f=folder/'chapters.txt'
    f.write_text('\n'.join(info)+'\n')
    subprocess.run(['ffmpeg','-loglevel','error','-nostdin','-y','-i',str(path),'-f','ffmetadata','-i',str(f),'-map','0:v:0','-map','0:a:0','-map_metadata','0','-map_chapters','1','-movflags','faststart','-c','copy',str(out)],check=True)
    raw=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_chapters','-of','json',str(out)]))
    assert len(raw['chapters'])==len(points)
    for (t,b,n),marker in zip(points,raw['chapters']):
        assert abs(float(marker['start_time'])-t)<.003 and marker['tags']['title'].endswith(n)

def render_one(i):
    begun=time.monotonic();view=PlayAlong(i); folder=WORK/f'results/{i:02d}'
    a,b=limits(i)
    source=folder/'master.wav';temp=folder/'base.mp4';pending=folder/'checking.mp4'
    out=ROOT/'videos'/(STEMS[i]+'.mp4')
    out.parent.mkdir(parents=True,exist_ok=True)
    x=sound(a,b,mode='stereo')
    assert len(x)==round((b-a)*FS)
    sf.write(source,x,FS,subtype='FLOAT')
    print('Begin',i,SHORT[i],round(view.duration,3),len(view.notes),'attacks',len(view.rows),'rows',flush=True)
    prev=-1
    def progress(f):
        nonlocal prev
        step=int(f*10)
        if step>prev:
            print(i,step*10,'%',round(time.monotonic()-begun,1),'s',flush=True);prev=step
    frames=render(view,source,0.,temp,folder,progress,crf=17,preset='veryfast',sample_rate=48000)
    add_markers(temp,pending,folder,i,frames/FPS)
    result=verify(pending,view,source,0.,frames,deep=True)
    result.update(dict(chapters=len(chapters(i)),source=[a,b],attacks=len(view.notes),bars=len(BARS[i]),rows=len(view.rows),
                       sha256=hashlib.sha256(pending.read_bytes()).hexdigest(),
                       events_sha256=hashlib.sha256((folder/'events.json').read_bytes()).hexdigest()))
    assert len(result['alignment'])>=2
    pending.replace(out)
    (folder/'check.json').write_text(json.dumps(result,indent=1,ensure_ascii=False))
    print('Ready',i,round(time.monotonic()-begun,2),result,flush=True)
    source.unlink(missing_ok=True);temp.unlink(missing_ok=True)

if __name__=='__main__':
    for i in (list(map(int,sys.argv[1:])) or range(1,8)):
        render_one(i)
