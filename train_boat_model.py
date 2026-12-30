"""새 Boat Detection Model 데이터로 학습하고 기존 모델과 배 위치 검출을 비교한다.

python train_boat_model.py prepare   # 압축 해제, 클래스 이름 정리, 비교용 테스트 목록 작성
python train_boat_model.py train     # GPU 학습
python train_boat_model.py merge     # 새 데이터와 기존 일반 사진을 "boat" 한 클래스로 합치기
python train_boat_model.py train-merged  # 합친 데이터로 스몰 모델 GPU 학습
python train_boat_model.py resume-merged  # 중간에 멈춘 합친 데이터 학습 이어서 하기
python train_boat_model.py add-ships     # 큰 배 사진 2,000장을 골라 추가 데이터 만들기
python train_boat_model.py train-ships   # 합친 데이터 + 큰 배 사진으로 스몰 모델 GPU 학습
python train_boat_model.py train-ships-640 --epochs 100  # 같은 데이터를 640 크기로 GPU 학습
python train_boat_model.py compare   # 학습이 끝난 모델들과 기존 모델 비교
"""
import argparse
import csv
import io
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from random import Random
from zipfile import ZipFile

import numpy as np
import torch
import yaml
from PIL import Image

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / "data/Boat Detection Model.v1i.yolo26.zip"
NEW = ROOT / "data/boat-model-v1"
OLD = ROOT / "data/extended-zxgi_cin"
RUN = "boat-model-v1"
MERGED = ROOT / "data/boat-merged"
MERGED_RUN = "boat-merged-s"
SHIP_ARCHIVE = ROOT / "data/Ship Detection Merged.v1i.yolo26.zip"
SHIPS = ROOT / "data/boat-merged-ships"
SHIPS_RUN = "boat-merged-ships-s"
LARGE_RUN = "boat-merged-ships-s-640-e100"
FIXED = ROOT / "data/general-review/general-fixed.txt"  # 라벨을 검수한 일반 사진
OUTPUT = ROOT / "runs/boat-model-v1-comparison"
# 원본에는 숫자 이름만 있어 겹치는 사진의 라벨과 샘플을 보고 추정한 이름이다.
NAMES = ["long cargo ship", "cargo ship A", "cargo ship B", "cruise ship", "passenger ship",
         "sailboat", "fishing or work boat", "small boat", "buoy"]
BUOY = 8
# 크기순 장면 묶음 번호. 테스트는 CCTV HQ002, 검증은 HQ104, HQ101과 항구 영상 하나다. (샘플을 눈으로 확인)
TEST_GROUPS = {2, 3, 4, 6}
VALID_GROUPS = {5, 9, 13}


def source_name(path):
    """Roboflow 해시와 이전 병합 때 붙인 접두사를 뺀 원본 이름."""
    name = path.name.split(".rf.")[0]
    for prefix in ("ship-", "fleet-", "boat-"):
        if path.is_relative_to(OLD) and name.startswith(prefix):
            return name[len(prefix):]
    return name


def thumbnail(path):
    with Image.open(path) as image:
        gray = image.convert("L")
        # 검은 여백이 남으면 서로 다른 장면도 비슷하게 계산된다.
        box = gray.point(lambda v: 255 if v > 24 else 0).getbbox()
        values = np.asarray(gray.crop(box).resize((32, 32)), np.float32).ravel()
    values = values - values.mean()
    return values / (np.linalg.norm(values) + 1e-9)


def images_in(dataset, *splits):
    return [p for s in splits for p in sorted((dataset / s / "images").iterdir())]


def thumbnails(paths):
    with ThreadPoolExecutor(8) as pool:
        return torch.tensor(np.stack(list(pool.map(thumbnail, paths)))).cuda()


