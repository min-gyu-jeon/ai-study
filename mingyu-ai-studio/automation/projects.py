"""선택한 프로젝트의 텍스트 파일 또는 노트북 셀 한 개를 비교하고 저장합니다."""

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile


ROOT = Path(__file__).resolve().parents[2]
EXTENSIONS = {".py", ".md", ".ipynb", ".js", ".ts", ".html", ".css", ".yaml", ".yml", ".jsx", ".ts", ".tsx", ".cpp", ".h"}
SKIP = {"database", "build", "coverage", "node_modules", "__pycache__", "venv", "dist", "build", "data", "models"}



def visible(path):
    return not path.is_symlink() and not path.name.startswith(".") and path.name not in SKIP


def catalog():
    result = {}
    for project in sorted(ROOT.iterdir()):
        if not visible(project) or not project.is_dir():
            continue
        files = []
        for base, dirs, names in os.walk(project):
            dirs[:] = [d for d in dirs if visible(Path(base)/d)]
            for name in names:
                file = Path(base)/name
                if visible(file) and file.suffix in EXTENSIONS and file.is_file():
                    files.append(str(file.relative_to(project)))
        if files:
            result[project.name] = sorted(files)
    return result


def load(target):
    if not isinstance(target, dict):
        raise ValueError("파일을 선택하세요.")
    project, file = target.get("project"), target.get("file")
    if not isinstance(project, str) or file not in catalog().get(project, []):
        raise ValueError("선택 가능한 프로젝트 파일이 아닙니다.")
    path = ROOT/project/file
    if path.resolve() != path or path.stat().st_nlink != 1 or path.stat().st_size > 16000000:
        raise ValueError("링크 또는 16MB 초과 파일은 열 수 없습니다.")
    raw = path.read_bytes()
    version = hashlib.sha256(raw).hexdigest()
    if target.get("version", version) != version:
        raise ValueError("원본이 변경됐습니다. 파일을 다시 열고 비교하세요.")
    source = raw.decode("utf-8")
    notebook = None
    labels = []
    cell = target.get("cell", 0)
    if path.suffix == ".ipynb":
        if not source.strip():
            raise ValueError("빈 노트북입니다. 먼저 Jupyter에서 셀을 만들고 저장하세요.")
        notebook = json.loads(source)
        cells = notebook["cells"]
        if type(cell) is not int or not 0 <= cell < len(cells):
            raise ValueError("읽을 수 있는 셀이 없습니다.")
        labels = [f"{i+1} · {c['cell_type']} · {''.join(c['source']).strip()[:42]}" for i,c in enumerate(cells)]
        source = "".join(cells[cell]["source"])
    if len(source) > 80000 or "\x00" in source:
        raise ValueError("8만 자 이하의 텍스트 파일 또는 셀을 선택하세요.")
    return path, raw, notebook, dict(source=source, cells=labels, version=version)


def search(project, question, selected=None, browse=False):
    """Rank bounded excerpts within one catalogued project."""
    import re
    files = catalog().get(project) if isinstance(project, str) else None
    if not files or not isinstance(question, str) or not question.strip():
        raise ValueError("프로젝트와 질문을 확인하세요.")
    if selected:
        if not set(selected)<=set(files) or len(selected)>6:
            raise ValueError('파일을 다시 선택하세요. 최대 6개까지 선택할 수 있습니다.')
        files=selected
    query = question.lower()[:3000]
    terms = set(re.findall(r"[a-z0-9_]{2,}|[가-힣]{2,}", query))
    terms.update(word[:2] for word in list(terms) if '가' <= word[0] <= '힣')
    hints = {"픽셀|사무실|캐릭터|오피스": "pixeloffice worker seats office",
             "채팅|대화|입력창": "chat question feed",
             "보드|계획": "board plan workflow",
             "서버|백엔드": "web handler",
             "모델|올라마": "ollama model", "색상|배경": "color background",
             "파일|폴더": "projects catalog attachment"}
    for pattern, keywords in hints.items():
        if re.search(pattern, query):
            terms.update(keywords.split())
    ranked = []
    budget = 8_000_000
    for name in sorted(files, key=lambda f: (f.lower() not in query, f)):
        if name.endswith(('.ipynb', 'package-lock.json')) or re.search(r'secret|credential|password|private.key|api.key|token[._]', name, re.I):
            continue
        path = ROOT/project/name
        try:
            stat = path.stat()
            if path.resolve() != path or stat.st_nlink != 1 or stat.st_size > min(budget, 320000):
                continue
            raw = path.read_bytes()
            budget -= len(raw)
            source = raw.decode()
        except (OSError, UnicodeError):
            continue
        if (not selected and not source.strip()) or len(source)>80000 or '\0' in source:
            continue
        if re.search(r'-----BEGIN [^\n]*PRIVATE KEY|(?:password|api_key|secret_key|access_token)\s*[:=]\s*["\x27][^"\x27\n]{6,}',source,re.I):
            continue
        base = 100 if name.lower() in query else 0
        base += sum(5 for term in terms if term in name.lower())
        if name.startswith('test_') and '테스트' not in query:
            base -= 10
        chunks = []
        for pos in range(0,len(source),2000):
            part = source[pos:pos+2000].lower()
            score = sum(min(4,part.count(term)) for term in terms)
            chunks.append((score,-pos))
        score, offset = max(chunks,default=(0,0))
        start = max(0, min(-offset-750, len(source)-3800))
        start = source.rfind('\n',0,start)+1 if start else 0
        if -offset-start > 1700:
            start = -offset
        target = dict(project=project,file=name,version=hashlib.sha256(raw).hexdigest())
        if browse:
            if query=='*' or query in name.lower() or query in source.lower():
                ranked.append(name)
        else:
            ranked.append((base+score,name,target,source[start:start+(2400 if selected and len(selected)>3 else 3800)]))
    if browse:
        return sorted(ranked)
    if selected and len(ranked)!=len(set(selected)):
        raise ValueError('선택한 파일이 제외되거나 너무 큽니다.')
    if not ranked:
        raise ValueError("검색 가능한 소스가 없습니다. 노트북은 파일 열기에서 셀을 선택하세요.")
    ranked.sort(key=lambda row:-row[0])
    return [dict(target=target, excerpt=excerpt) for _,name,target,excerpt in ranked[:6 if selected else 3]]


