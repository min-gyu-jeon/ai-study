"""Ship Detection Merged zip 사진만으로 YOLO26 small을 처음부터 학습한다. (먼저 given_ships.py로 사진을 꺼낸다)

.venv-ships/bin/python train_zip.py prepare   # 학습·검증 나누기
.venv-ships/bin/python train_zip.py train     # GPU 학습
.venv-ships/bin/python train_zip.py check     # 기존 모델과 비교
"""
import json
import sys
from collections import defaultdict
from pathlib import Path
from random import Random

import train_general as general

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data/zip-ships"
RUN, SIZE = "boat-zip-s-768", 768
FOLDERS = [ROOT / "data/given-ships/png/images", ROOT / "data/given-ships/jpg/images",
           ROOT / "data/boat-merged-ships/train/images"]


def prepare():
    """약 10%를 검증으로 뺀다. 항구·강 사진은 같은 촬영(시각)이 양쪽에 나뉘지 않게 통째로 뺀다."""
    if OUT.exists():
        raise SystemExit(f"이미 있습니다. {OUT}")
    river, big, old = (sorted(f.iterdir()) for f in FOLDERS)
    shots = defaultdict(list)
    for p in river:
        shots[p.name.split("_")[0]].append(p)
    random, valid = Random(0), []
    for key in random.sample(sorted(shots), len(shots)):
        if len(valid) >= len(river) // 10:
            break
        valid += shots[key]
    valid += random.sample(big, 1000)  # 이전 모델이 학습한 2,000장(old)은 검증에 쓰지 않는다.
    held = set(valid)
    train = [p for p in river + big + old if p not in held]
    OUT.mkdir()
    for name, paths in (("train", train), ("valid", sorted(valid))):
        (OUT / f"{name}.txt").write_text("".join(f"{p}\n" for p in paths))
        print(f"{name} | {len(paths)}장, 배 {sum(len(general.coco.read_boxes(p)) for p in paths)}척, "
              f"항구·강 {sum(p.is_relative_to(FOLDERS[0]) for p in paths)}장")
    (OUT / "data.yaml").write_text(f"path: {OUT}\ntrain: train.txt\nval: valid.txt\nnc: 1\nnames: [boat]\n")


def train():
    from train_boat_model import require_gpu
    require_gpu()
    from ultralytics import YOLO

    YOLO(str(ROOT / "yolo26s.pt")).train(
        data=str(OUT / "data.yaml"), epochs=50, imgsz=SIZE, batch=32, device=0, seed=0, workers=8,
        optimizer="AdamW", lr0=0.001, lrf=0.01, cos_lr=True, momentum=0.9, warmup_bias_lr=0.0, close_mosaic=10,
        project=str(ROOT / "runs"), name=RUN, exist_ok=False)


def check():
    from train_boat_model import require_gpu
    require_gpu()
    groups = {"일반 411": general.FINAL["general"], "CCTV 981": general.FINAL["cctv"], "zip 검증": OUT / "valid.txt"}
    models = {"기존(큰 배 추가)": "boat-merged-ships-s/weights/best.pt", "실험 1(통합)": "boat-general-exp1/weights/last.pt",
              "zip만": f"{RUN}/weights/best.pt"}
    result = {}
    for group, listing in groups.items():
        for name, weights in models.items():
            row = general.Scores(general.predict(ROOT / "runs" / weights, listing, SIZE)).row()
            result[f"{group} | {name}"] = {k: round(float(v), 4) for k, v in row.items()}
            print(group, name, result[f"{group} | {name}"], flush=True)
    (ROOT / "runs" / RUN / "comparison.json").write_text(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    {"prepare": prepare, "train": train, "check": check}[sys.argv[1]]()