def scene_groups(thumbs):
    """축소 영상이 거의 같은 사진을 연결해 큰 묶음부터 돌려준다."""
    linked = thumbs @ thumbs.T > 0.9
    label = torch.arange(len(thumbs)).cuda()
    while True:
        update = torch.where(linked, label[None], len(thumbs)).amin(1)
        update = update[update]
        if (update == label).all():
            break
        label = update
    groups = defaultdict(list)
    for index, key in enumerate(label.tolist()):
        groups[key].append(index)
    return sorted(groups.values(), key=lambda g: (-len(g), g[0]))


def split_new(images):
    """같은 카메라 장면이 학습과 평가에 함께 들어가지 않도록 나눈다."""
    thumbs = thumbnails(images)
    random = Random(0)
    split = {"train": [], "valid": [], "test": []}
    for rank, group in enumerate(scene_groups(thumbs)):
        if rank in TEST_GROUPS:
            name = "test"
        elif rank in VALID_GROUPS:
            name = "valid"
        elif len(group) >= 20:
            name = "train"
        else:
            name = random.choices(("train", "valid", "test"), (75, 15, 10))[0]
        split[name] += group
    return {name: [images[i] for i in sorted(ids)] for name, ids in split.items()}


def unseen(candidates, seen):
    """seen과 내용, 원본 이름, 축소 영상이 겹치지 않고 서로도 겹치지 않는 사진만 남긴다."""
    hashes = {sha256(p.read_bytes()).digest() for p in seen}
    names = {source_name(p) for p in seen}
    own = thumbnails(candidates)
    near = (own @ thumbnails(seen).T).amax(1).tolist()
    kept, dropped = [], {"exact": 0, "name": 0, "similar": 0}
    for path, score in zip(candidates, near):
        if sha256(path.read_bytes()).digest() in hashes:
            dropped["exact"] += 1
        elif source_name(path) in names:
            dropped["name"] += 1
        elif score > 0.95:
            dropped["similar"] += 1
        else:
            kept.append(path)
            names.add(source_name(path))
    return kept, dropped


def prepare():
    require_gpu()
    if not NEW.exists():
        NEW.mkdir()
        with ZipFile(ARCHIVE) as source:
            source.extractall(NEW)
    images = images_in(NEW, "train", "valid", "test")
    if len(images) != 9021 or any(not label_of(p).is_file() for p in images):
        raise SystemExit("이미지와 라벨을 확인해 주세요.")
    split = split_new(images)
    for name, paths in split.items():
        (NEW / f"{name}.txt").write_text("".join(f"{p}\n" for p in paths))
        count = Counter(int(r.split()[0]) for p in paths for r in label_of(p).read_text().splitlines() if r.strip())
        print(f"{name} | {len(paths)}장, 클래스별 {[count[i] for i in range(len(NAMES))]}")
    (NEW / "split.yaml").write_text(yaml.safe_dump({
        "path": str(NEW), "train": "train.txt", "val": "valid.txt", "test": "test.txt",
        "nc": len(NAMES), "names": NAMES}, sort_keys=False))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    # 두 모델 모두 학습·검증에 쓰지 않은 사진만 비교에 사용한다.
    old_seen = images_in(OLD, "train", "valid")
    old_test = [p for p in images_in(OLD, "test") if not p.name.startswith("boat-")]
    for name, candidates, seen in (("general", old_test, old_seen + images), ("new", split["test"], old_seen)):
        kept, dropped = unseen(candidates, seen)
        (OUTPUT / f"{name}.txt").write_text("".join(f"{p}\n" for p in kept))
        print(f"비교용 {name} | {len(candidates)}장 중 {len(kept)}장 사용, 제외 {dropped}")


def read_list(path):
    return [Path(line) for line in path.read_text().splitlines()]


def boat_rows(image):
    """부표를 뺀 모든 라벨을 0번 클래스 박스로 바꾼다."""
    rows = []
    for line in label_of(image).read_text().splitlines():
        if not line.strip():
            continue
        cls, *values = line.split()
        if image.is_relative_to(NEW) and int(cls) == BUOY:
            continue
        if len(values) != 4:
            raise SystemExit(f"박스 형식이 아닌 라벨입니다. {label_of(image)}")
        rows.append(" ".join(["0", *values]))
    return rows


