"""Check onsets and the highlighted positions in the *decoded* 1080p movies."""
import json
import sys
import av
import numpy as np
from edition import ROOT, WORK, STEMS
from playalong import PlayAlong
from visuals import CURSOR, FPS

def board_column(fret, following):
    high=max(fret,following)
    first=max(1,high-11)
    if fret and fret<first:
        first=max(1,fret-9)
    return 0 if not fret else fret-first+1

def green(frame,x,y,w,h):
    """Count green luma/chroma samples at half resolution on the H.264 4:2:0 grid."""
    x0,y0=(x-w)//2,(y-h)//2
    mask=np.ones((h,w),bool)
    for i,(plane,target) in enumerate(zip(frame.planes,CURSOR)):
        pixels=np.frombuffer(plane,np.uint8).reshape(plane.height,plane.line_size)
        step=2 if not i else 1
        piece=pixels[step*y0:step*(y0+h):step,step*x0:step*(x0+w):step]
        mask&=np.abs(piece.astype(np.int16)-target)<22
    return int(mask.sum())

def check(i):
    view=PlayAlong(i)
    points={}
    maxerr=0
    low=0
    for k,n in enumerate(view.notes):
        if n.midi<=35:
            assert n.string==4
            low+=1
        idx=round(n.start*FPS)
        while (idx+.5)/FPS<n.start:idx+=1
        while idx>0 and (idx-.5)/FPS>=n.start:idx-=1
        error=abs(idx/FPS-n.start)
        maxerr=max(maxerr,error)
        assert error<=.020001,(i,k,n,error)
        row,active,nxt,*_=view.get_state((idx+.5)/FPS)
        r=view.rows[row]
        assert active==k and r.left<=k<r.right,(k,n,idx,row,active)
        assert idx not in points
        tab=(r.x(n.start),view.ys(True)[n.string-1])
        col=board_column(n.fret,view.notes[nxt].fret if nxt>=0 else 0)
        board=(round(512+914*(col+.5)/13),round(878+(n.string-1)*116/3))
        points[idx]=k,tab,board
    min_board=min_tab=9999
    verified=0
    with av.open(str(ROOT/'videos'/(STEMS[i]+'.mp4'))) as movie:
        stream=movie.streams.video[0]
        stream.codec_context.thread_count=2
        frames=stream.frames
        for j,f in enumerate(movie.decode(stream)):
            assert f.pts*stream.time_base*FPS==j
            if j not in points:continue
            k,tab,board=points[j]
            p=green(f,*tab,19,23)
            q=green(f,*board,11,11)
            assert p>145 and q>72,(i,j,k,view.notes[k],tab,board,p,q)
            min_board=min(min_board,q)
            min_tab=min(min_tab,p)
            verified+=1
        assert j+1==frames and verified==len(points)
    stats=dict(index=i,frames=frames,checked=verified,low_on_IV=low,max_frame_offset_ms=round(maxerr*1000,4),
               min_fret_samples=min_tab,min_board_samples=min_board)
    print(stats,flush=True)
    (WORK/f'results/{i:02d}/framecheck.json').write_text(json.dumps(stats))
    return stats
if __name__=='__main__':
    rows=[check(i) for i in (list(map(int,sys.argv[1:])) or range(1,8))]
    print('Total',sum(d['frames'] for d in rows),'frames,',sum(d['checked'] for d in rows),'onsets.')
