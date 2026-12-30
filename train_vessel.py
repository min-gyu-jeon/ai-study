"""교각 선박 탐지에 사용한 YOLO26s 학습과 추가 학습.

python train_vessel.py vessel --epochs 50
python train_vessel.py vessel-janghang
python train_vessel.py cctv-janghang
"""
import argparse
import csv
from pathlib import Path

import torch
import yaml
from ultralytics import YOLO

from train_boat_model import LARGE_RUN, ROOT, require_gpu


def mixed_data(use_cctv):
    """선박 후보 사진만 추가하고 원본 학습·검증 자료는 보존한다."""
    candidates = ROOT / "data/aihub-175/yolo"
    folder = ROOT / "data" / ("boat-janghang" if use_cctv else "vessel-janghang")
    folder.mkdir(parents=True, exist_ok=True)
    with (candidates / "candidates.csv").open() as file:
        rows = list(csv.DictReader(file))
    if use_cctv:
        data = yaml.safe_load((ROOT / "data/boat-merged-ships/data.yaml").read_text())
        data["val"] = [data["val"]]
    else:
        data = yaml.safe_load((ROOT / "data/vessel-merged/data.yaml").read_text())
        data["path"] = str(ROOT / "data/vessel-merged")
        data["train"] = [data["train"]]
    data["names"] = ["vessel"]
    for split in (("train", "val") if use_cctv else ("train",)):
        images = [candidates / split / "images" / row["filename"] for row in rows if row["yolo_split"] == split]
        if not images or not all(image.is_file() for image in images):
            raise FileNotFoundError(f"장항 {split} 사진을 확인하세요.")
        listing = folder / f"janghang-{split}.txt"
        listing.write_text("".join(f"{image}\n" for image in images))
        data[split].append(str(listing))
    path = folder / "data.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return path


def verify_device(trainer):
    if trainer.device.type != "cuda" or not next(trainer.model.parameters()).is_cuda:
        raise RuntimeError("GPU 학습을 확인할 수 없습니다.")
    print("GPU", trainer.device, torch.cuda.memory_allocated())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", choices=["vessel", "vessel-janghang", "cctv-janghang"])
    parser.add_argument("--epochs", type=int)
    args = parser.parse_args()
    require_gpu()
    use_cctv = args.run == "cctv-janghang"
    if args.run == "vessel":
        weights = ROOT / "yolo26s.pt"
        data = ROOT / "data/vessel-merged/data.yaml"
        name = "vessel-merged-s"
        settings = {"epochs": 50}
    else:
        source = LARGE_RUN if use_cctv else "detect/runs/vessel-merged-s"
        weights = ROOT / "runs" / source / "weights/best.pt"
        data = mixed_data(use_cctv)
        name = "boat-janghang-s-640-finetune" if use_cctv else "vessel-merged-s-janghang"
        settings = dict(epochs=12, optimizer="AdamW", lr0=0.0002, lrf=0.1, momentum=0.9,
                        warmup_epochs=1, warmup_bias_lr=0.0, patience=0)
    if args.epochs is not None:
        settings["epochs"] = args.epochs
    model = YOLO(str(weights))
    model.add_callback("on_train_start", verify_device)
    model.train(data=str(data), imgsz=640 if use_cctv else 960, batch=32 if use_cctv else 16,
                device=0, workers=8, seed=0, project=str(ROOT / "runs"), name=name, exist_ok=False, **settings)


if __name__ == "__main__":
    main()
