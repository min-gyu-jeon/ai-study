import argparse
from hashlib import sha256
from pathlib import Path
from shutil import copy2
from tempfile import mkdtemp
from zipfile import BadZipFile, ZipFile


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "Ships Dataset.v1i.yolo26"
BOAT = DATA.parent / "boat-detection.v1i.yolo26"
EXTRA = DATA.parent / "extra-ships"


def unpack_dataset(archive, single_class, folder=None):
    if folder is None:
        folder = Path(mkdtemp(prefix="ships-", dir=DATA.parent))
    try:
        with ZipFile(archive) as source:
            source.extractall(folder)
    except (OSError, BadZipFile) as error:
        raise SystemExit(f"ZIP 파일을 확인해 주세요. {error}") from error
    roots = [p.parent for p in folder.rglob("data.yaml") if (p.parent / "train/images").is_dir()]
    if len(roots) != 1:
        raise SystemExit(f"{archive.name} 파일의 YOLO26 형식과 train/images 폴더를 확인해 주세요.")
    dataset = roots[0]
    import yaml

    original = yaml.safe_load((DATA / "data.yaml").read_text())
    downloaded = yaml.safe_load((dataset / "data.yaml").read_text())
    if not single_class and downloaded.get("names") != original["names"]:
        raise SystemExit("ZIP의 클래스 목록이 Ships Dataset v1과 다릅니다.")
    if single_class:
        downloaded.update(train="train/images", val="valid/images", test="test/images")
        (dataset / "data.yaml").write_text(yaml.safe_dump(downloaded, allow_unicode=True))
    else:
        copy2(DATA / "data.yaml", dataset / "data.yaml")
    print(f"압축 해제 위치 {dataset}")
    return dataset


def check_dataset(dataset, splits=("train", "valid", "test")):
    ready = True
    for split in splits:
        folder = dataset / split
        images = [p for p in (folder / "images").glob("*") if p.suffix.lower() in {".jpg", ".jpeg", ".png"}]
        labels = [folder / "labels" / f"{image.stem}.txt" for image in images]
        empty_images = sum(image.stat().st_size == 0 for image in images)
        missing_labels = sum(not label.is_file() for label in labels)
        empty_labels = sum(label.is_file() and not label.read_bytes().strip() for label in labels)
        print(
            f"{split} | 이미지 {len(images)}장, 0바이트 {empty_images}장, "
            f"라벨 누락 {missing_labels}개, 빈 라벨 {empty_labels}개"
        )
        if not images or empty_images or missing_labels or empty_labels == len(images):
            ready = False
    if not ready:
        raise SystemExit("원본 데이터의 이미지와 라벨을 확인해 주세요.")


def combine_datasets(ships, boats):
    import yaml

    names = yaml.safe_load((ships / "data.yaml").read_text())["names"]
    if names[0] != "Boat" or yaml.safe_load((boats / "data.yaml").read_text())["names"] != ["boat"]:
        raise SystemExit("Boat 클래스 번호를 확인해 주세요.")

    combined = Path(mkdtemp(prefix="combined-", dir=DATA.parent))
    copy2(ships / "data.yaml", combined / "data.yaml")
    seen = set()
    # 평가용 이미지를 먼저 등록해 같은 사진이 학습에 들어가지 않도록 한다.
    for split in ("test", "valid", "train"):
        output = combined / split
        (output / "images").mkdir(parents=True)
        (output / "labels").mkdir()
        for prefix, source in (("ship", ships), ("boat", boats)):
            for image in sorted((source / split / "images").iterdir()):
                if image.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                    continue
                digest = sha256(image.read_bytes()).digest()
                if digest in seen:
                    continue
                seen.add(digest)
                label = image.parent.parent / "labels" / f"{image.stem}.txt"
                if source == boats and any(row.split()[0] != "0" for row in label.read_text().splitlines() if row.strip()):
                    raise SystemExit(f"보트 라벨을 확인해 주세요. {label}")
                (output / "images" / f"{prefix}-{image.name}").hardlink_to(image)
                (output / "labels" / f"{prefix}-{label.name}").hardlink_to(label)
    return combined


def extend_combined(archive):
    import yaml

    run = ROOT / "runs/combined"
    base = Path(yaml.safe_load((run / "args.yaml").read_text())["data"]).parent
    extra = unpack_dataset(archive, True)
    check_dataset(base)
    check_dataset(extra)
    config = yaml.safe_load((base / "data.yaml").read_text())
    extra_names = yaml.safe_load((extra / "data.yaml").read_text())["names"]
    names = config["names"]
    lookup = {name.casefold(): i for i, name in enumerate(names)}
    remap = {}
    for index, name in enumerate(extra_names):
        key = name.casefold()
        if key not in lookup:
            lookup[key] = len(names)
            names.append(name)
        remap[index] = lookup[key]

    dataset = Path(mkdtemp(prefix="extended-", dir=DATA.parent))
    config["nc"] = len(names)
    (dataset / "data.yaml").write_text(yaml.safe_dump(config, allow_unicode=True))
    seen = set()
    # 이전 학습에 사용된 모든 사진을 먼저 등록하고 새 평가 사진을 우선 보존한다.
    for split in ("test", "valid", "train"):
        output = dataset / split
        (output / "images").mkdir(parents=True)
        (output / "labels").mkdir()
        for image in (base / split / "images").iterdir():
            seen.add(sha256(image.read_bytes()).digest())
            label = base / split / "labels" / f"{image.stem}.txt"
            (output / "images" / image.name).hardlink_to(image)
            (output / "labels" / label.name).hardlink_to(label)
    for split in ("test", "valid", "train"):
        output = dataset / split
        added = 0
        for image in sorted((extra / split / "images").iterdir()):
            if image.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                continue
            digest = sha256(image.read_bytes()).digest()
            if digest in seen:
                continue
            seen.add(digest)
            label = extra / split / "labels" / f"{image.stem}.txt"
            rows = []
            for line in label.read_text().splitlines():
                if line.strip():
                    cls, *coords = line.split()
                    rows.append(" ".join([str(remap[int(cls)]), *coords]))
            (output / "images" / f"fleet-{image.name}").hardlink_to(image)
            (output / "labels" / f"fleet-{label.name}").write_text("\n".join(rows) + "\n")
            added += 1
        print(f"{split} | 새 이미지 {added}장")
    print(f"확장 데이터 위치 {dataset}")
    return dataset


