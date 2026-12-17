"""Live team inference counters. Never retain prompts or generated text here."""
import json
import threading
import time
import urllib.request

CONTEXT = 16384
lock = threading.Lock()
latest = {}
totals = {}


def record(member, stats, elapsed, retry):
    with lock:
        row = totals.setdefault(member, dict(tokens=0, seconds=0, retries=0, calls=0))
        row['calls'] += 1
        row['tokens'] += (stats.get('prompt') or 0) + (stats.get('tokens') or 0)
        row['seconds'] += elapsed
        row['retries'] += int(retry)


def cumulative():
    with lock:
        return {member: row.copy() for member, row in totals.items()}


class Overflow(ValueError):
    pass


def request(base, path, body=None, timeout=35):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
    req = urllib.request.Request(base + path, data, {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


def reserve(base, payload, stats):
    try:
        prompt = request(base, 'apply-template', dict(messages=payload['messages'],
                         chat_template_kwargs=payload['chat_template_kwargs']))['prompt']
        size = len(request(base, 'tokenize', dict(content=prompt, add_special=True, parse_special=True))['tokens'])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError('입력 토큰 계산 실패 · 모델 서버 연결을 확인하세요.') from exc
    wanted = payload['max_tokens']
    room = CONTEXT - size - 128
    stats.update(prompt=size, context=CONTEXT, limit=max(0, min(room, wanted)))
    if room < min(wanted, 1024 + payload.get('thinking_budget_tokens', 0)):
        raise Overflow(f'입력 {size}토큰 · 출력 공간 부족')
    payload['max_tokens'] = stats['limit']


def begin(member, model, phase):
    row = dict(model=model, state='계산 중', phase=phase, started=time.time())
    with lock:
        latest[member] = row
    return row


def snapshot(servers):
    with lock:
        rows = {k: v.copy() for k,v in latest.items()}
    for row in rows.values():
        base = servers.get(row['model'])
        if base and row['state'] == '생성 중':
            try:
                slot = request(base, 'slots', timeout=.45)[0]
                if slot['is_processing']:
                    row['tokens'] = slot['next_token'][0]['n_decoded']
            except (OSError, ValueError, KeyError, TypeError, IndexError):
                pass
    return rows
