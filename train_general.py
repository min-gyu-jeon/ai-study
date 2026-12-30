"""일반 사진 점수를 올리기 위한 비교 실험. COCO 원본 배 사진을 더하고 뽑는 비율과 증강을 바꿔 본다.

.venv-ships/bin/python train_general.py build        # 학습·검증·최종 시험 데이터 만들기 (GPU 사용 안 함)
.venv-ships/bin/python train_general.py start        # 검증 점수로 공통 출발 모델 고르기
.venv-ships/bin/python train_general.py exp --number 1   # 실험 1, 2, 3
.venv-ships/bin/python train_general.py run          # 출발 모델 선택부터 실험 3까지 차례로
.venv-ships/bin/python train_general.py final --group exam   # 정한 모델의 최종 비교
"""
import argparse
import csv
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import coco_boats as coco

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data/boat-general"
MERGED = ROOT / "data/boat-merged"
OUTPUT = ROOT / "runs/boat-general"
STARTS = ("boat-merged-s", "boat-merged-ships-s", "boat-merged-ships-s-640-e100")
SIZE, EPOCH_IMAGES, EPOCHS, BATCH = 640, 10240, 12, 32
# 검수 중 배가 아니거나 장식·그림인 것을 확인한 사진. (검수 시트의 신규 N번호, 기존 #번호)
BAD_NEW, BAD_OLD = (1, 3, 32, 53, 55), (202,)
SMOOTH = dict(mosaic=0.0, close_mosaic=0, scale=0.2, translate=0.05)
SAME = dict(mosaic=1.0, close_mosaic=4, scale=0.5, translate=0.1)
EXPERIMENTS = {1: ("uniform", SAME), 2: ("half", SAME), 3: ("half", SMOOTH)}


def run_name(number):
    return f"boat-general-exp{number}"


def similar(paths, others, level=0.95):
    """축소 영상이 거의 같은 사진이 others에 있는지."""
    from train_boat_model import thumbnail
    with ThreadPoolExecutor(8) as pool:
        a, b = (np.stack(list(pool.map(thumbnail, x))) for x in (paths, others))
    return (a @ b.T).max(1) > level


def decisions():
    """검증 라벨 검수 결과: V번호 -> 삭제할 상자 번호 집합, 제외면 None."""
    result = {}
    for line in (coco.HOME / "review/valid-decisions.txt").read_text().splitlines():
        if line and not line.startswith("#"):
            number, *marks = line.split()
            assert number not in result, number
            result[number] = None if marks == ["?"] else {-int(m) for m in marks}
    return result