def merge():
    require_gpu()
    if MERGED.exists():
        raise SystemExit(f"이미 있습니다. {MERGED}")
    new = {name: read_list(NEW / f"{name}.txt") for name in ("train", "valid", "test")}
    everything = new["train"] + new["valid"] + new["test"]
    general = {s: [p for p in images_in(OLD, s) if not p.name.startswith("boat-")] for s in ("train", "valid")}
    compared = read_list(OUTPUT / "general.txt") + read_list(OUTPUT / "new.txt")
    old_valid, dropped = unseen(general["valid"], everything + compared)
    print(f"기존 일반 사진 valid | {len(general['valid'])}장 중 {len(old_valid)}장 사용, 제외 {dropped}")
    old_train, dropped = unseen(general["train"], everything + compared + old_valid)
    print(f"기존 일반 사진 train | {len(general['train'])}장 중 {len(old_train)}장 사용, 제외 {dropped}")
    split = {"train": new["train"] + old_train, "valid": new["valid"] + old_valid}
    for name, paths in split.items():
        output = MERGED / name
        (output / "images").mkdir(parents=True)
        (output / "labels").mkdir()
        boxes = empty = 0
        for image in paths:
            stem = f"{'new' if image.is_relative_to(NEW) else 'old'}-{image.stem}"
            rows = boat_rows(image)
            boxes, empty = boxes + len(rows), empty + (not rows)
            (output / "images" / f"{stem}{image.suffix}").hardlink_to(image)
            (output / "labels" / f"{stem}.txt").write_text("".join(f"{r}\n" for r in rows))
        print(f"{name} | {len(paths)}장, 배 {boxes}척, 배 없는 사진 {empty}장")
    (MERGED / "data.yaml").write_text(yaml.safe_dump({
        "path": str(MERGED), "train": "train/images", "val": "valid/images", "nc": 1, "names": ["boat"]},
        sort_keys=False))


def require_gpu():
    if not torch.cuda.is_available():
        raise SystemExit("CUDA GPU가 필요합니다.")
    print(torch.cuda.get_device_name(0), (torch.ones(1, device="cuda") + 1).item())


def train(epochs):
    require_gpu()
    from ultralytics import YOLO

    YOLO(str(ROOT / "yolo26n.pt")).train(
        data=str(NEW / "split.yaml"), epochs=epochs, imgsz=512, batch=8, device=0, seed=0,
        workers=4, project=str(ROOT / "runs"), name=RUN, exist_ok=False)


def train_merged(epochs):
    require_gpu()
    from ultralytics import YOLO

    YOLO(str(ROOT / "yolo26s.pt")).train(
        data=str(MERGED / "data.yaml"), epochs=epochs, imgsz=512, batch=64, device=0, seed=0,
        workers=8, project=str(ROOT / "runs"), name=MERGED_RUN, exist_ok=False)


def resume_merged():
    require_gpu()
    from ultralytics import YOLO

    YOLO(str(ROOT / "runs" / MERGED_RUN / "weights/last.pt")).train(resume=True)


