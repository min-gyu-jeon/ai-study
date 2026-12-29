"""Compare vessel localization on the original and extended held-out sets."""
import csv
from pathlib import Path

import torch
import yaml
from torchvision.ops import box_iou
from ultralytics import YOLO


ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs"
MODELS = ("ships", "boat-2", "combined", "combined-extended")


def evaluate(model, config, images, output, name):
    metrics = model.val(data=str(config), split="test", device=0, single_cls=True,
                        imgsz=512, workers=0, batch=8, plots=False, verbose=False,
                        project=str(output), name=name)
    predictions = model.predict([str(p) for p in images], device=0, imgsz=512,
                                conf=0.25, agnostic_nms=True, verbose=False, stream=True)
    tp = fp = fn = 0
    for result in predictions:
        path = Path(result.path)
        label = path.parent.parent / "labels" / f"{path.stem}.txt"
        gt = torch.tensor([list(map(float, row.split()[1:])) for row in label.read_text().splitlines()
                           if row.strip()], device="cuda").reshape(-1, 4)
        xy, half = gt[:, :2], gt[:, 2:] / 2
        scores = box_iou(result.boxes.xyxyn, torch.cat([xy - half, xy + half], dim=1))
        hits = 0
        for index in result.boxes.conf.argsort(descending=True).tolist():
            if not len(gt):
                break
            best = scores[index].argmax()
            if scores[index, best] >= 0.5:
                hits += 1
                scores[:, best] = -1
        tp += hits
        fp += len(result.boxes) - hits
        fn += len(gt) - hits
    if tp + fn != int(metrics.nt_per_class.sum()):
        raise ValueError(f"Label count mismatch for {name}")
    return [len(images), tp + fn, metrics.box.map50, metrics.box.map,
            tp / max(tp + fp, 1), tp / max(tp + fn, 1),
            2 * tp / max(2 * tp + fn + fp, 1), tp, fp, fn]


def main():
    if not torch.cuda.is_available():
        raise SystemExit("CUDA GPU가 필요합니다.")
    print(torch.cuda.get_device_name(0), torch.ones(1, device="cuda") + 1)
    output = RUNS / "model-comparison-4"
    output.mkdir(exist_ok=True)
    configs = {name: Path(yaml.safe_load((RUNS / run / "args.yaml").read_text())["data"])
               for name, run in zip(("Ships", "Boat", "All", "Extended"), MODELS)}
    full = configs["Extended"]
    fleet = sorted((full.parent / "test/images").glob("fleet-*"))
    listing = output / "fleet.txt"
    listing.write_text("".join(f"{p}\n" for p in fleet))
    config = yaml.safe_load(full.read_text())
    config.update(path=str(full.parent), test=str(listing))
    configs["Fleet"] = output / "fleet.yaml"
    configs["Fleet"].write_text(yaml.safe_dump(config))
    rows = []
    for run in MODELS:
        model = YOLO(str(RUNS / run / "weights/best.pt"))
        for group, path in configs.items():
            images = fleet if group == "Fleet" else sorted((path.parent / "test/images").glob("*.jpg"))
            row = [run, group, *evaluate(model, path, images, output, f"{run}-{group}")]
            print("RESULT", row)
            rows.append(row)
    with (output / "metrics.csv").open("w") as file:
        writer = csv.writer(file)
        writer.writerow(["model", "test_set", "images", "objects", "AP50", "AP50-95",
                         "precision_conf025", "recall_conf025", "F1_conf025", "TP", "FP", "FN"])
        writer.writerows(rows)
    metrics = model.val(data=str(full), split="test", device=0, imgsz=512, batch=8,
                        workers=0, plots=False, project=str(output), name="ship-types")
    with (output / "classes.csv").open("w") as file:
        writer = csv.writer(file)
        writer.writerow(["class", "objects", "AP50", "AP50-95"])
        for index, cls in enumerate(metrics.ap_class_index):
            writer.writerow([model.names[cls], metrics.nt_per_class[cls], *metrics.class_result(index)[2:]])


if __name__ == "__main__":
    main()
