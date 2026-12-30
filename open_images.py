"""Open Images의 배 사진을 골라 학습 데이터에 더한다. data/open-images에만 쓴다. (사진 CC BY 2.0, 라벨 CC BY 4.0)

.venv-ships/bin/python open_images.py download   # 고르고 받기 (이미 받은 것은 건너뜀)
.venv-ships/bin/python open_images.py build      # 평가 사진과 겹치는 것을 빼고 라벨 만들기
"""
import csv
import sys
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from random import Random

import numpy as np
from PIL import Image

import coco_boats as coco

ROOT = Path(__file__).resolve().parent
HOME = ROOT / "data/open-images"
SINGLE = 5000  # 큰 배 한 척만 있는 쉬운 사진은 이만큼만 쓴다.


def choose():
    """번호 -> (split, 정규화 상자). 묶음·그림·배 내부 라벨이 있거나 기계가 그린 상자가 있는 사진은 뺀다."""
    photos = defaultdict(list)
    for name in ("boats-train", "boats-extra"):
        with (HOME / f"{name}.csv").open() as file:
            for r in csv.DictReader(file):
                photos[("train" if name == "boats-train" else "extra", r["ImageID"])].append(r)
    hard, easy = {}, {}
    for (split, number), rows in photos.items():
        if any(r[k] == "1" for r in rows for k in ("IsGroupOf", "IsDepiction", "IsInside")) or \
                any(r["Source"] != "xclick" for r in rows):
            continue
        boxes = np.array([[float(r[k]) for k in ("XMin", "YMin", "XMax", "YMax")] for r in rows])
        keep = []  # 같은 배에 Boat와 Canoe처럼 이름이 둘 붙은 상자는 하나만 남긴다.
        for i in range(len(boxes)):
            if not keep or coco.iou(boxes[i:i + 1], boxes[keep]).max() < 0.8:
                keep.append(i)
        boxes = boxes[keep]
        size = np.sqrt((boxes[:, 2:] - boxes[:, :2]).prod(1))
        (hard if len(boxes) >= 2 or size.min() < 0.15 else easy)[number] = (split, boxes)
    picked = Random(0).sample(sorted(easy), min(SINGLE, len(easy)))
    print(f"여러 척이거나 작은 배 {len(hard)}장, 큰 배 한 척 {len(easy)}장 중 {len(picked)}장")
    return {**hard, **{i: easy[i] for i in picked}}


def download():
    chosen = choose()
    (HOME / "original").mkdir(exist_ok=True)

    def fetch(number):
        target = HOME / "original" / f"{number}.jpg"
        if target.is_file():
            return
        last = None
        for split in ("train",) if chosen[number][0] == "train" else ("validation", "test"):
            for _ in range(2):
                try:
                    url = f"https://open-images-dataset.s3.amazonaws.com/{split}/{number}.jpg"
                    part = target.with_suffix(".part")
                    part.write_bytes(urllib.request.urlopen(url, timeout=30).read())
                    with Image.open(part) as image:
                        image.convert("RGB").load()
                    part.rename(target)
                    return
                except Exception as error:
                    last = error
        return f"{number}: {last}"
    with ThreadPoolExecutor(48) as pool:
        failed = [x for x in pool.map(fetch, sorted(chosen)) if x]
    print(f"필요 {len(chosen)}장, 실패 {len(failed)}장 {failed[:3]}")


def build():
    from train_boat_model import thumbnail
    out = HOME / "boats"
    if out.exists():
        raise SystemExit(f"이미 있습니다. {out}")
    chosen = {i: v for i, v in choose().items() if (HOME / "original" / f"{i}.jpg").is_file()}
    lists = [ROOT / "data/boat-general" / f"{n}.txt" for n in ("valid", "exam", "general")]
    lists += [ROOT / "data/general-review/general-fixed.txt", ROOT / "runs/boat-model-v1-comparison/new.txt",
              ROOT / "runs/boat-model-v1-comparison/general.txt"]
    held = sorted({x for p in lists for x in p.read_text().splitlines()} |
                  {str(coco.original(n)) for m in ("valid", "general") for n in coco.local()[m]})
    # 회전 정보가 든 사진은 라벨과 방향이 어긋날 수 있어 뺀다.
    def turned(i):
        with Image.open(HOME / "original" / f"{i}.jpg") as image:
            return image.getexif().get(0x0112, 1) not in (0, 1)
    numbers = [i for i in sorted(chosen) if not turned(i)]
    print(f"회전 정보가 있어 뺀 사진 {len(chosen) - len(numbers)}장")
    with ThreadPoolExecutor(8) as pool:
        a = np.stack(list(pool.map(thumbnail, [HOME / "original" / f"{i}.jpg" for i in numbers])))
        b = np.stack(list(pool.map(thumbnail, map(Path, held))))
    near = {i for i, v in zip(numbers, (a @ b.T).max(1)) if v > 0.95}
    for part in ("images", "labels"):
        (out / part).mkdir(parents=True)
    total = 0
    for i in numbers:
        if i in near:
            continue
        boxes = np.clip(chosen[i][1], 0, 1)
        total += len(boxes)
        (out / "images" / f"{i}.jpg").hardlink_to(HOME / "original" / f"{i}.jpg")
        (out / "labels" / f"{i}.txt").write_text("".join(
            f"0 {(x1 + x2) / 2:.6f} {(y1 + y2) / 2:.6f} {x2 - x1:.6f} {y2 - y1:.6f}\n" for x1, y1, x2, y2 in boxes))
    print(f"학습용 {len(numbers) - len(near)}장, 배 {total}척, 평가 사진과 비슷해서 뺀 사진 {len(near)}장")


if __name__ == "__main__":
    {"download": download, "build": build}[sys.argv[1]]()