def build():
    if DATA.exists():
        raise SystemExit(f"이미 있습니다. {DATA}")
    truth, mine = coco.official(), coco.local()
    key = json.loads((coco.HOME / "review/key.json").read_text())
    review = json.loads((coco.HOME / "review/valid.json").read_text())
    drop = decisions()
    assert set(drop) <= set(review)

    def official_boxes(number):
        return np.array(truth[number]["boxes"]).reshape(-1, 4)

    valid = {}
    for name, (number, boxes) in review.items():
        gone = drop.get(name, set())
        if gone is not None:
            assert all(1 <= i <= len(boxes) for i in gone), name
            valid[number] = np.array([b for i, b in enumerate(boxes, 1) if i not in gone]).reshape(-1, 4)
    used = coco.everything_used()
    fresh = [i for i, t in truth.items() if i not in used and coco.original(i).is_file()]
    exam = [i for i in fresh if truth[i]["split"] == "val" and not truth[i]["crowd"]]
    added = [i for i in fresh if truth[i]["split"] == "train" and not truth[i]["crowd"]]
    bad = {key["new"][i] for i in BAD_NEW} | {row[1] for row in key["pick"] if row[0] in BAD_OLD}
    train = {i: coco.union(coco.to_original(coco.read_boxes(p), truth[i]["size"]), official_boxes(i))
             for i, p in mine["train"].items() if not truth[i]["crowd"]}
    train.update({i: official_boxes(i) for i in added})
    # 검증·평가 사진과 거의 같은 장면이면 학습에서 뺀다.
    general = [Path(x) for x in (ROOT / "data/general-review/general-fixed.txt").read_text().splitlines()]
    held = [coco.original(i) for i in [*mine["valid"], *mine["general"], *exam]] + general
    order = list(train)
    close = similar([coco.original(i) for i in order], held)
    near = {i for i, hit in zip(order, close) if hit}
    empty = {i for i, boxes in train.items() if not len(boxes)}
    train = {i: b for i, b in train.items() if i not in near | bad | empty}
    # 최종 시험 사진은 검증·기존 학습 사진과도 겹치지 않아야 한다.
    old = [p for s in ("train", "valid") for p in sorted((MERGED / s / "images").iterdir())]
    exam = [i for i, hit in zip(exam, similar([coco.original(i) for i in exam], old)) if not hit]
    sets = {"coco": train, "valid": valid, "exam": {i: official_boxes(i) for i in exam}}
    # 일반 평가 사진 중 COCO 사진은 같은 라벨을 원본 좌표로 옮겨 원본으로도 평가한다.
    fixed = {n: p for n, p in mine["general"].items() if p in set(general)}
    sets["general"] = {n: coco.to_original(coco.read_boxes(p), truth[n]["size"]) for n, p in fixed.items()}
    for name, items in sets.items():
        for part in ("images", "labels"):
            (DATA / name / part).mkdir(parents=True)
        for number, boxes in items.items():
            w, h = truth[number]["size"]
            (DATA / name / "images" / f"{number:012d}.jpg").hardlink_to(coco.original(number))
            rows = [f"0 {(x1 + x2) / 2 / w:.6f} {(y1 + y2) / 2 / h:.6f} {(x2 - x1) / w:.6f} {(y2 - y1) / h:.6f}\n"
                    for x1, y1, x2, y2 in boxes]
            (DATA / name / "labels" / f"{number:012d}.txt").write_text("".join(rows))
        print(f"{name} | {len(items)}장, 배 {sum(map(len, items.values()))}척")
    others = [p for p in sorted((MERGED / "train/images").iterdir()) if not coco.FLEET.search(p.name)]
    lists = {"train": sorted((DATA / "coco/images").iterdir()) + others,
             "valid-new": [p for p in sorted((MERGED / "valid/images").iterdir()) if p.name.startswith("new-")],
             "valid-general": sorted((DATA / "valid/images").iterdir()),
             "exam": sorted((DATA / "exam/images").iterdir()),
             "general": sorted((DATA / "general/images").iterdir())
             + [p for p in general if not coco.FLEET.search(p.name)]}
    lists["valid"] = lists["valid-general"] + lists["valid-new"]
    for name, paths in lists.items():
        (DATA / f"{name}.txt").write_text("".join(f"{p}\n" for p in paths))
        print(f"{name}.txt | {len(paths)}장")
    (DATA / "data.yaml").write_text(f"path: {DATA}\ntrain: train.txt\nval: valid.txt\nnc: 1\nnames: [boat]\n")
    print(f"비슷해서 뺀 사진 {len(near)}장, 잘못 확인된 사진 {len(bad)}장, 배 없는 사진 {len(empty)}장, 나머지 학습 {len(others)}장")


