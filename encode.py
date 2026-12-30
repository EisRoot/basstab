"""Produce AAC/H.264 MP4s. Check presentation timestamps and correlation against the input."""
from __future__ import annotations
import subprocess, json, math
from fractions import Fraction
from pathlib import Path
import numpy as np
from scipy import signal
import av
from visuals import ScoreView,W,H,FPS
from structure import audio, ffinput

def render(view:ScoreView,source:Path,start:float,out:Path,work:Path,progress=None,
           crf=18,preset='veryfast',audio_channels=2,sample_rate=44100):
    out=Path(out)
    tmp=work/'pictures.mp4'
    full=view.duration+view.lead
    total=math.ceil(full*FPS-1.e-6)
    with av.open(str(tmp),'w',format='mp4') as movie:
        video=movie.add_stream('libx264',rate=FPS)
        video.width=W;video.height=H
        video.pix_fmt='yuv420p'
        video.time_base=Fraction(1,FPS)
        video.codec_context.thread_count=2
        video.options={'crf':str(crf),'preset':preset,'g':str(FPS*3),
                       'tune':'stillimage','x264-params':'scenecut=25:aq-mode=1:aq-strength=0.8'}
        for i in range(total):
            # Sample mid-frame. The displayed attack error from the frame grid is at most 20 ms.
            t=(i+.5)/FPS-view.lead
            frame=view.frame(t)
            frame.pts=i
            frame.time_base=Fraction(1,FPS)
            for packet in video.encode(frame):movie.mux(packet)
            if progress and i%max(FPS,total//130)==0:progress(i/total)
        for packet in video.encode():movie.mux(packet)
    dest=work/'muxed.mp4'
    cmd=ffinput(source,start,view.duration)
    # -t applies to the output, so trim by samples in the audio filter before adding visual preroll.
    cmd=cmd[:cmd.index('-t')]
    filters=[f'aresample={sample_rate}',f'atrim=end_sample={round(view.duration*sample_rate)}','asetpts=PTS-STARTPTS']
    if view.lead:filters.append(f'adelay={round(view.lead*sample_rate)}S:all=1')
    filters.append(f'apad=whole_len={round(total*sample_rate/FPS)}')
    cmd+=['-i',str(tmp),'-y','-map','1:v:0','-map','0:a:0','-c:v','copy','-af',','.join(filters),
          '-ac',str(audio_channels),'-c:a','aac','-b:a','224k','-t',f'{total/FPS:.7f}','-movflags','+faststart',
          '-metadata',f'title={view.index:02d} {view.title} | 贝斯跟弹谱',
          '-metadata',f'comment=TAB · {view.tuning} · 低音至高音 · 原音频同步',str(dest)]
    subprocess.run(cmd,check=True)
    out.parent.mkdir(exist_ok=True,parents=True)
    dest.replace(out)
    tmp.unlink(missing_ok=True)
    if progress:progress(1.)
    return total

def verify(path,view:ScoreView,source,start,frames,deep=True):
    raw=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
        'stream=duration,codec_name,codec_type,pix_fmt,width,height,nb_frames,r_frame_rate,channels,sample_rate,start_time:format=duration,size',
        '-of','json',str(path)]))
    v,a=[next(s for s in raw['streams'] if s['codec_type']==k) for k in ['video','audio']]
    expected=frames/FPS
    assert v['codec_name']=='h264' and v['width']==W and v['height']==H and v['pix_fmt']=='yuv420p'
    assert a['codec_name']=='aac' and float(a['start_time'])<.03
    assert int(v['nb_frames'])==frames and abs(float(v['duration'])-expected)<.041
    assert abs(float(a['duration'])-expected)<.06
    # Check the actual AAC waveform in multiple windows. Alignment is measured, not inferred from metadata.
    rate=12000
    n=view.duration
    alignment=[]
    for f in [.05,.48,.9]:
        w=min(6,n*.33)
        offset=max(0.,(n-w)*f)
        original=audio(source,rate,start+offset,w)
        encoded=audio(path,rate,view.lead+offset,w)
        c=int(np.argmax(np.std(original,axis=0)))
        L=min(len(original),len(encoded))
        u=original[:L,c];z=encoded[:L,c]
        if min(u.std(),z.std())<.00008:continue
        corr=signal.correlate(u,z,mode='full',method='fft')/(np.linalg.norm(z)*np.linalg.norm(u)+1e-9)
        lag=np.arange(1-L,L)/rate
        cand=np.flatnonzero(abs(lag)<.25)
        i=int(cand[corr[cand].argmax()])
        alignment.append([round(offset,3),round(float(lag[i])*1000,2),round(float(corr[i]),4)])
    if alignment and (max(abs(a[1]) for a in alignment)>31. or np.median([a[2] for a in alignment])<.7):
        raise RuntimeError('导出音频同步校验未通过 '+repr(alignment))
    if deep:
        subprocess.run(['ffmpeg','-v','error','-xerror','-threads','2','-i',str(path),'-f','null','-'],check=True)
    return dict(seconds=expected,frames=frames,bytes=int(raw['format']['size']),alignment=alignment,
                rate=FPS,size=[W,H],audio=a['codec_name'],video=v['codec_name'])