def new_target(project,name):
    if project not in catalog() or not re.fullmatch(r'[\w-]+(?:/[\w-]+)*\.[a-z]+',name):
        raise ValueError('새 파일은 기존 폴더 안의 상대 경로로 입력하세요.')
    path=ROOT/project/name
    if (path.suffix not in EXTENSIONS-{'.ipynb'} or path.resolve()!=path or not path.parent.is_dir()
            or path.exists() or path.is_symlink() or set(Path(name).parts)&SKIP):
        raise ValueError('생성할 수 없는 파일입니다. 경로와 확장자를 확인하세요.')
    return dict(project=project,file=name,create=True)


def proposals(matches, answer):
    """Only allow unique, verbatim substitutions in the displayed source version."""
    if not isinstance(answer, str):
        return []
    payload = answer.strip()
    if payload.startswith('```') and payload.endswith('```'):
        start = 7 if payload.startswith('```json') else 3
        payload = payload[start:-3].strip()
    try:
        edits = json.loads(payload)
    except ValueError:
        return []
    if not isinstance(edits,list) or not 1 <= len(edits) <= 8:
        return []
    drafts = {}
    for edit in edits:
        if not isinstance(edit,dict) or not all(isinstance(edit.get(k),str) for k in ('file','old','new')):
            return []
        name, old, new = edit['file'], edit['old'], edit['new']
        hit = next((m for m in matches if m['target']['file']==name),None)
        if hit and hit['target'].get('create'):
            if old or name in drafts or not new.strip():
                return []
            drafts[name]=dict(target=hit['target'],draft=new)
            continue
        if not hit or not old.strip() or old not in hit['excerpt'] or old==new:
            return []
        if name not in drafts:
            target = hit['target']
            drafts[name] = dict(target=target,draft=load(target)[3]['source'])
        source = drafts[name]['draft']
        if source.count(old)!=1:
            return []
        drafts[name]['draft'] = source.replace(old,new,1)
    return list(drafts.values())


def apply_batch(drafts, backups, undo=False):
    """Validate all versions before writing, then roll back completed writes on error."""
    if not drafts or len(drafts) > 24:
        raise ValueError("적용 가능한 수정안이 없습니다.")
    prepared = []
    for edit in drafts:
        target, draft = edit['target'], edit['draft']
        if target.get('create') and not undo:
            new_target(target['project'],target['file'])
            path,raw,notebook,info=ROOT/target['project']/target['file'],b'',None,dict(source='')
        else:
            path, raw, notebook, info = load(target)
        if notebook is not None or (not target.get('version') and not target.get('create')) or any(p[0]==path for p in prepared):
            raise ValueError("일괄 변경 대상이 잘못되었습니다.")
        if not undo:
            if not draft.strip() or len(draft)>80000 or '\0' in draft:
                raise ValueError("비어 있거나 너무 큰 수정안입니다.")
            if '\r\n' in info['source']:
                draft = draft.replace('\r\n','\n').replace('\n','\r\n')
            if path.suffix == '.py':
                try:
                    compile(draft, path.name, 'exec', dont_inherit=True)
                except SyntaxError as exc:
                    raise ValueError(f"{path.name} {exc.lineno}행 구문 오류 · {exc.msg}") from exc
        updated = None if undo and target.get('create') else draft.encode()
        if updated == raw:
            raise ValueError("변경된 내용이 없습니다.")
        prepared.append((path,target,raw,updated))
    directory = backups/secrets.token_hex(16)
    directory.mkdir(mode=0o700,parents=True)
    records = []
    for i, (path,target,raw,updated) in enumerate(prepared):
        backup = directory/str(i)
        backup.write_bytes(raw)
        records.append(dict(backup=str(backup), target=dict(target,version=hashlib.sha256(updated or b'').hexdigest())))

    def replace(path, target, content):
        if content is None:
            load(target)
            path.unlink()
            return
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            temp.write_bytes(content)
            if target.get('create') and not target.get('version'):
                new_target(target['project'],target['file'])
                os.link(temp,path)
                return
            temp.chmod(stat.S_IMODE(path.stat().st_mode))
            load(target)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)

    done = 0
    try:
        for path,target,raw,updated in prepared:
            replace(path,target,updated)
            done += 1
    except Exception as exc:
        failed = []
        for i in reversed(range(done)):
            path,original,raw,_ = prepared[i]
            try:
                if original.get('create'):
                    if undo:
                        replace(path,dict(original,version=None),raw)
                    else:
                        replace(path,records[i]['target'],None)
                else:
                    replace(path,records[i]['target'],raw)
            except Exception:
                failed.append(path.name)
        if failed:
            raise ValueError(f"복원 확인 필요 {failed} · 백업 {directory}") from exc
        raise
    return records


def undo_batch(records, backups):
    edits = []
    for record in records:
        path = Path(record['backup']).resolve()
        if path.parent.parent != backups.resolve():
            raise ValueError("백업 경로를 확인하세요.")
        edits.append(dict(target=record['target'], draft=path.read_bytes().decode()))
    apply_batch(edits, backups, undo=True)
