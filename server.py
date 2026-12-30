"""Small same-origin audio import for this private workspace."""
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.parse

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "work"
INBOX = STATE / "inbox"
INBOX.mkdir(exist_ok=True, parents=True)
LOCK = threading.RLock()
LIMIT = 1024**3
PORT = 3000

def write_json(path,obj):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False),encoding='utf-8')
    tmp.replace(path)

def read_json(path,dflt=None):
    try: return json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError): return dflt

def probe(path):
    proc = subprocess.run(['ffprobe','-loglevel','error','-protocol_whitelist','file,pipe',
        '-format_whitelist','mp3,flac,wav,mov,mp4,m4a,3gp,3g2,mj2,aac,ogg,aiff',
        '-select_streams','a:0','-show_entries','format=duration:stream=codec_name,channels,sample_rate',
        '-of','json',str(path)],timeout=30,capture_output=True)
    try:
        metadata=json.loads(proc.stdout)
        duration=float(metadata['format']['duration'])
        if not 0.25<duration<14400: return
        return dict(duration=duration,**metadata['streams'][0])
    except (ValueError,KeyError,IndexError): return

TASK=None

def active_job():
    key=read_json(STATE/'job.json',{}).get('key')
    if not key:return
    f=STATE/'jobs'/key/'progress.json'
    job=read_json(f)
    if not job:return
    job.pop('structure',None)
    if job.get('state') in ('running','queued') and (not TASK or (key==TASK[0] and TASK[1].poll() is not None)):
        job.update(state='error',phase='工作区曾中断，可用现有录音重新生成。')
    return job

