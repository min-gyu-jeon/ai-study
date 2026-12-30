"""비교용 일반 사진의 라벨을 검수한다. 원본 라벨은 바꾸지 않고 data/general-review에만 쓴다.

.venv-ships/bin/python review_labels.py prepare   # 검수 시트 만들기 (GPU)
python3 review_labels.py status [--watch]         # 진행 상황과 남은 시간
.venv-ships/bin/python review_labels.py apply     # 판정을 반영한 새 라벨 만들기

판정은 decisions/*.txt에 한 줄에 한 장씩 적는다.
  12 ok              그대로 둠
  12 -1 2=b +c       1번 삭제, 2번을 제안 b로 교체, 제안 c 추가
  12 +[5,10,40,60]   시트 사진 기준 %로 박스 추가 (x1,y1,x2,y2)
  12 ?               사람이 확인해야 함 (다른 판정과 함께 쓸 수 있음)
"""
import argparse
import json
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOME = ROOT / "data/general-review"
LIST = ROOT / "runs/boat-model-v1-comparison/general.txt"
TOKEN = re.compile(r"ok|\?|-\d+|\d+=[a-z]|\+[a-z]|\d+=\[[\d.,]+\]|\+\[[\d.,]+\]")


def label_of(image):
    return image.parent.parent / "labels" / f"{image.stem}.txt"


def corners(image):
    rows = [list(map(float, r.split()[1:5])) for r in label_of(image).read_text().splitlines() if r.strip()]
    return [[x - w / 2, y - h / 2, x + w / 2, y + h / 2] for x, y, w, h in rows]


