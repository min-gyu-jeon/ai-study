"""HTTP endpoints for the team office. The work itself lives in automation.crew."""
import asyncio
import json
import threading
import time
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from automation import crew, replies

router = APIRouter(prefix='/office')


class Order(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    project: str = ''
    to: str = 'leader'
    local: bool = False
    mode: Literal['auto', 'chat', 'work'] = 'auto'
    parent: str = ''
    remember: bool = True
    settings: dict[str, dict[str, str]] = Field(default_factory=dict)


@router.get('')
def office(focus: str = ''):
    return crew.view(focus)


@router.get('/history')
def history():
    return crew.history()


@router.get('/memory')
def memory(project: str = '', local: bool = False, parent: str = ''):
    return crew.memory_rows(project, local, parent)


@router.post('/memory/{key}/forget')
def forget(key: str):
    try:
        crew.forget(key)
    except KeyError:
        raise HTTPException(404, '기억을 찾지 못했습니다.')
    return dict(ok=True)


@router.post('/missions')
def order(body: Order):
    try:
        return crew.summary(crew.create(body.text, body.project, body.to, body.local, body.settings, body.mode, body.parent, body.remember))
    except (ValueError, OSError) as exc:
        raise HTTPException(400, str(exc))


async def reply_events(key):
    previous = None
    check_at = heartbeat = 0
    while True:
        now = time.monotonic()
        live = replies.snapshot(key)
        if live is not None and live != previous:
            _, member, text = live
            yield 'data: '+json.dumps(dict(member=member, text=text), ensure_ascii=False)+'\n\n'
            previous = live
        if live is None and now >= check_at:
            check_at = now + .75
            try:
                item = await asyncio.to_thread(crew.load, key)
            except KeyError:
                item = {}
            card = (item.get('cards') or [{}])[0]
            if item.get('state') != '진행' or card.get('state') in ('완료','실패'):
                text = '' if item.get('state') in ('취소','오류') else item.get('report') or (
                    card.get('result', '') if card.get('state') == '완료' else '')
                yield 'data: '+json.dumps(dict(done=True, member=card.get('owner'), text=text), ensure_ascii=False)+'\n\n'
                return
            if previous:
                previous = None
                yield 'data: {"text":""}\n\n'
        if now >= heartbeat:
            heartbeat = now + 12
            yield ': connected\n\n'
        await asyncio.sleep(.08)


@router.get('/missions/{key}/stream')
def reply_stream(key: str):
    try:
        item = crew.load(key)
    except KeyError:
        raise HTTPException(404, '대화를 찾지 못했습니다.')
    if not item.get('quick'):
        raise HTTPException(400, '대화에서만 사용할 수 있습니다.')
    return StreamingResponse(reply_events(key), media_type='text/event-stream',
                             headers={'Cache-Control':'no-store', 'X-Accel-Buffering':'no'})


@router.get('/missions/{key}/conversation')
def conversation(key: str):
    try:
        item = crew.load(key)
    except KeyError:
        raise HTTPException(404, '대화를 찾지 못했습니다.')
    return crew.office_chat.transcript(item, crew.load)


@router.get('/missions/{key}')
def mission(key: str):
    try:
        item = crew.load(key)
    except KeyError:
        raise HTTPException(404, '지시를 찾지 못했습니다.')
    result = crew.summary(item)
    result['turns'] = crew.office_chat.turns(item, crew.load)
    if item['state'] in ('승인 대기', '반영 완료', '진행', '보고 중', '오류'):
        rows, removed = crew.changes(item) if crew.workspace(item).is_dir() else ([], [])
        result['diffs'] = [{k: r[k] for k in ('file', 'created', 'lines')} for r in rows]
    return result


@router.post('/archive-finished')
def archive_finished():
    return dict(archived=crew.archive_finished())


@router.post('/missions/{key}/{action}')
def act(key: str, action: str):
    actions = dict(retry=crew.retry, cancel=crew.cancel, approve=crew.approve, discard=crew.discard, revert=crew.revert,
                   archive=crew.archive, unarchive=lambda k: crew.archive(k, False))
    if action not in actions:
        raise HTTPException(404, '알 수 없는 동작입니다.')
    try:
        return crew.summary(actions[action](key))
    except KeyError:
        raise HTTPException(404, '지시를 찾지 못했습니다.')
    except (ValueError, OSError) as exc:
        raise HTTPException(409, str(exc))


@router.post('/refresh')
def refresh(body: dict):
    with crew.lock:
        crew.codex_quota()
    return crew.view()


def start(stop):
    threading.Thread(target=crew.loop, args=(stop,), daemon=True).start()


@router.get('/metrics')
def metrics():
    import subprocess
    from agents import budget, team
    gpus = []
    try:
        output = subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.total,memory.free,utilization.gpu',
                                          '--format=csv,noheader,nounits'], timeout=2, text=True, stderr=subprocess.DEVNULL)
        for line in output.splitlines():
            name,total,free,load = line.rsplit(',',3)
            gpus.append(dict(name=name, total=int(total), used=int(total)-int(free), load=int(load)))
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return dict(gpus=gpus, totals=budget.cumulative(), calls=budget.snapshot({team.Q4:team.Q4_BASE, team.CHAT_MODEL:team.CHAT_BASE}))