class API(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args):
        pass
    def send(self,obj,code=200,mime='application/json; charset=utf-8'):
        data=obj if isinstance(obj,bytes) else json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)
    def fail(self,s='请求无效，请重试。',code=400): return self.send({'error':s},code)
    def stream(self,file,kind,download=False,head=False):
        if not file.is_file():return self.fail('文件尚未生成。',404)
        n=file.stat().st_size
        start,stop=0,n-1
        rng=self.headers.get('Range')
        if rng:
            m=re.fullmatch('bytes=([0-9]*)-([0-9]*)',rng)
            if not m or not any(m.groups()):return self.fail('范围无效。',416)
            if m[1]:
                start=int(m[1])
                if m[2]:stop=min(stop,int(m[2]))
            else:start=max(0,n-int(m[2]))
            if start>stop:return self.fail('范围无效。',416)
        self.send_response(206 if rng else 200)
        self.send_header('Content-Type',kind)
        self.send_header('Accept-Ranges','bytes')
        self.send_header('Content-Length',str(stop-start+1))
        if rng:self.send_header('Content-Range',f'bytes {start}-{stop}/{n}')
        self.send_header('Cache-Control','private, no-cache')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        if download:self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+urllib.parse.quote(file.name))
        self.end_headers()
        if head:return
        with file.open('rb') as f:
            f.seek(start)
            left=stop-start+1
            while left>0:
                data=f.read(min(512*1024,left))
                if not data:break
                try:self.wfile.write(data)
                except (BrokenPipeError,ConnectionResetError):break
                left-=len(data)
    def do_HEAD(self):
        self.do_GET(head=True)
    def do_GET(self,head=False):
        req=urllib.parse.urlsplit(self.path)
        path=req.path
        if path=='/':
            job=active_job() or {}
            if job.get('edition')==2 and job.get('state')=='ready' and 'manage' not in urllib.parse.parse_qs(req.query):
                view=ROOT/'outputs'/job['key']/'practice.html'
                if view.is_file():return self.send(view.read_bytes(),mime='text/html; charset=utf-8')
            return self.send((ROOT/'index.html').read_bytes(),mime='text/html; charset=utf-8')
        if path=='/api/status':
            files=[read_json(p) for p in sorted(INBOX.glob('*/info.json'),key=lambda p:p.stat().st_mtime)]
            job=active_job()
            return self.send({'files':[x for x in files if x],'job':job})
        if path=='/sample.mp4':
            return self.stream(ROOT/'work/test/preview.mp4','video/mp4',head=head)
        if path=='/api/structure':
            job=active_job()
            if not job:return self.fail('请先导入音频。')
            return self.send(read_json(STATE/'jobs'/job['key']/'structure.json',{}))
        raw=re.fullmatch(r'/source/([0-9a-f]{32})',path)
        if raw:
            info=read_json(INBOX/raw[1]/'info.json')
            if not info:return self.fail('无法读取音频。',404)
            ext=info['ext']
            typ={'.mp3':'audio/mpeg','.wav':'audio/wav','.flac':'audio/flac','.m4a':'audio/mp4','.ogg':'audio/ogg','.aac':'audio/aac','.aiff':'audio/aiff','.aif':'audio/aiff','.mp4':'video/mp4'}
            return self.stream(INBOX/raw[1]/('audio'+ext),typ[ext],head=head)
        m=re.fullmatch(r'/result/([0-9a-f]{24})/(?:([1-7])\.(mp4|csv|pdf|gp5|mid|musicxml)|(all\.zip|book\.pdf|scores\.zip))',path)
        if m:
            job=read_json(STATE/'jobs'/m[1]/'progress.json',{})
            out=ROOT/'outputs'/m[1]
            if m[4]:
                k={'all.zip':'bundle','book.pdf':'book','scores.zip':'scores'}[m[4]]
                if job.get(k):
                    pdf=k=='book'
                    return self.stream(out/job[k], 'application/pdf' if pdf else 'application/zip',not pdf,head)
            if m[2]:
                row=next((r for r in job.get('results',[]) if r.get('index')==int(m[2])),None)
                if row:
                    file=out/row['filename']
                    mime={'mp4':'video/mp4','csv':'text/csv; charset=utf-8','pdf':'application/pdf',
                          'mid':'audio/midi','gp5':'application/octet-stream',
                          'musicxml':'application/vnd.recordare.musicxml+xml'}[m[3]]
                    attachment=m[3] not in ('pdf','mp4') or 'download' in req.query
                    return self.stream(file.with_suffix('.'+m[3]),mime,attachment,head)
        return self.fail('没有该页面。',404)
    def start(self,raw):
        global TASK
        try:
            req=json.loads(raw)
            if not isinstance(req,dict):return self.fail()
            ids=req.get('files')
            if not isinstance(ids,list) or not 1<=len(ids)<=20:return self.fail('请选择要处理的录音。')
            for uid in ids:
                if not re.fullmatch('[0-9a-f]{32}',uid) or not (INBOX/uid/'info.json').exists():return self.fail('音频条目不存在。')
            cfg={'files':ids}
            for opt,values in [('mode',['auto','mix','stem','left','right','mix_left','mix_right']),('tuning',['auto','EADG','DADG','BEADG']),('join',['auto','raw','concat'])]:
                if req.get(opt,'auto') not in values:return self.fail()
                cfg[opt]=req.get(opt,'auto')
            if req.get('cuts'):
                cuts=list(map(float,req['cuts']))
                if len(cuts)!=6 or any(not .3<t<14400 for t in cuts) or any(a+.5>b for a,b in zip(cuts,cuts[1:])):
                    return self.fail('请按从小到大的顺序填写六个分界。')
                cfg['cuts']=cuts
        except (ValueError,TypeError,KeyError,OverflowError):return self.fail()
        active=active_job()
        if active and active.get('state') in ('running','queued'):
            if active.get('inputs')==ids:return self.send({'key':active['key']})
            return self.fail('正在导出上一份录音，完成后可再开始。',409)
        if shutil.disk_usage(STATE).free<820*1024**2:return self.fail('剩余空间不足。')
        key=secrets.token_hex(12)
        folder=STATE/'jobs'/key
        folder.mkdir(mode=0o700,parents=True)
        write_json(folder/'request.json',cfg)
        write_json(folder/'progress.json',{'key':key,'state':'queued','phase':'准备分析','percent':0,'inputs':ids,'results':[]})
        with (folder/'log.txt').open('ab') as log:
            process=subprocess.Popen([str(ROOT/'runpy'),'production.py',key],cwd=ROOT,stdin=subprocess.DEVNULL,
                                     stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        TASK=(key,process)
        write_json(STATE/'job.json',{'key':key})
        return self.send({'key':key})
    def do_POST(self):
        if self.headers.get('X-Tab-Import')!='1' or self.headers.get('Sec-Fetch-Site','same-origin') not in ('same-origin','none'):
            return self.fail('请从导入页打开。',403)
        try: n=int(self.headers.get('Content-Length','0'))
        except ValueError: return self.fail()
        if not 0<n<=2*1024**2: return self.fail('请重新选择文件。',413)
        data=self.rfile.read(n)
        if len(data)!=n: return self.fail('数据不完整。')
        with LOCK:
            if self.path=='/api/start':return self.start(data)
            if self.path=='/api/import':
                try:
                    spec=json.loads(data)
                    name=str(spec['name'])[:180]
                    size=int(spec['size'])
                    ext=Path(name).suffix.lower()
                except (ValueError,TypeError,KeyError): return self.fail()
                if ext not in ['.mp3','.m4a','.aac','.wav','.flac','.ogg','.aif','.aiff','.mp4']: return self.fail('请选 MP3、M4A、WAV 或 FLAC 等音频文件。')
                if not 0<size<=LIMIT or size+1024**3>shutil.disk_usage(STATE).free: return self.fail('文件太大，请分段导入。')
                key=secrets.token_hex(16)
                p=INBOX/key
                p.mkdir(mode=0o700)
                write_json(p/'request.json',{'id':key,'name':name,'size':size,'ext':ext})
                (p/'data.part').touch(mode=0o600)
                return self.send({'id':key})
            m=re.fullmatch('/api/import/([0-9a-f]{32})/([0-9]{1,12})',self.path)
            if not m: return self.fail()
            dest=INBOX/m[1]
            request=read_json(dest/'request.json')
            if not request: return self.fail('上传已过期，请重新选择文件。')
            if (dest/'info.json').exists(): return self.send(read_json(dest/'info.json'))
            part=dest/'data.part'
            if not part.is_file(): return self.fail('音频无法读取。')
            offset=int(m[2])
            if offset!=part.stat().st_size: return self.send({'offset':part.stat().st_size})
            if n+offset>request['size']: return self.fail()
            with part.open('ab') as stream: stream.write(data)
            if offset+n<request['size']: return self.send({'offset':offset+n})
            try: status=probe(part)
            except subprocess.TimeoutExpired: status=None
            if not status: return self.fail('未识别到音频，请选原始的 MP3 或 WAV 文件。')
            part.rename(dest/('audio'+request['ext']))
            info={**request,**status,'offset':offset+n,'received':int(time.time())}
            write_json(dest/'info.json',info)
            return self.send(info)

if __name__=='__main__':
    server=ThreadingHTTPServer(('0.0.0.0',PORT),API)
    server.serve_forever()