def add_ships(count=2000, candidates=4000):
    """큰 배 사진(jpg)에서 겹치는 사진과 라벨 누락이 의심되는 사진을 빼고 골라 담는다."""
    require_gpu()
    from torchvision.ops import box_iou
    from ultralytics import YOLO

    if SHIPS.exists():
        raise SystemExit(f"이미 있습니다. {SHIPS}")
    model = YOLO(str(ROOT / "runs" / MERGED_RUN / "weights/best.pt"))
    dropped, chosen = Counter(), []
    with ZipFile(SHIP_ARCHIVE) as source:
        names = sorted(n for n in source.namelist() if "/images/" in n and "_jpg.rf." in n)
        names = Random(0).sample(names, candidates)
        data = [source.read(n) for n in names]
        labels = [[list(map(float, r.split())) for r in source.read(
            n.replace("/images/", "/labels/").rsplit(".", 1)[0] + ".txt").decode().splitlines() if r.strip()]
            for n in names]
    own = thumbnails([io.BytesIO(d) for d in data])
    held = read_list(OUTPUT / "general.txt") + read_list(OUTPUT / "new.txt") + images_in(MERGED, "valid")
    near = (own @ thumbnails(held).T).amax(1).tolist()
    earlier = torch.tril(own @ own.T, diagonal=-1).amax(1).tolist()
    for start in range(0, candidates, 50):
        ids = range(start, min(start + 50, candidates))
        images = [Image.open(io.BytesIO(data[i])).convert("RGB") for i in ids]
        for i, result in zip(ids, model.predict(images, device=0, imgsz=512, conf=0.5, verbose=False), strict=True):
            truth = torch.tensor([r[1:5] for r in labels[i]]).reshape(-1, 4)
            truth = torch.cat([truth[:, :2] - truth[:, 2:] / 2, truth[:, :2] + truth[:, 2:] / 2], 1)
            found = result.boxes.xyxyn.cpu()
            if not len(truth):
                dropped["라벨 없음"] += 1
            elif near[i] > 0.95 or earlier[i] > 0.95:
                dropped["비슷한 사진"] += 1
            elif len(found) and (box_iou(found, truth).amax(1) < 0.5).any():
                # 모델이 확신한 배에 맞는 라벨이 없으면 라벨 누락이나 잘못된 박스일 수 있다.
                dropped["라벨 의심"] += 1
            else:
                chosen.append(i)
    print(f"후보 {candidates}장, 제외 {dict(dropped)}, 남음 {len(chosen)}장")
    if len(chosen) < count:
        raise SystemExit("사진이 모자랍니다.")
    for part in ("images", "labels"):
        (SHIPS / "train" / part).mkdir(parents=True)
    for i in chosen[:count]:
        stem = f"ship-{Path(names[i]).stem}"
        (SHIPS / "train/images" / f"{stem}.jpg").write_bytes(data[i])
        (SHIPS / "train/labels" / f"{stem}.txt").write_text(
            "".join(" ".join(["0", *map(str, r[1:5])]) + "\n" for r in labels[i]))
    (SHIPS / "data.yaml").write_text(yaml.safe_dump({
        "train": [str(MERGED / "train/images"), str(SHIPS / "train/images")],
        "val": str(MERGED / "valid/images"), "nc": 1, "names": ["boat"]}, sort_keys=False))
    print(f"추가 | {count}장, 배 {sum(len(labels[i]) for i in chosen[:count])}척")


def train_ships(epochs):
    """비교 대상인 boat-merged-s와 데이터만 다르고 나머지 설정은 같다."""
    require_gpu()
    from ultralytics import YOLO

    YOLO(str(ROOT / "yolo26s.pt")).train(
        data=str(SHIPS / "data.yaml"), epochs=epochs, imgsz=512, batch=64, device=0, seed=0,
        workers=8, project=str(ROOT / "runs"), name=SHIPS_RUN, exist_ok=False)


def train_ships_640(epochs):
    """boat-merged-ships-s와 이미지 크기, 학습 횟수만 다르다. 원본이 512라 640은 확대한 크기다.

    optimizer=auto는 총 반복이 1만 번을 넘으면 MuSGD로 바뀌므로, 50번 학습 때 자동으로 정해진 값을 그대로 적는다.
    """
    require_gpu()
    from ultralytics import YOLO

    YOLO(str(ROOT / "yolo26s.pt")).train(
        data=str(SHIPS / "data.yaml"), epochs=epochs, imgsz=640, batch=64, device=0, seed=0,
        optimizer="AdamW", lr0=0.002, momentum=0.9, warmup_bias_lr=0.0,
        workers=8, project=str(ROOT / "runs"), name=LARGE_RUN, exist_ok=False)


