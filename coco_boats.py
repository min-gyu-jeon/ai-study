"""COCO 원본 배 사진으로 일반 사진 데이터를 정리한다. data/coco-boats에만 쓴다.

.venv-ships/bin/python coco_boats.py download   # 원본 사진 받기 (이미 받은 것은 건너뜀)
.venv-ships/bin/python coco_boats.py check      # 512 사본과 원본이 같은 사진인지, 라벨이 공식과 얼마나 다른지 확인
"""
import json
import re
import sys
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent
HOME = ROOT / "data/coco-boats"
FLEET = re.compile(r"fleet-(\d{12})_")


def official():
    """번호 -> {split, size, boxes[x1,y1,x2,y2 픽셀], crowd}. 배가 있는 사진만."""
    found = {}
    with zipfile.ZipFile(HOME / "annotations_trainval2017.zip") as archive:
        for split in ("train", "val"):
            data = json.loads(archive.read(f"annotations/instances_{split}2017.json"))
            boat = next(c["id"] for c in data["categories"] if c["name"] == "boat")
            sizes = {i["id"]: (i["width"], i["height"]) for i in data["images"]}
            for a in data["annotations"]:
                if a["category_id"] == boat:
                    item = found.setdefault(a["image_id"], {"split": split, "size": sizes[a["image_id"]],
                                                            "boxes": [], "crowd": []})
                    x, y, w, h = a["bbox"]
                    item["crowd" if a["iscrowd"] else "boxes"].append([x, y, x + w, y + h])
    return found


def fleet(paths):
    return {int(m[1]): p for p in paths if (m := FLEET.search(p.name))}


def local():
    """우리 512 사본의 번호 -> 경로. 학습, 검증, 일반 평가."""
    return {"train": fleet((ROOT / "data/boat-merged/train/images").iterdir()),
            "valid": fleet((ROOT / "data/boat-merged/valid/images").iterdir()),
            "general": fleet((ROOT / "data/general-review/fixed/images").iterdir())}


def everything_used():
    return set(fleet((ROOT / "data/extended-zxgi_cin").glob("*/images/*")))


def original(number):
    return HOME / "original" / f"{number:012d}.jpg"


def read_boxes(image):
    """정규화된 [x1,y1,x2,y2] 목록."""
    rows = (image.parent.parent / "labels" / f"{image.stem}.txt").read_text().splitlines()
    rows = [list(map(float, r.split()[1:5])) for r in rows if r.strip()]
    return np.array([[x - w / 2, y - h / 2, x + w / 2, y + h / 2] for x, y, w, h in rows]).reshape(-1, 4)


def to_original(boxes, size):
    """여백을 넣은 정사각 사본의 정규화 좌표를 원본 픽셀 좌표로 바꾼다."""
    w, h = size
    side = max(w, h)
    shift = np.array([(side - w) / 2, (side - h) / 2] * 2)
    return np.clip(boxes * side - shift, 0, [w, h, w, h])


def iou(a, b):
    if not len(a) or not len(b):
        return np.zeros((len(a), len(b)))
    low, high = np.maximum(a[:, None, :2], b[None, :, :2]), np.minimum(a[:, None, 2:], b[None, :, 2:])
    inter = np.clip(high - low, 0, None).prod(2)
    area = lambda z: (z[:, 2:] - z[:, :2]).prod(1)
    return inter / np.maximum(area(a)[:, None] + area(b)[None] - inter, 1e-9)


def match(a, b, level=0.5):
    """겹침이 큰 순서로 하나씩 짝짓는다."""
    table, pairs = iou(a, b).copy(), []
    while table.size and table.max() >= level:
        i, j = np.unravel_index(table.argmax(), table.shape)
        pairs.append((int(i), int(j), float(table[i, j])))
        table[i], table[:, j] = -1, -1
    return pairs


