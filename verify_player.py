"""Exercise local and same-origin rehearsal players against every finished video."""
import json, sys, threading, tempfile, zipfile
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urljoin
from playwright.sync_api import sync_playwright
import server
R=Path(__file__).resolve().parent
WORK=R/'work/score2'
KEY=json.loads((WORK/'publication.json').read_text())['key']
STAGED=R/'outputs'/KEY
PUBLISHED=json.loads((R/'work/jobs'/KEY/'progress.json').read_text())
def verify_routes(root):
    inputs=['all.zip','scores.zip','book.pdf']+[f'{i}.{t}' for i in range(1,8) for t in ['mp4','gp5','mid','musicxml','csv','pdf']]
    for path in inputs:
        name={'all.zip':'Bass-Set.zip','scores.zip':'Bass-Scores.zip','book.pdf':'Bass-Collection.pdf'}.get(path)
        if not name:name=PUBLISHED['results'][int(path[0])-1]['stem']+path[1:]
        file=STAGED/name
        addr=urljoin(root,f'/result/{KEY}/{path}')
        with urlopen(Request(addr,method='HEAD')) as u:
            assert u.status==200 and int(u.headers['Content-Length'])==file.stat().st_size
        with urlopen(Request(addr,headers={'Range':'bytes=17-4096'})) as u:
            assert u.status==206
            with file.open('rb') as f:
                f.seek(17);assert u.read()==f.read(4080)
    print('Validated',len(inputs),'assets with byte ranges at',root)
def verify_ui(url):
    with sync_playwright() as pw:
        chrome=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True)
        p=chrome.new_page(viewport={'width':1450,'height':1070})
        def wait_ui(condition):
            p.evaluate("()=>new Promise((resolve,reject)=>{const deadline=performance.now()+9000;function check(){if("+condition+")resolve(true);else if(performance.now()>deadline)reject(Error('Media not ready'));else requestAnimationFrame(check)}check()})")
        errs=[]
        p.on('pageerror',lambda er:errs.append(str(er)))
        p.goto(url)
        p.set_default_timeout(12000)
        print('Page',url,'loaded')
        print('Codec support',p.locator('video').evaluate('(v)=>v.canPlayType(\'video/mp4; codecs="avc1.640028, mp4a.40.2"\')'))
        assert p.locator('.track').count()==7
        for idx,row in enumerate(PUBLISHED['results']):
            p.locator('.track').nth(idx).click()
            wait_ui('document.querySelector("#player").readyState>=1')
            video=p.locator('video')
            def get(k):return video.evaluate('e=>e.'+k)
            assert abs(get('duration')-row['check']['seconds'])<.08
            assert get('videoWidth')==1920 and get('videoHeight')==1080
            assert not get('controls')
            if idx==0:
                p.locator('#toggle').click()
                wait_ui('player.currentTime>.08')
                p.locator('#toggle').click()
                assert get('paused')
                p.locator('#mute').click();assert get('muted')
                p.locator('#mute').click();assert not get('muted')
                p.locator('#a').click();assert p.evaluate('A!==null')
                p.evaluate('player.currentTime+=1')
                wait_ui('!player.seeking')
                p.locator('#b').click()
                assert p.evaluate('Math.abs(B-A-1)<.1')
                wait_ui('!player.seeking && player.currentTime<A+.65')
                video.evaluate('e=>e.pause()')
                p.locator('#clear').click()
                p.locator('#full').click()
                wait_ui('document.fullscreenElement===document.getElementById("screen")')
                p.locator('#full').click()
                wait_ui('document.fullscreenElement===null')
            if idx==6:p.locator('.track').last.scroll_into_view_if_needed()
            assert p.locator('#files a').count()==6
            p.locator('button[data-rate="0.75"]').click()
            p.locator('#goto').click()
            wait_ui('!document.getElementById("player").seeking && document.getElementById("player").readyState>=2')
            video.evaluate('e=>e.pause()')
            assert abs(get('currentTime')-row['bars'][row['first']-2])<.55
            assert get('playbackRate')==.75
            p.locator('#parts').select_option(index=2)
            wait_ui('!document.getElementById("player").seeking')
            video.evaluate('e=>e.pause()')
            assert abs(get('currentTime')-row['sections'][2][0])<.65
            p.locator('#bar').fill(str(row['first']))
            p.locator('#four').click()
            wait_ui('!document.getElementById("player").seeking')
            assert p.evaluate('A')==row['bars'][row['first']-1]
            assert p.evaluate('B')==row['bars'][row['first']+3]
            if idx==0:
                p.evaluate('player.currentTime=B-.045')
                wait_ui('player.currentTime<A+0.7 && !player.seeking')
            video.evaluate('e=>e.pause()')
            p.locator('#clear').click()
            assert p.evaluate('A===null && B===null')
            if idx==2:
                p.locator('#bar').fill('93');p.locator('#jump').click()
                wait_ui('!player.seeking && player.readyState>=2')
                video.evaluate('e=>e.pause()')
                p.screenshot(path=str(WORK/'previews'/'practice-desktop.png'),full_page=True)
            print(idx+1,'video and navigation OK')
        assert not errs,errs
        p.set_viewport_size({'width':390,'height':850})
        p.locator('.track').last.scroll_into_view_if_needed()
        p.screenshot(path=str(WORK/'previews'/'practice-mobile.png'),full_page=True)
        print('Widths',p.evaluate('[innerWidth,document.body.scrollWidth]'))
        assert p.evaluate('document.body.scrollWidth<=innerWidth+1')
        chrome.close()
if __name__=='__main__':
    if '--deployed' in sys.argv:
        verify_routes('http://127.0.0.1:3000/')
        if '--ui' in sys.argv:verify_ui('http://127.0.0.1:3000/')
    else:
        server.active_job=lambda:PUBLISHED.copy()
        test=server.ThreadingHTTPServer(('127.0.0.1',0),server.API)
        address='http://127.0.0.1:%d/'%test.server_port
        threading.Thread(target=test.serve_forever,daemon=True).start()
        verify_routes(address)
        if '--local' not in sys.argv:verify_ui(address)
        with tempfile.TemporaryDirectory(dir=WORK) as tmp:
            with zipfile.ZipFile(R/'output/Bass-Set.zip') as z:z.extractall(tmp)
            # Test just the extracted assets over a local static file server.
            class Static(server.API):
                def do_GET(self,head=False):
                    resource=(Path(tmp)/self.path.lstrip('/')).resolve()
                    assert resource.is_relative_to(Path(tmp))
                    if resource.suffix=='.html':return self.send(resource.read_bytes(),mime='text/html; charset=utf-8')
                    return self.stream(resource,'video/mp4',head=head)
            local=server.ThreadingHTTPServer(('127.0.0.1',0),Static)
            threading.Thread(target=local.serve_forever,daemon=True).start()
            verify_ui('http://127.0.0.1:%d/Play-Bass.html'%local.server_port)
            local.shutdown()
        test.shutdown()
