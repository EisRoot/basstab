"""Seven-track bass tab film workflow. Inputs are recordings in this private workspace."""
from __future__ import annotations
from pathlib import Path
import json,sys,time,subprocess,os,shutil,traceback
from server import ROOT,STATE,INBOX,read_json,write_json
from structure import NAMES,SHORT,proposed_splits,audio,measure_grid,Grid,ffinput,FMTS
from transcribe import transcribe,Note
from isolate import isolate
from fingering import assign,validate
from encode import render,verify
from visuals import ScoreView
from pack import write_bundle,table
import numpy as np
import soundfile as sf

def rejoin(sources,dest,raw=False):
    if raw:
        with dest.open('wb') as out:
            for src in sources:
                with src.open('rb') as f:shutil.copyfileobj(f,out,length=2**20)
        return dest
    inputs=[]
    for src in sources:
        inputs+=['-protocol_whitelist','file,pipe','-format_whitelist',FMTS,'-i',str(src)]
    names=''.join(f'[{i}:a:0]' for i in range(len(sources)))
    cmd=['ffmpeg','-v','error','-y','-nostdin',*inputs,'-filter_complex',
         names+f'concat=n={len(sources)}:v=0:a=1[out]','-map','[out]','-ar','44100','-ac','2','-c:a','flac',str(dest)]
    subprocess.run(cmd,check=True)
    return dest

def data_sources(ids):
    paths=[]
    for key in ids:
        info=read_json(INBOX/key/'info.json')
        if not info:raise FileNotFoundError('未找到完整录音。')
        paths.append(INBOX/key/('audio'+info['ext']))
    return paths

def prepare(paths,cfg,workspace):
    if len(paths)==7 and cfg.get('join','auto') not in ('concat','raw'):
        # Seven separate files retain the order selected in the page.
        from server import probe
        parts=[(p,0.,probe(p)['duration']) for p in paths]
        return parts,dict(separate=True,duration=sum(x[-1] for x in parts),uncertain=False)
    if len(paths)>1:
        raw=cfg.get('join')=='raw'
        src=workspace/('combined.mp3' if raw else 'combined.flac')
        rejoin(paths,src,raw)
    else:src=paths[0]
    info=proposed_splits(src)
    if cfg.get('cuts'):
        cuts=[0.,*list(map(float,cfg['cuts'])),info['duration']]
        if len(cuts)!=8 or not all(.5<=(b-a) for a,b in zip(cuts[:-1],cuts[1:])):
            raise ValueError('分界时间必须从小到大且位于音频内。')
        info.update(cuts=cuts,manual=True,uncertain=False)
    cuts=info['cuts']
    return [(src,s,e-s) for s,e in zip(cuts[:-1],cuts[1:])],info

def decode_sequential(spans,separate=False):
    """Decode a continuous master once. No approximate time-seeking into VBR MP3s."""
    if separate:
        for src,_,_ in spans:yield audio(src,44100)
        return
    cmd=ffinput(spans[0][0])+['-ar','44100','-ac','2','-f','f32le','pipe:1']
    proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,bufsize=2**20)
    at=0
    try:
        for idx,(_,start,length) in enumerate(spans):
            target=round((start+length)*44100)
            raw=proc.stdout.read((target-at)*8 if idx+1<len(spans) else -1)
            if len(raw)%8 or not raw:raise ValueError('录音解码中断，请检查音频完整性。')
            samples=np.frombuffer(raw,dtype='<f4').reshape(-1,2)
            at+=len(samples)
            yield samples
            del samples,raw
        if proc.wait():raise ValueError('音频未能完整解码。')
    finally:
        proc.stdout.close()
        if proc.poll() is None:proc.terminate()
        proc.wait()

def human_name(i,title):
    return f'{i:02d} {title} - 贝斯谱.mp4'

