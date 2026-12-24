"""프로젝트 폴더 안의 파일만 안전하게 읽고 쓴다."""
import os
import re
import tempfile
from pathlib import Path

MAX_FILE_BYTES = 250_000
MAX_FILES = 3000
BASE = Path(__file__).resolve().parent
SYSTEM_DIRS = tuple(Path(p) for p in ("/bin", "/boot", "/dev", "/etc", "/lib", "/lib32", "/lib64",
                                      "/proc", "/run", "/sbin", "/sys", "/usr"))
SKIP_DIRS = {"node_modules", "__pycache__", "venv", "dist", "build", "target"}
SECRET = re.compile(r"secret|credential|password|passwd|api[_-]?key|private[_-]?key|service[_-]?account|kubeconfig|"
                    r"^tokens?(\.|$)|[._-]tokens?\.(txt|json|ya?ml)$|(^|\.)env$|\.tfstate|^id_(rsa|dsa|ecdsa|ed25519)|"
                    r"\.(pem|key|p8|p12|pfx|jks|keystore|kdbx|gpg|asc)$", re.I)
BINARY = re.compile(r"\.(png|jpe?g|gif|webp|ico|pdf|zip|gz|tar|exe|so|dylib|woff2?|ttf|sqlite|db|pyc)$", re.I)


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def check_root(root):
    _require(isinstance(root, str) and root.strip(), "프로젝트 폴더를 지정하세요.")
    path = Path(root).expanduser().resolve()
    _require(path.is_dir(), "프로젝트 폴더를 찾을 수 없습니다 · " + str(path))
    return _check_location(path)


def create_project(location, name):
    """location 아래에 새 프로젝트 폴더를 만들고 절대 경로를 반환한다. 파일이 없는 기존 폴더는 그대로 쓴다."""
    _require(isinstance(name, str) and name.strip(), "프로젝트 이름을 적으세요.")
    name = name.strip()
    _require(len(name) <= 80 and re.fullmatch(r"[\w][\w .-]*", name) and not name.endswith("."),
             "프로젝트 이름에는 글자, 숫자, 공백, -, _, . 만 쓸 수 있습니다.")
    _require(isinstance(location, str) and location.strip(), "프로젝트를 만들 위치를 적으세요.")
    parent = Path(location.strip()).expanduser().resolve()
    _require(parent.is_dir(), "만들 위치를 찾을 수 없습니다 · " + str(parent))
    path = (parent / name).resolve()
    root = _check_location(path)
    _require(not path.exists() or path.is_dir() and not any(path.iterdir()),
             "이미 내용이 있는 폴더입니다. 다른 이름을 쓰거나 기존 프로젝트로 여세요 · " + root)
    try:
        path.mkdir(exist_ok=True)
    except OSError as exc:
        raise ValueError(f"폴더를 만들 수 없습니다 · {root} ({exc.strerror})") from None
    return root


def _check_location(path):
    home = Path.home().resolve()
    _require(not home.is_relative_to(path), "홈 폴더나 그 상위 폴더 대신 프로젝트 하위 폴더를 지정하세요.")
    _require(not any(part.startswith(".") for part in path.parts), "숨김 폴더 안은 프로젝트로 열 수 없습니다.")
    _require(path != Path("/root"), "시스템 폴더는 프로젝트로 열 수 없습니다.")
    _require(not any(path == p or path.is_relative_to(p) for p in SYSTEM_DIRS), "시스템 폴더는 프로젝트로 열 수 없습니다.")
    _require(not path.is_relative_to(BASE) and not BASE.is_relative_to(path),
             "Duet 설치 폴더와 겹치지 않는 프로젝트를 선택하세요.")
    return str(path)


def _hidden_or_secret(part):
    return part.startswith(".") or bool(SECRET.search(part))


def safe_path(root, rel):
    _require(isinstance(rel, str) and rel and not rel.startswith("/") and "\\" not in rel and "\0" not in rel,
             "허용되지 않은 경로 · " + str(rel))
    parts = rel.split("/")
    _require(all(p and p not in (".", "..") for p in parts), "허용되지 않은 경로 · " + rel)
    _require(not any(_hidden_or_secret(p) for p in parts), "숨김·비밀 파일은 다룰 수 없습니다 · " + rel)
    base = Path(root).resolve()
    path = base
    for part in parts:
        path = path / part
        _require(not path.is_symlink(), "심볼릭 링크는 다룰 수 없습니다 · " + rel)
    _require(path.resolve().is_relative_to(base), "프로젝트 밖 경로입니다 · " + rel)
    return path


def list_files(root):
    base = Path(root).resolve()
    names = []
    for folder, dirs, files in os.walk(base):
        here = Path(folder)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not _hidden_or_secret(d)
                         and not (here / d).is_symlink())
        for name in files:
            path = here / name
            if _hidden_or_secret(name) or BINARY.search(name) or path.is_symlink() or not path.is_file():
                continue
            names.append(path.relative_to(base).as_posix())
            _require(len(names) <= MAX_FILES, f"파일이 {MAX_FILES}개를 넘습니다 · 하위 폴더를 선택하세요.")
    return sorted(names)


def read_file(root, rel):
    path = safe_path(root, rel)
    _require(not BINARY.search(path.name), "바이너리 파일은 다룰 수 없습니다 · " + rel)
    if not path.exists():
        return None
    _require(path.is_file(), "파일이 아닙니다 · " + rel)
    _require(path.stat().st_size <= MAX_FILE_BYTES, f"{MAX_FILE_BYTES // 1000}KB 이하 텍스트만 다룹니다 · " + rel)
    data = path.read_bytes()
    _require(b"\0" not in data, "바이너리 파일은 다룰 수 없습니다 · " + rel)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("UTF-8 텍스트가 아닙니다 · " + rel) from None


def write_file(root, rel, expected_old, new):
    path = safe_path(root, rel)
    _require(read_file(root, rel) == expected_old, "외부 변경 감지 · " + rel)
    if new is None:
        if path.exists():
            path.unlink()
        return
    _require(isinstance(new, str), "파일 내용은 문자열이어야 합니다 · " + rel)
    data = new.encode("utf-8")
    _require(len(data) <= MAX_FILE_BYTES and b"\0" not in data, "파일 크기 또는 형식 오류 · " + rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    safe_path(root, rel)  # 폴더를 만든 뒤 경로를 다시 확인한다.
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".duet-")
    try:
        with os.fdopen(handle, "wb") as f:
            f.write(data)
        if path.exists():
            os.chmod(temp, path.stat().st_mode & 0o777)
        _require(read_file(root, rel) == expected_old, "저장 중 외부 변경 감지 · " + rel)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
