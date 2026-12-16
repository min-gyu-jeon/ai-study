"""HTTP endpoints for the team office. The work itself lives in automation.crew."""
import threading

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from automation import crew

router = APIRouter(prefix='/office')


class Order(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    project: str = ''
    to: str = 'leader'
    local: bool = False
    settings: dict[str, dict[str, str]] = Field(default_factory=dict)


@router.get('')
def office():
    return crew.view()


@router.post('/missions')
def order(body: Order):
    try:
        return crew.summary(crew.create(body.text, body.project, body.to, body.local, body.settings))
    except (ValueError, OSError) as exc:
        raise HTTPException(400, str(exc))


@router.get('/missions/{key}')
def mission(key: str):
    try:
        item = crew.load(key)
    except KeyError:
        raise HTTPException(404, '지시를 찾지 못했습니다.')
    result = crew.summary(item)
    if item['state'] in ('승인 대기', '반영 완료', '진행', '보고 중'):
        rows, removed = crew.changes(item) if crew.workspace(item).is_dir() else ([], [])
        result['diffs'] = [{k: r[k] for k in ('file', 'created', 'lines')} for r in rows]
    return result


@router.post('/archive-finished')
def archive_finished():
    return dict(archived=crew.archive_finished())


@router.post('/missions/{key}/{action}')
def act(key: str, action: str):
    actions = dict(cancel=crew.cancel, approve=crew.approve, discard=crew.discard, revert=crew.revert,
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