def add_training_images(dataset, archives):
    import yaml

    seen = {
        sha256(image.read_bytes()).digest()
        for image in dataset.glob("*/images/*")
        if image.is_file()
    }
    train = dataset / "train"
    for index, archive in enumerate(archives, 1):
        source = unpack_dataset(archive, True, dataset / f"extra-{index}")
        check_dataset(source, ("train",))
        added = 0
        for image in sorted((source / "train/images").iterdir()):
            if image.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                continue
            digest = sha256(image.read_bytes()).digest()
            if digest in seen:
                continue
            seen.add(digest)
            name = f"extra-{index}-{image.name}"
            label = image.parent.parent / "labels" / f"{image.stem}.txt"
            image.rename(train / "images" / name)
            label.rename(train / "labels" / Path(name).with_suffix(".txt"))
            added += 1
        print(f"{archive.name} | 새 학습 이미지 {added}장")

    config = dataset / "data.yaml"
    settings = yaml.safe_load(config.read_text())
    settings.update(nc=1, names=["vessel"])
    config.write_text(yaml.safe_dump(settings, allow_unicode=True))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", type=Path, help="Roboflow에서 다운로드한 원본 ZIP")
    parser.add_argument("--check", action="store_true", help="데이터만 검사")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--vessel", action="store_true", help="선박 전용 데이터셋의 모든 종류를 한 클래스로 학습")
    mode.add_argument("--boat", action="store_true", help="boat-detection 데이터셋으로 보트 전용 모델 학습")
    mode.add_argument("--combined", action="store_true", help="기존 ships 가중치로 두 데이터셋을 함께 학습")
    mode.add_argument("--extend", type=Path, help="기존 통합 모델에 새 선종 데이터 ZIP 추가")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--cpu", action="store_true", help="명시적으로 CPU 학습을 선택")
    args = parser.parse_args()
    if (args.combined or args.extend) and args.cpu:
        parser.error("통합 학습은 GPU에서 실행합니다.")
    if args.extend and args.zip:
        parser.error("--extend에 추가할 ZIP을 직접 지정해 주세요.")
    archive = args.zip
    if args.boat and archive is None:
        boat_zip = BOAT.with_suffix(BOAT.suffix + ".zip")
        if boat_zip.is_file():
            archive = boat_zip
    if (args.vessel or args.combined) and archive is None:
        archive = DATA.with_name(f"{DATA.name}.zip")
    dataset = BOAT if args.boat else DATA
    if archive:
        dataset = unpack_dataset(archive, args.vessel or args.boat)
    if args.vessel:
        add_training_images(dataset, sorted(EXTRA.glob("*.zip")))
    if args.combined:
        boats = unpack_dataset(BOAT.with_name(f"{BOAT.name}.zip"), True)
        check_dataset(dataset)
        check_dataset(boats)
        dataset = combine_datasets(dataset, boats)
        print(f"통합 데이터 위치 {dataset}")
    if args.extend:
        dataset = extend_combined(args.extend)
    check_dataset(dataset)
    if args.check:
        return

    if args.boat:
        import yaml

        config = dataset / "data.yaml"
        settings = yaml.safe_load(config.read_text())
        if settings.get("names") != ["boat"]:
            raise SystemExit("boat-detection 데이터셋의 클래스 목록을 확인해 주세요.")
        settings.update(train="train/images", val="valid/images", test="test/images")
        config.write_text(yaml.safe_dump(settings, allow_unicode=True))

    if not args.cpu:
        import torch

        if not torch.cuda.is_available():
            raise SystemExit("CUDA GPU에 접근할 수 없습니다. GPU를 사용할 수 있는 환경에서 실행해 주세요.")
        print(f"학습 GPU {torch.cuda.get_device_name(0)}")

    from ultralytics import YOLO

    weights = ROOT / "yolo26n.pt"
    if args.combined:
        weights = ROOT / "runs/ships/weights/best.pt"
    if args.extend:
        weights = ROOT / "runs/combined/weights/best.pt"
    model = YOLO(str(weights))
    if args.combined or args.extend:
        import yaml

        names = yaml.safe_load((dataset / "data.yaml").read_text())["names"]
        previous = list(model.names.values())
        if previous != names[:len(previous)]:
            raise SystemExit("기존 모델과 통합 데이터의 클래스 순서가 다릅니다.")
    run_name = "combined" if args.combined else "boat" if args.boat else "vessel" if args.vessel else "ships"
    if args.extend:
        run_name = "combined-extended"
    model.train(
        data=str(dataset / "data.yaml"),
        single_cls=args.vessel,
        epochs=args.epochs,
        imgsz=512,
        batch=4 if args.cpu else 8,
        device="cpu" if args.cpu else 0,
        workers=0,
        project=str(ROOT / "runs"),
        name=run_name,
    )
    print(f"최적 가중치 {model.trainer.best}")


if __name__ == "__main__":
    main()
