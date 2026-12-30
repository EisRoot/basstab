"""Tools to export per-track practice files and verify the complete set."""
from pathlib import Path
import json
import csv
import io
import os
import shutil
import zipfile
from datetime import datetime
from transcribe import nname

def table(title,notes,lead):
    s=io.StringIO(newline='')
    w=csv.writer(s)
    w.writerow(['曲目','视频时间','录音片段秒数','时值（秒）','实音','弦号（1为最高弦）','品位','听辨提示'])
    for n in notes:
        t=round((n.start+lead)*1000)
        timestamp=f'{t//60000:02d}:{(t//1000)%60:02d}.{t%1000:03d}'
        w.writerow([title,timestamp,f'{n.start:.3f}',f'{n.end-n.start:.3f}',nname(n.midi),n.string,n.fret,
                    '待确认' if n.confidence<.49 else ''])
    return s.getvalue().encode('utf-8-sig')

def write_bundle(path,rows,folder,add_notes=False):
    items=[]
    for row in rows:
        target=folder/row['filename']
        assert target.exists() and row['check']['bytes']==target.stat().st_size
        items.append((target,target.name))
        if add_notes:
            tab=target.with_suffix('.csv')
            items.append((tab,'逐音对照/'+tab.name))
    tmp=path.with_suffix('.part')
    if shutil.disk_usage(path.parent).free<sum(p.stat().st_size for p,q in items)+200*1024**2:
        return False
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_STORED,allowZip64=True) as z:
        for p,q in items:z.write(p,arcname=q)
    with zipfile.ZipFile(tmp,'r') as z:
        assert len(z.namelist())==len(items)
        assert z.testzip() is None
    tmp.replace(path)
    return True