class RecordingJob:
    def __init__(self,workspace,out,cfg,paths,names=NAMES,report=None):
        self.work=Path(workspace)
        self.out=Path(out)
        self.cfg=cfg
        self.paths=paths
        self.names=names
        self.work.mkdir(parents=True,exist_ok=True)
        self.out.mkdir(parents=True,exist_ok=True)
        self.statuspath=self.work/'progress.json'
        self.report=report
        self.current={'key':self.work.name,'state':'running','phase':'读取录音','percent':0.,
                    'results':[],'errors':[],'started':int(time.time()),'inputs':cfg.get('files',[])}
        self.last_update=0
        self.save()
    def save(self):
        self.current['updated']=int(time.time())
        write_json(self.statuspath,self.current)
        self.last_update=time.monotonic()
        if self.report:self.report(self.current)
    def update(self,idx,phase,part=0.,force=False):
        if not force and phase==self.current['phase'] and time.monotonic()-self.last_update<1.:return
        progress=((idx-1+part)/7)*99 if idx else 0.
        self.current.update(index=idx,phase=phase,percent=round(progress,2))
        self.save()
    def run(self):
        try:
            spans,info=prepare(self.paths,self.cfg,self.work)
            self.current['structure']=info
            write_json(self.work/'structure.json',info)
            write_json(self.work/'settings.json',self.cfg)
            self.save()
            decoded=decode_sequential(spans,info.get('separate',False))
            for i,(src,pos,length) in enumerate(spans,1):
                samples=next(decoded)
                try:
                    row=self.process(i,src,pos,length,samples)
                    self.current['results'].append(row)
                except Exception as e:
                    traceback.print_exc()
                    self.current['errors'].append({'index':i,'reason':str(e) if type(e) is ValueError else '本曲处理失败，请检查音源及分界。'})
                self.save()
                del samples
            if next(decoded,None) is not None:raise RuntimeError('声道数量有误。')
            if len(self.current['results'])==7:
                self.update(7,'校验并打包',1.,True)
                bundle='THERE THERE - 七首贝斯谱.zip'
                try:
                    if write_bundle(self.out/bundle,self.current['results'],self.out,add_notes=True):
                        self.current['bundle']=bundle
                except Exception:traceback.print_exc()
                self.current.update(state='ready',percent=100.,phase='七首视频已导出')
            else:
                self.current.update(state='partial',phase='部分曲目需要核对音源')
            self.save()
            return self.current
        except Exception as e:
            traceback.print_exc()
            self.current.update(state='error',phase=str(e) if type(e) is ValueError else '无法处理这份录音，请检查文件格式。')
            self.save()
            raise
    def process(self,i,src,pos,length,arr=None):
        self.update(i,'读取声道和节拍',0.,True)
        title=self.names[i-1]
        track=self.work/f'{i:02d}'
        track.mkdir(exist_ok=True)
        options=self.cfg.get('options',{}).get(str(i),{})
        mode=options.get('mode',self.cfg.get('mode','auto'))
        tuning=options.get('tuning',self.cfg.get('tuning','auto'))
        if arr is None:arr=audio(src,44100,pos,length)
        n=len(arr)
        actual=n/44100.
        if actual<.5 or np.max(abs(arr))<1.e-6:raise ValueError('音频片段无声或过短，请核对分界时间。')
        wav=track/'source.wav'
        sf.write(wav,arr,44100,subtype='FLOAT')
        stemfile=track/'bass.flac'
        # Caches are reused only when source, cut points, and decoding settings match.
        stamp=dict(src=str(src),size=src.stat().st_size,mtime=src.stat().st_mtime_ns,pos=float(pos),length=float(length),mode=mode,model=options.get('model','bass'),samples=n)
        loaded=read_json(track/'input.json')==stamp
        if loaded and (track/'grid.json').exists():grid=Grid(**read_json(track/'grid.json'))
        else:
            grid=measure_grid(arr)
            write_json(track/'grid.json',grid.to_dict())
        if options.get('grid'):grid=Grid(**options['grid'])
        self.update(i,'提取贝斯声部',.03,True)
        def prog(x):self.update(i,'提取贝斯声部',.03+.56*x)
        if loaded and stemfile.exists() and (track/'isolation.json').exists():
            bass,_=sf.read(stemfile,dtype='float32')
            channels=read_json(track/'isolation.json')
        else:
            bass,channels=isolate(arr,mode,progress=prog,variant=options.get('model','bass'))
            sf.write(stemfile,bass,44100,subtype='PCM_24')
            write_json(track/'isolation.json',channels)
            write_json(track/'input.json',stamp)
        del arr
        mix='mix' in channels['mode']
        if channels['relative_db']< -44 or channels['rms_db']< -78:
            raise ValueError('没有检测到清楚的贝斯声部，请检查所选声道。')
        self.update(i,'核对起音、音高与休止',.6,True)
        notes,ana=transcribe(bass,grid,mixed=mix,threshold=options.get('threshold',0.),
                            save=track/'evidence.npz' if self.cfg.get('details') else None)
        if options.get('notes'):notes=[Note(**d) for d in options['notes']]
        if not notes or (len(notes)<3 and actual>36 and notes[-1].end-notes[0].start<actual*.05):
            raise ValueError('未找到连贯的贝斯音符，请提供贝斯声道或分轨。')
        tuning=assign(notes,tuning)
        validate(notes,tuning)
        spec=dict(index=i,title=title,start=float(pos),length=actual,grid=grid.to_dict(),tuning=tuning,
                  isolation=channels,analysis=ana,notes=[n.pack() for n in notes])
        write_json(track/'score.json',spec)
        del bass
        sc=ScoreView(i,notes,actual,grid,tuning,title)
        dest=self.out/human_name(i,title)
        dest.with_suffix('.csv').write_bytes(table(title,notes,sc.lead))
        self.update(i,'生成同步指板和谱面',.65,True)
        def drawprog(x):self.update(i,'生成同步指板和谱面',.65+.32*x)
        frames=render(sc,wav,0,dest,track,drawprog)
        self.update(i,'核对视频画面和音轨',.97,True)
        check=verify(dest,sc,wav,0,frames,deep=True)
        write_json(track/'verification.json',check)
        if not self.cfg.get('keep_pcm'):wav.unlink(missing_ok=True)
        row=dict(index=i,title=title,filename=dest.name,position=round(pos,4),seconds=actual,lead=sc.lead,
                 notes=len(notes),tuning=tuning,grid=grid.to_dict(),warning=len(sc.uncertain),check=check)
        if ana.get('coverage',0)<.075 or len(sc.uncertain)>len(notes)*.3:row['review']=True
        return row

def log(status):
    print(f"[{status.get('index',0)}/7] {status['percent']:.1f}% {status['phase']}",flush=True)
if __name__=='__main__':
    import re
    if len(sys.argv)!=2 or not re.fullmatch('[0-9a-f]{24}',sys.argv[1]):raise SystemExit('Missing job identifier')
    key=sys.argv[1]
    workspace=STATE/'jobs'/key
    cfg=read_json(workspace/'request.json')
    paths=data_sources(cfg['files'])
    job=RecordingJob(workspace,ROOT/'outputs'/key,cfg,paths,report=log)
    job.run()