def prepare():
    import numpy as np
    import torch
    from PIL import Image, ImageDraw
    from torchvision.ops import box_iou
    from ultralytics import YOLO

    if not torch.cuda.is_available():
        raise SystemExit("CUDA GPU가 필요합니다.")
    print(torch.cuda.get_device_name(0), (torch.ones(1, device="cuda") + 1).item())
    images = [Path(line) for line in LIST.read_text().splitlines()]
    (HOME / "sheets").mkdir(parents=True)
    (HOME / "decisions").mkdir()
    # 비교 대상 모델의 예측을 정답으로 쓰면 그 모델이 유리해지므로, 따로 공개된 COCO 모델로 제안 박스를 만든다.
    model = YOLO(str(HOME / "yolo26x.pt"))
    items = []
    for start in range(0, len(images), 16):
        batch = images[start:start + 16]
        results = model.predict([str(p) for p in batch], device=0, imgsz=640, conf=0.2, classes=[8],
                                iou=0.6, verbose=False)
        for path, result in zip(batch, results, strict=True):
            truth, found = corners(path), result.boxes.xyxyn.cpu()
            iou = box_iou(found, torch.tensor(truth).reshape(-1, 4)) if truth else torch.zeros(len(found), 1)
            extra = [found[k].tolist() for k in range(len(found)) if iou[k].max() < 0.8][:26]
            gray = np.asarray(Image.open(path).convert("L"))
            rows, cols = np.where((gray > 24).mean(1) > 0.02)[0], np.where((gray > 24).mean(0) > 0.02)[0]
            crop = [cols[0] / gray.shape[1], rows[0] / gray.shape[0],
                    (cols[-1] + 1) / gray.shape[1], (rows[-1] + 1) / gray.shape[0]]
            items.append({"image": str(path), "truth": truth, "extra": extra, "crop": [float(v) for v in crop]})
    # 의견이 갈리는 사진과 박스가 많은 사진을 크게 본다.
    order = sorted(range(len(items)), key=lambda i: (bool(items[i]["extra"]) or len(items[i]["truth"]) > 3, i))
    items = [items[i] for i in order]
    easy = sum(not (x["extra"] or len(x["truth"]) > 3) for x in items)
    pages = [range(s, min(s + 20, easy)) for s in range(0, easy, 20)]
    pages += [range(s, min(s + 9, len(items))) for s in range(easy, len(items), 9)]
    for number, page in enumerate(pages):
        columns, size = (5, 320) if page[0] < easy else (3, 530)
        sheet = Image.new("RGB", (columns * size, -(-len(page) // columns) * size), "white")
        for place, index in enumerate(page):
            item = items[index]
            x1, y1, x2, y2 = item["crop"]
            image = Image.open(item["image"]).convert("RGB")
            width, height = image.size
            image = image.crop((int(x1 * width), int(y1 * height), int(x2 * width), int(y2 * height)))
            scale = min((size - 4) / image.width, (size - 18) / image.height)
            image = image.resize((int(image.width * scale), int(image.height * scale)))
            draw = ImageDraw.Draw(image)
            groups = [(item["truth"], "lime", lambda n: str(n + 1)), (item["extra"], "orange", lambda n: chr(97 + n))]
            for boxes, color, name in groups:
                for n, box in enumerate(boxes):
                    a = [(box[0] - x1) / (x2 - x1) * image.width, (box[1] - y1) / (y2 - y1) * image.height,
                         (box[2] - x1) / (x2 - x1) * image.width, (box[3] - y1) / (y2 - y1) * image.height]
                    draw.rectangle(a, outline=color, width=2 if color == "lime" else 1)
                    tx = a[0] + 2 if color == "lime" else max(a[2] - 9, 0)
                    ty = min(max(a[1], 0), image.height - 12)
                    draw.rectangle([tx - 1, ty, tx + 8, ty + 11], fill="black")
                    draw.text((tx, ty), name(n), fill=color)
            left, top = place % columns * size, place // columns * size
            sheet.paste(image, (left, top + 14))
            ImageDraw.Draw(sheet).text((left + 2, top + 1), f"#{index}", fill="black")
        sheet.save(HOME / "sheets" / f"{number:02d}.jpg", quality=90)
    (HOME / "items.json").write_text(json.dumps(
        {"started": time.time(), "pages": [[p[0], p[-1]] for p in pages], "items": items}))
    print(f"{len(items)}장, 시트 {len(pages)}장 (간단 {easy}장)")


def decisions():
    found = {}
    for path in sorted((HOME / "decisions").glob("*.txt")):
        for line in path.read_text().splitlines():
            if line.strip():
                index, *tokens = line.split()
                if not tokens or not all(TOKEN.fullmatch(t) for t in tokens):
                    raise SystemExit(f"잘못된 판정입니다. {path.name}: {line}")
                found[int(index)] = tokens
    return found


def status():
    if not (HOME / "items.json").is_file():
        print("검수 준비 중입니다.")
        return
    data = json.loads((HOME / "items.json").read_text())
    done, total = decisions(), len(data["items"])
    changed = sum(any(t not in ("ok", "?") for t in tokens) for tokens in done.values())
    print(f"라벨 검수 {time.strftime('%H:%M:%S')}")
    print(f"[{'#' * (40 * len(done) // total):<40}] {len(done)}/{total}장 ({100 * len(done) / total:.0f}%)")
    print(f"고친 사진 {changed}장, 직접 확인이 필요한 사진 {sum('?' in t for t in done.values())}장")
    files = list((HOME / "decisions").glob("*.txt"))
    if files and len(done) < total:
        last = max(p.stat().st_mtime for p in files)
        print(f"남은 시간 약 {(last - data['started']) / len(done) * (total - len(done)) / 60:.0f}분"
              f" (마지막 저장 {(time.time() - last) / 60:.0f}분 전)")
    elif len(done) == total:
        print("검수를 마쳤습니다.")


def apply():
    data, done = json.loads((HOME / "items.json").read_text()), decisions()
    if set(done) != set(range(len(data["items"]))):
        raise SystemExit(f"판정하지 않은 사진이 {len(data['items']) - len(done)}장 있습니다.")
    for part in ("images", "labels"):
        (HOME / "fixed" / part).mkdir(parents=True)
    count, listing, questions = {"삭제": 0, "교체": 0, "추가": 0}, [], []
    for index, item in enumerate(data["items"]):
        x1, y1, x2, y2 = item["crop"]

        def box(text):
            if text[0] != "[":
                return item["extra"][ord(text) - 97]
            a, b, c, d = (float(v) / 100 for v in text[1:-1].split(","))
            return [x1 + a * (x2 - x1), y1 + b * (y2 - y1), x1 + c * (x2 - x1), y1 + d * (y2 - y1)]

        boxes = dict(enumerate(item["truth"], 1))
        for token in done[index]:
            if token[0] == "-":
                del boxes[int(token[1:])]
                count["삭제"] += 1
            elif token[0] == "+":
                boxes[f"new{len(boxes)}{token}"] = box(token[1:])
                count["추가"] += 1
            elif "=" in token:
                key, value = token.split("=")
                if int(key) not in boxes:
                    raise SystemExit(f"없는 번호입니다. #{index} {token}")
                boxes[int(key)] = box(value)
                count["교체"] += 1
        source = Path(item["image"])
        target = HOME / "fixed/images" / source.name
        target.hardlink_to(source)
        (HOME / "fixed/labels" / f"{source.stem}.txt").write_text("".join(
            f"0 {(a + c) / 2:.6f} {(b + d) / 2:.6f} {c - a:.6f} {d - b:.6f}\n" for a, b, c, d in boxes.values()))
        (questions if "?" in done[index] else listing).append(f"{target}\n")
    (HOME / "general-fixed.txt").write_text("".join(sorted(listing)))
    (HOME / "general-questions.txt").write_text("".join(sorted(questions)))
    print(f"확정 {len(listing)}장, 확인 필요 {len(questions)}장, {count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("prepare", "status", "apply"))
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    if args.step == "status" and args.watch:
        try:
            while True:
                print("\033[2J\033[H", end="")
                status()
                time.sleep(5)
        except KeyboardInterrupt:
            pass
    else:
        {"prepare": prepare, "status": status, "apply": apply}[args.step]()