class EpochSampler:
    """에폭마다 정해진 수의 사진을 뽑는다. half는 절반을 COCO 사진에서 뽑는다.

    mode가 ({묶음: 장수}, 묶음을 정하는 함수)이면 묶음마다 정한 수만큼 뽑는다.
    """

    def __init__(self, files, mode):
        if isinstance(mode, tuple):
            mix, group_of = mode
            groups = np.array([group_of(f) for f in files])
            self.pools, self.needs = [np.flatnonzero(groups == k) for k in mix], list(mix.values())
            self.inside, self.current = groups == "coco", 0
            assert all(map(len, self.pools)), [len(p) for p in self.pools]
            return
        inside = np.array([Path(f).is_relative_to(DATA / "coco") for f in files])
        self.pools = [np.arange(len(files))] if mode == "uniform" else [np.flatnonzero(inside), np.flatnonzero(~inside)]
        self.inside, self.current, self.needs = inside, 0, [EPOCH_IMAGES // len(self.pools)] * len(self.pools)

    def __len__(self):
        return sum(self.needs)

    def pick(self, epoch):
        rng = np.random.default_rng([0, epoch])
        chosen = [np.concatenate([rng.permutation(p) for _ in range(-(-need // len(p)))])[:need]
                  for p, need in zip(self.pools, self.needs)]
        return rng.permutation(np.concatenate(chosen))

    def __iter__(self):
        ids = self.pick(self.current)
        self.current += 1
        return iter(ids.tolist())


def make_trainer(mode):
    from ultralytics.data.build import InfiniteDataLoader
    from ultralytics.models.yolo.detect import DetectionTrainer

    class Trainer(DetectionTrainer):
        def get_dataloader(self, dataset_path, batch_size=16, rank=0, mode="train"):
            loader = super().get_dataloader(dataset_path, batch_size, rank, mode)
            if mode != "train":
                return loader
            sampler = EpochSampler(loader.dataset.im_files, self.sampling)
            new = InfiniteDataLoader(
                dataset=loader.dataset, batch_size=batch_size, sampler=sampler, num_workers=loader.num_workers,
                prefetch_factor=loader.prefetch_factor, pin_memory=loader.pin_memory, collate_fn=loader.collate_fn,
                worker_init_fn=loader.worker_init_fn, generator=loader.generator,
                multiprocessing_context=loader.multiprocessing_context)
            plain = new.reset

            def reset():
                plain()
                sampler.current = self.epoch  # 미리 뽑아 둔 다음 에폭을 버리고 현재 에폭부터 다시 뽑는다.
            new.reset = reset
            first = sampler.pick(0)
            print(f"학습 사진 {len(loader.dataset)}장, 에폭당 {len(new)}배치, 첫 에폭 COCO {sampler.inside[first].sum()}장")
            return new
    Trainer.sampling = mode
    return Trainer


def experiment(number):
    from train_boat_model import require_gpu
    require_gpu()
    from ultralytics import YOLO

    sampling, augment = EXPERIMENTS[number]
    start = json.loads((OUTPUT / "start.json").read_text())["start"]
    print(f"실험 {number}: 출발 {start}, 추출 {sampling}, 증강 {augment}")
    YOLO(str(ROOT / "runs" / start / "weights/best.pt")).train(
        trainer=make_trainer(sampling), data=str(DATA / "data.yaml"), epochs=EPOCHS, imgsz=SIZE, batch=BATCH, device=0,
        seed=0, deterministic=True, patience=0, optimizer="AdamW", lr0=0.0002, lrf=0.1, momentum=0.9,
        warmup_epochs=1, warmup_bias_lr=0.0, workers=8, project=str(ROOT / "runs"), name=run_name(number),
        exist_ok=False, **augment)


def predict(weights, listing, size=SIZE):
    """사진별 (맞음[박스,10], 신뢰도, 정답 크기, 신뢰도 .25에서 찾은 정답)."""
    import torch
    from torchvision.ops import box_iou, nms
    from ultralytics import YOLO
    from train_boat_model import ground_truth

    model, images = YOLO(str(weights)), [Path(x) for x in listing.read_text().splitlines()]
    levels, out = torch.linspace(0.5, 0.95, 10), []

    def greedy(iou, level):
        free, hit, found = iou.clone(), torch.zeros(len(iou), dtype=torch.bool), torch.zeros(iou.shape[1], dtype=torch.bool)
        for i in range(len(iou)) if iou.shape[1] else ():
            value, best = free[i].max(0)
            if value >= level:
                hit[i], found[best] = True, True
                free[:, best] = -1
        return hit, found
    for start in range(0, len(images), 32):
        batch = images[start:start + 32]
        results = model.predict([str(p) for p in batch], device=0, imgsz=size, conf=0.001, batch=32, max_det=300,
                                verbose=False)
        for path, result in zip(batch, results, strict=True):
            truth = ground_truth(path)
            boxes, conf = result.boxes.xyxyn.cpu(), result.boxes.conf.cpu()
            order = nms(boxes * 512, conf, 0.7)
            boxes, conf = boxes[order], conf[order]
            iou = box_iou(boxes, truth)
            hits = torch.stack([greedy(iou, level)[0] for level in levels], 1)
            h, w = result.orig_shape
            side = ((truth[:, 2:] - truth[:, :2]) * torch.tensor([w, h]) / max(w, h) * 512).prod(1).sqrt()
            out.append((hits.numpy(), conf.numpy(), side.numpy(), greedy(iou[conf >= 0.25], 0.5)[1].numpy()))
    return out


class Scores:
    def __init__(self, parts):
        self.parts = parts
        self.hits = np.concatenate([p[0] for p in parts])
        self.conf = np.concatenate([p[1] for p in parts])
        self.owner = np.repeat(np.arange(len(parts)), [len(p[1]) for p in parts])
        self.truths = np.array([len(p[2]) for p in parts])
        order = np.argsort(-self.conf, kind="stable")
        self.hits, self.conf, self.owner = self.hits[order], self.conf[order], self.owner[order]

    def ap(self, weight=None):
        """IoU .50~.95의 AP. ultralytics와 같은 101점 방식. weight는 사진별 반복 횟수."""
        weight = np.ones(len(self.parts)) if weight is None else weight
        w = weight[self.owner]
        total, n, grid, result = (weight * self.truths).sum(), np.cumsum(w), np.linspace(0, 1, 101), []
        for j in range(self.hits.shape[1]):
            tp = np.cumsum(w * self.hits[:, j])
            precision = np.append(tp / np.maximum(n, 1e-9), 0.0)
            best = np.maximum.accumulate(precision[::-1])[::-1]
            result.append(best[np.searchsorted(tp / total, grid)].mean())
        return np.array(result)

    def row(self):
        ap, chosen = self.ap(), self.conf >= 0.25
        tp = self.hits[chosen, 0].sum()
        side, found = (np.concatenate([p[k] for p in self.parts]) for k in (2, 3))
        small = (side >= 8) & (side < 32)
        return {"images": len(self.parts), "ships": int(self.truths.sum()), "AP50": ap[0], "AP50-95": ap.mean(),
                "precision": tp / max(chosen.sum(), 1), "recall": tp / self.truths.sum(),
                "small": int(small.sum()), "small_recall": found[small].mean() if small.any() else float("nan")}


def gain(new, old, times=2000):
    """AP50-95 차이와 사진 단위로 짝지어 다시 뽑은 95% 구간."""
    n, rng = len(new.parts), np.random.default_rng(0)
    counts = [np.bincount(rng.integers(0, n, n), minlength=n).astype(float) for _ in range(times)]
    with ThreadPoolExecutor(8) as pool:
        diff = list(pool.map(lambda c: new.ap(c).mean() - old.ap(c).mean(), counts))
    return new.ap().mean() - old.ap().mean(), *np.percentile(diff, [2.5, 97.5])


def report(name, weights, groups, size=SIZE):
    """모델 하나를 여러 사진 묶음으로 평가하고 표에 덧붙인다."""
    scores, table = {}, OUTPUT / "metrics.csv"
    for group in groups:
        listing = ROOT / "data/general-review/general-fixed.txt" if group == "general-copies" else \
            DATA / f"{group}.txt"
        scores[group] = Scores(predict(weights, listing, size))
        row = {"model": name, "group": group, **scores[group].row()}
        print("  ".join(f"{k} {v:.4f}" if isinstance(v, float) else f"{k} {v}" for k, v in row.items()), flush=True)
        fresh = not table.exists()
        with table.open("a", newline="") as file:
            writer = csv.DictWriter(file, row)
            if fresh:
                writer.writeheader()
            writer.writerow(row)
    return scores


VALID = ("valid-general", "valid-new")


def choose_start():
    from train_boat_model import require_gpu
    require_gpu()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    scores = {n: report(n, ROOT / "runs" / n / "weights/best.pt", VALID) for n in STARTS}
    value = {n: [s[g].ap().mean() for g in VALID] for n, s in scores.items()}
    top = max(v[1] for v in value.values())
    start = max((n for n in value if value[n][1] >= top - 0.01), key=lambda n: value[n][0])
    (OUTPUT / "start.json").write_text(json.dumps({"start": start, "scores": value}, indent=1))
    print("출발 모델:", start)


def judge(name, scores, base_name, base):
    change, low, high = gain(scores[VALID[0]], base[VALID[0]])
    new = scores[VALID[1]].ap().mean() - base[VALID[1]].ap().mean()
    ok = bool(change >= 0.01 and low > 0 and new >= -0.01)
    text = (f"{name} - {base_name}: 일반 {change * 100:+.2f}%p (95% {low * 100:+.2f}~{high * 100:+.2f}), "
            f"새 데이터 {new * 100:+.2f}%p, {'기준 통과' if ok else '기준 미달'}")
    print(text, flush=True)
    with (OUTPUT / "judge.txt").open("a") as file:
        file.write(text + "\n")
    return change, new


def run():
    """학습은 새 프로세스에서 돌려 GPU 메모리를 비우고, 끝날 때마다 검증 점수로 비교한다."""
    if not (OUTPUT / "start.json").exists():
        choose_start()
    start = json.loads((OUTPUT / "start.json").read_text())["start"]
    base = {g: Scores(predict(ROOT / "runs" / start / "weights/best.pt", DATA / f"{g}.txt")) for g in VALID}
    done = {}
    for number in EXPERIMENTS:
        subprocess.run([sys.executable, __file__, "exp", "--number", str(number)], check=True)
        done[number] = report(run_name(number), ROOT / "runs" / run_name(number) / "weights/last.pt", VALID)
        judge(run_name(number), done[number], start, base)
        if number > 1:
            change, new = judge(run_name(number), done[number], run_name(number - 1), done[number - 1])
            if number == 2 and (change < 0 or new < -0.01):
                print("실험 2가 실험 1보다 나빠 계획대로 실험 3을 생략합니다.", flush=True)
                break


FINAL = {"general-copies": ROOT / "data/general-review/general-fixed.txt", "general": DATA / "general.txt",
         "cctv": ROOT / "runs/boat-model-v1-comparison/new.txt", "exam": DATA / "exam.txt"}


def final(group, name="boat-general-exp1"):
    """검증으로 정한 모델과 출발 모델을 고를 때 쓰지 않은 사진으로 비교한다. exam은 한 번만 본다."""
    from train_boat_model import require_gpu
    require_gpu()
    output = OUTPUT / f"final-{group}.json"
    if output.exists():
        raise SystemExit(f"이미 평가했습니다. {output}")
    start = json.loads((OUTPUT / "start.json").read_text())["start"]
    old, new = ROOT / "runs" / start / "weights/best.pt", ROOT / "runs" / name / "weights/last.pt"
    scores = {"기존 512": Scores(predict(old, FINAL[group], 512)), "기존 640": Scores(predict(old, FINAL[group])),
              "새 모델 640": Scores(predict(new, FINAL[group]))}
    result = {k: {a: float(b) for a, b in s.row().items()} for k, s in scores.items()}
    for k in ("기존 512", "기존 640"):
        result[f"차이: 새 모델 - {k}"] = [float(x) for x in gain(scores["새 모델 640"], scores[k])]
    output.write_text(json.dumps(result, ensure_ascii=False, indent=1))
    for k, v in result.items():
        print(group, k, {a: round(b, 4) for a, b in v.items()} if isinstance(v, dict) else [round(x, 4) for x in v])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("build", "start", "exp", "run", "final"))
    parser.add_argument("--group", choices=tuple(FINAL))
    parser.add_argument("--number", type=int, choices=tuple(EXPERIMENTS))
    args = parser.parse_args()
    if args.step == "exp":
        experiment(args.number)
    elif args.step == "final":
        final(args.group)
    else:
        {"build": build, "start": choose_start, "run": run}[args.step]()
