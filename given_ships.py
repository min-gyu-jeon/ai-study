"""받은 Ship Detection Merged 사진을 모두 살펴 학습에 쓸 수 있는 것을 data/given-ships에 담는다. (GPU 사용)

.venv-ships/bin/python given_ships.py
png: 배 위에서 찍은 항구·강 사진. 작은 배가 많다. 부표(seamark)와 기타 상자는 뺀다.
jpg: 큰 배 사진. 이미 고른 2,000장은 그대로 두고 나머지에서 같은 기준으로 고른다.
"""
import io
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

import torch
from PIL import Image

import train_boat_model as base

OUT = base.ROOT / "data/given-ships"
NOT_BOAT = {6, 10}


def main():
    base.require_gpu()
    from torchvision.ops import box_iou
    from ultralytics import YOLO

    if OUT.exists():
        raise SystemExit(f"이미 있습니다. {OUT}")
    already = {p.stem[len("ship-"):] for p in (base.SHIPS / "train/images").iterdir()}
    with ZipFile(base.SHIP_ARCHIVE) as source:
        names = sorted(n for n in source.namelist() if "/images/" in n and Path(n).stem not in already)
        data = [source.read(n) for n in names]
        rows = [[list(map(float, r.split())) for r in source.read(
            n.replace("/images/", "/labels/").rsplit(".", 1)[0] + ".txt").decode().splitlines() if r.strip()]
            for n in names]
    assert all(len(r) == 5 for photo in rows for r in photo)
    general = base.ROOT / "data/boat-general"
    held = {p for f in [general / "valid.txt", general / "exam.txt", general / "general.txt", base.FIXED,
                        base.OUTPUT / "general.txt", base.OUTPUT / "new.txt"] for p in base.read_list(f)}
    own, dropped, keep = base.thumbnails([io.BytesIO(d) for d in data]), Counter(), []
    near = (own @ base.thumbnails(sorted(held)).T).amax(1).tolist()
    big = [i for i, n in enumerate(names) if "_jpg.rf." in n]
    first = torch.tril(own[big] @ own[big].T, diagonal=-1).amax(1).tolist()
    earlier = (own[big] @ base.thumbnails(base.images_in(base.SHIPS, "train")).T).amax(1).tolist()
    repeat = {i for i, a, b in zip(big, first, earlier) if max(a, b) > 0.95}
    model = YOLO(str(base.ROOT / "runs/boat-general-exp1/weights/last.pt"))
    kind = ["jpg" if "_jpg.rf." in n else "png" for n in names]
    left = []
    for i in range(len(names)):
        if near[i] > 0.95 or i in repeat:
            dropped[kind[i], "비슷한 사진"] += 1
        elif kind[i] == "png":
            keep.append(i)
        elif not rows[i]:
            dropped["jpg", "라벨 없음"] += 1
        else:
            left.append(i)
    with ThreadPoolExecutor(8) as pool:
        for start in range(0, len(left), 64):
            ids = left[start:start + 64]
            images = list(pool.map(lambda i: Image.open(io.BytesIO(data[i])).convert("RGB"), ids))
            for i, result in zip(ids, model.predict(images, device=0, imgsz=512, conf=0.5, verbose=False), strict=True):
                truth = torch.tensor([r[1:5] for r in rows[i]])
                truth = torch.cat([truth[:, :2] - truth[:, 2:] / 2, truth[:, :2] + truth[:, 2:] / 2], 1)
                found = result.boxes.xyxyn.cpu()
                if len(found) and (box_iou(found, truth).amax(1) < 0.5).any():
                    dropped["jpg", "라벨 의심"] += 1
                else:
                    keep.append(i)
    boxes = Counter()
    for i in keep:
        folder = OUT / kind[i]
        (folder / "images").mkdir(parents=True, exist_ok=True)
        (folder / "labels").mkdir(exist_ok=True)
        lines = ["0 " + " ".join(map(str, r[1:])) + "\n" for r in rows[i] if kind[i] == "jpg" or int(r[0]) not in NOT_BOAT]
        boxes[kind[i]] += len(lines)
        (folder / "images" / Path(names[i]).name).write_bytes(data[i])
        (folder / "labels" / f"{Path(names[i]).stem}.txt").write_text("".join(lines))
    print("담은 사진", Counter(kind[i] for i in keep), "배", boxes, "제외", dict(dropped))


if __name__ == "__main__":
    main()