def union(mine, theirs):
    """두 라벨을 합친다. 둘 다 배를 자주 빠뜨리므로 한쪽에만 있는 박스도 남긴다.

    같은 배는 하나로 줄인다. IoU 0.5 이상이면 우리 박스를 쓰고, 한쪽이 선체만 표시해
    IoU가 낮아도 가로 범위가 비슷하고 한쪽이 다른 쪽에 들어 있으면 돛대까지 담은 큰 박스를 쓴다.
    """
    pairs = match(mine, theirs)
    a, b = {p[0] for p in pairs}, {p[1] for p in pairs}
    rest = [theirs[j] for j in range(len(theirs)) if j not in b]
    boxes = [mine[i] for i in range(len(mine))]
    for box in rest:
        same = None
        for i, other in enumerate(boxes):
            if i >= len(mine):
                continue  # 공식 라벨끼리는 합치지 않는다.
            wide = (min(box[2], other[2]) - max(box[0], other[0])) / max(box[2] - box[0], other[2] - other[0], 1e-9)
            low, high = np.maximum(box[:2], other[:2]), np.minimum(box[2:], other[2:])
            small = min((box[2:] - box[:2]).prod(), (other[2:] - other[:2]).prod())
            if wide > 0.7 and np.clip(high - low, 0, None).prod() / max(small, 1e-9) > 0.8:
                same = i
                break
        if same is None:
            boxes.append(box)
        elif same not in a:  # 짝이 이미 있으면 같은 배의 중복이므로 버린다.
            a.add(same)
            if (box[2:] - box[:2]).prod() > (boxes[same][2:] - boxes[same][:2]).prod():
                boxes[same] = box
    return np.array(boxes).reshape(-1, 4)


def download():
    truth, used = official(), everything_used()
    wanted = set().union(*local().values()) | {i for i in truth if i not in used}

    def fetch(number):
        target = original(number)
        if target.is_file():
            return
        url = f"http://images.cocodataset.org/{truth[number]['split']}2017/{number:012d}.jpg"
        for attempt in range(3):
            try:
                body = urllib.request.urlopen(url, timeout=30).read()
                part = target.with_suffix(".part")
                part.write_bytes(body)
                with Image.open(part) as image:
                    image.load()
                    assert image.size == truth[number]["size"]
                part.rename(target)
                return
            except Exception as error:
                last = error
        return f"{number}: {last}"

    with ThreadPoolExecutor(24) as pool:
        failed = [x for x in pool.map(fetch, sorted(wanted)) if x]
    print(f"필요 {len(wanted)}장, 받음 {sum(original(i).is_file() for i in wanted)}장, 실패 {failed[:5]}")


def check():
    truth = official()

    def compare(job):
        number, path = job
        w, h = truth[number]["size"]
        side = max(w, h)
        square = Image.new("L", (side, side))
        with Image.open(original(number)) as image:
            square.paste(image.convert("L"), ((side - w) // 2, (side - h) // 2))
        with Image.open(path) as image:
            copy = np.asarray(image.convert("L").resize((64, 64)), float)
        full = np.asarray(square.resize((64, 64)), float)
        errors = [abs(copy - full).mean(), abs(copy - full[:, ::-1]).mean()]
        mine, theirs = to_original(read_boxes(path), (w, h)), np.array(truth[number]["boxes"]).reshape(-1, 4)
        pairs = match(mine, theirs)
        return number, *errors, len(mine), len(theirs), len(pairs), len(truth[number]["crowd"]), \
            float(np.mean([p[2] for p in pairs])) if pairs else 0
    for name, paths in local().items():
        with ThreadPoolExecutor(8) as pool:
            r = np.array(list(pool.map(compare, sorted(paths.items()))))
        print(f"{name}: {len(r)}장, 여백 방식 불일치 {(r[:, 1] > 6).sum()}장(뒤집힘 {((r[:, 1] > 6) & (r[:, 2] < 6)).sum()}), "
              f"차이 중앙 {np.median(r[:, 1]):.1f} 최대 {r[:, 1].max():.1f}")
        print(f"   우리 박스 {r[:, 3].sum():.0f}, 공식 {r[:, 4].sum():.0f}, 짝지음 {r[:, 5].sum():.0f} (평균 겹침 {r[:, 7][r[:, 5] > 0].mean():.2f}), "
              f"완전 일치 {((r[:, 3] == r[:, 5]) & (r[:, 4] == r[:, 5])).sum()}장, 묶음 라벨 있는 사진 {(r[:, 6] > 0).sum()}장")


if __name__ == "__main__":
    {"download": download, "check": check}[sys.argv[1]]()
