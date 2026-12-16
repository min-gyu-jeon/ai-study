"""Keep a separately downloadable snapshot of the last passing local check."""
import os
import re
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from automation.autopilot import filename


def location(data, key):
    if not re.fullmatch('[a-f0-9]{32}',key):
        raise ValueError('작업 번호를 확인하세요.')
    return Path(data)/'verified'/(key+'.zip')


def archive(data, key, drafts, report):
    if not drafts or not report.get('ok'):
        raise ValueError('검사를 통과한 초안만 보관할 수 있습니다.')
    path=location(data,key)
    path.parent.mkdir(mode=0o700,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as fp:
        tmp=Path(fp.name)
    try:
        with ZipFile(tmp,'w',compression=ZIP_DEFLATED) as out:
            for item in drafts:
                name=filename(item['target']['file'])
                out.writestr(name,item['draft'])
            out.comment=report['kind'].encode('utf-8')
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def check_kind(data,key):
    if not re.fullmatch('[a-f0-9]{32}',key):
        return None
    path=location(data,key)
    if path.is_file():
        with ZipFile(path) as z:
            return z.comment.decode('utf-8')
    return None