def label_of(image):
    return image.parent.parent / "labels" / f"{image.stem}.txt"


def ground_truth(image):
    rows = [list(map(float, r.split())) for r in label_of(image).read_text().splitlines() if r.strip()]
    if image.is_relative_to(NEW):
        rows = [r for r in rows if int(r[0]) != BUOY]
    boxes = torch.tensor([r[1:5] for r in rows]).reshape(-1, 4)
    return torch.cat([boxes[:, :2] - boxes[:, 2:] / 2, boxes[:, :2] + boxes[:, 2:] / 2], 1)


def evaluate(weights, images, skip_buoy, imgsz=512):
    """선종을 무시한 배 위치 AP와 신뢰도 0.25에서의 정밀도·재현율."""
    from torchvision.ops import box_iou, nms
    from ultralytics import YOLO
    from ultralytics.utils.metrics import ap_per_class

    model = YOLO(str(weights))
    keep = [i for i in model.names if not (skip_buoy and i == BUOY)]
    levels = torch.linspace(0.5, 0.95, 10)
    correct, scores, total = [], [], 0
    for start in range(0, len(images), 32):
        batch = images[start:start + 32]
        results = model.predict([str(p) for p in batch], device=0, imgsz=imgsz, conf=0.001, batch=32,
                                classes=keep, max_det=300, verbose=False)
        for path, result in zip(batch, results, strict=True):
            truth = ground_truth(path)
            total += len(truth)
            boxes, conf = result.boxes.xyxyn.cpu(), result.boxes.conf.cpu()
            order = nms(boxes * 512, conf, 0.7)
            boxes, conf = boxes[order], conf[order]
            hit = torch.zeros(len(boxes), len(levels), dtype=torch.bool)
            if len(truth) and len(boxes):
                iou = box_iou(boxes, truth)
                for j, level in enumerate(levels):
                    free = iou.clone()
                    for i in range(len(boxes)):
                        value, best = free[i].max(0)
                        if value >= level:
                            hit[i, j] = True
                            free[:, best] = -1
            correct.append(hit)
            scores.append(conf)
    correct, scores = torch.cat(correct).numpy(), torch.cat(scores).numpy()
    ap = ap_per_class(correct, scores, np.zeros(len(scores)), np.zeros(total))[5][0]
    chosen = scores >= 0.25
    tp = int(correct[chosen, 0].sum())
    return [len(images), total, ap[0], ap.mean(), tp / max(int(chosen.sum()), 1), tp / total]


def compare():
    require_gpu()
    rows = []
    groups = {"general": OUTPUT / "general.txt", "general-fixed": FIXED, "new": OUTPUT / "new.txt"}
    for group, listing in groups.items():
        if not listing.is_file():
            continue
        images = read_list(listing)
        for run in ("combined-extended", RUN, MERGED_RUN, SHIPS_RUN, LARGE_RUN):
            if not (ROOT / "runs" / run / "weights/best.pt").is_file():
                continue
            row = [group, run, *evaluate(ROOT / "runs" / run / "weights/best.pt", images, run == RUN,
                                         640 if run == LARGE_RUN else 512)]
            print(row)
            rows.append(row)
    with (OUTPUT / "metrics.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["test_set", "model", "images", "ships", "AP50", "AP50-95", "precision", "recall"])
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("prepare", "train", "merge", "train-merged", "resume-merged", "add-ships", "train-ships", "train-ships-640", "compare"))
    parser.add_argument("--epochs", type=int, default=50)
    args = parser.parse_args()
    if args.step == "train":
        train(args.epochs)
    elif args.step == "train-merged":
        train_merged(args.epochs)
    elif args.step == "train-ships":
        train_ships(args.epochs)
    elif args.step == "train-ships-640":
        train_ships_640(args.epochs)
    else:
        {"prepare": prepare, "merge": merge, "resume-merged": resume_merged, "add-ships": add_ships, "compare": compare}[args.step]()
