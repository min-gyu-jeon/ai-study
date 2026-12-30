"""small 모델의 점수를 최대한 올리기 위한 재학습. 최종 모델은 모두 YOLO26 small이다.

.venv-ships/bin/python train_small.py train --plan images    # 받은 배 사진 전부와 Open Images까지 더해 처음부터, 768 크기
.venv-ships/bin/python train_small.py train --plan teacher   # 선생으로 쓸 large 모델 (배포용 아님)
.venv-ships/bin/python train_small.py train --plan distill   # 선생에게 배우는 small
.venv-ships/bin/python train_small.py check --plan images   # 검증 사진으로 출발 모델, 실험 1과 비교
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

import train_general as general

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "runs/boat-small"
SIZE = 768
COMMON = dict(imgsz=SIZE, batch=32, optimizer="AdamW", lr0=0.001, lrf=0.01, cos_lr=True, momentum=0.9,
              warmup_epochs=3, warmup_bias_lr=0.0, mosaic=1.0, close_mosaic=10, scale=0.5, translate=0.1,
              seed=0, deterministic=True, patience=0, workers=8, device=0, save_period=10)
MIXED = ROOT / "data/mixed"
# 묶음별 에폭당 장수. 큰 묶음은 매번 다른 사진을 뽑는다. CCTV를 지키고 새 일반 사진 비중을 크게 둔다.
MIX = {"cctv": 4608, "new": 1536, "old": 1024, "coco": 1536, "open": 5376, "river": 1024, "big": 1024}
START = "runs/boat-merged-ships-s/weights/best.pt"  # CCTV 점수가 가장 높은 기존 small
PLANS = {
    "images": dict(weights=START, epochs=40, lr0=0.0005, lrf=0.05, warmup_epochs=2,
                   mosaic=0.5, scale=0.4, translate=0.05, save_period=1),
    "teacher": dict(weights="yolo26l.pt", epochs=30, batch=16, lr0=0.0005, close_mosaic=6),
    "distill": dict(weights="yolo26s.pt", epochs=50,
                    distill_model=str(ROOT / "runs/boat-small-teacher/weights/best.pt")),
}


def group_of(path):
    """학습 사진이 어느 묶음인지. new- 중 번호나 MVI로 시작하는 것이 고정 카메라 영상이다."""
    path = Path(path)
    if path.is_relative_to(ROOT / "data/boat-merged"):
        if path.name.startswith("old-"):
            return "old"
        return "cctv" if re.match(r"new-(\d{5}|MVI_)", path.name) else "new"
    for name, folder in (("coco", "data/boat-general/coco"), ("open", "data/open-images"),
                         ("river", "data/given-ships/png"), ("big", "data/given-ships/jpg"),
                         ("big", "data/boat-merged-ships")):
        if path.is_relative_to(ROOT / folder):
            return name
    raise ValueError(path)


def prepare():
    """정리한 기존 데이터 + 받은 zip(검증 몫 제외) + Open Images."""
    MIXED.mkdir(exist_ok=True)
    paths = [*(general.DATA / "train.txt").read_text().split("\n"), *(ROOT / "data/zip-ships/train.txt").read_text().split("\n"),
             *map(str, sorted((ROOT / "data/open-images/boats/images").iterdir()))]
    paths = [p for p in paths if p]
    assert len(paths) == len(set(paths))
    (MIXED / "train.txt").write_text("".join(f"{p}\n" for p in paths))
    (MIXED / "data.yaml").write_text(
        f"path: {MIXED}\ntrain: train.txt\nval: {general.DATA / 'valid.txt'}\nnc: 1\nnames: [boat]\n")
    print(f"학습 사진 {len(paths)}장", dict(Counter(map(group_of, paths))), "에폭당", sum(MIX.values()))


def name_of(plan):
    return f"boat-small-{plan}"


def train(plan):
    from train_boat_model import require_gpu
    require_gpu()
    from ultralytics import YOLO

    options = {**COMMON, **PLANS[plan]}
    weights = options.pop("weights")
    options["data"] = str(MIXED / "data.yaml")
    YOLO(str(ROOT / weights)).train(trainer=general.make_trainer((MIX, group_of)),
                                      project=str(ROOT / "runs"), name=name_of(plan), exist_ok=False, **options)


def check(plan):
    """같은 크기로 돌린 기존 모델들과 검증 사진에서 비교한다. 시험 사진은 쓰지 않는다."""
    from train_boat_model import require_gpu
    require_gpu()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    runs = {"출발 모델": "boat-merged-ships-s/weights/best.pt", "실험 1": "boat-general-exp1/weights/last.pt",
            plan: f"{name_of(plan)}/weights/best.pt"}
    result = {}
    for group in general.VALID:
        scores = {k: general.Scores(general.predict(ROOT / "runs" / w, general.DATA / f"{group}.txt", SIZE))
                  for k, w in runs.items()}
        for k, s in scores.items():
            result[f"{group} {k}"] = {a: round(float(b), 4) for a, b in s.row().items()}
        for k in list(runs)[:2]:
            result[f"{group} {plan} - {k} (AP50-95 차이, 95% 구간)"] = [
                round(float(x), 4) for x in general.gain(scores[plan], scores[k])]
    (OUTPUT / f"{plan}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1))
    for k, v in result.items():
        print(k, v)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("prepare", "train", "check"))
    parser.add_argument("--plan", choices=tuple(PLANS))
    args = parser.parse_args()
    if args.step == "prepare":
        prepare()
    else:
        {"train": train, "check": check}[args.step](args.plan)
