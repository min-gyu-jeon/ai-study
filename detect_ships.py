import argparse
from pathlib import Path

import torch
from ultralytics import YOLO


ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="사진이나 영상에서 선박 위치 표시")
    parser.add_argument("source", type=Path, help="사진, 영상 또는 이미지 폴더")
    models = parser.add_mutually_exclusive_group()
    models.add_argument("--boat", action="store_true", help="boat-detection 학습 모델로 보트 탐지")
    models.add_argument("--combined", action="store_true", help="통합 학습 모델로 선박 탐지")
    models.add_argument("--extended", action="store_true", help="확장 통합 모델로 선박 탐지 및 선종 표시")
    parser.add_argument("--conf", type=float, default=0.25, help="최소 탐지 신뢰도")
    args = parser.parse_args()
    if not args.source.exists():
        parser.error(f"입력 경로를 확인해 주세요. {args.source}")
    if not 0 <= args.conf <= 1:
        parser.error("--conf 값은 0부터 1까지입니다.")
    if not torch.cuda.is_available():
        raise SystemExit("CUDA GPU에 접근할 수 없습니다. GPU를 사용할 수 있는 환경에서 실행해 주세요.")

    run = "combined" if args.combined else "boat-2" if args.boat else "ships"
    if args.extended:
        run = "combined-extended"
    weights = ROOT / "runs" / run / "weights" / "best.pt"
    if not weights.is_file():
        parser.error(f"학습 가중치를 확인해 주세요. {weights}")
    model = YOLO(str(weights))
    if not args.boat and not args.extended:
        model.model.names = {index: "vessel" for index in model.names}
    output_name = "vessel_predictions" if run == "ships" else f"{run.removesuffix('-2')}_predictions"
    results = model.predict(
        source=str(args.source.resolve()),
        device=0,
        imgsz=512,
        conf=args.conf,
        save=True,
        stream=True,
        project=str(ROOT / "runs"),
        name=output_name,
        verbose=False,
    )
    output = None
    for result in results:
        output = result.save_dir
    if output is None:
        raise SystemExit("처리할 이미지나 영상 프레임이 없습니다.")
    print(f"결과 저장 위치 {output}")


if __name__ == "__main__":
    main()
