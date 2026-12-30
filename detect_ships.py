import argparse
from pathlib import Path

import torch
from ultralytics import YOLO


ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="사진이나 영상에서 선박 위치 표시")
    parser.add_argument("source", help="사진, 영상, 이미지 폴더, RTSP 주소 또는 카메라 번호(예: 0)")
    models = parser.add_mutually_exclusive_group()
    models.add_argument("--boat", action="store_true", help="boat-detection 학습 모델로 보트 탐지")
    models.add_argument("--combined", action="store_true", help="통합 학습 모델로 선박 탐지")
    models.add_argument("--extended", action="store_true", help="확장 통합 모델로 선박 탐지 및 선종 표시")
    models.add_argument("--vessel", action="store_true", help="vessel-merged-s 교각 데모 모델")
    models.add_argument("--cctv", action="store_true", help="boat-merged-ships-s-640-e100 CCTV 비교 모델")
    parser.add_argument("--imgsz", type=int, choices=[512, 640, 960], help="입력 크기 (교각·CCTV 모델 기본값 640)")
    parser.add_argument("--show", action="store_true", help="탐지 결과를 창에 표시 (q로 종료)")
    parser.add_argument("--conf", type=float, default=0.25, help="최소 탐지 신뢰도")
    args = parser.parse_args()
    live = args.source.lower().startswith(("rtsp://", "rtsps://"))
    source = args.source
    if not live:
        path = Path(source).expanduser()
        if path.exists():
            source = str(path.resolve())
        elif source.isdecimal():
            live = True
        else:
            parser.error(f"입력 경로를 확인해 주세요. {source}")
    if not 0 <= args.conf <= 1:
        parser.error("--conf 값은 0부터 1까지입니다.")
    if not torch.cuda.is_available():
        raise SystemExit("CUDA GPU에 접근할 수 없습니다. GPU를 사용할 수 있는 환경에서 실행해 주세요.")
    torch.ones(1, device="cuda:0").sum().item()

    run = "combined" if args.combined else "boat-2" if args.boat else "ships"
    if args.extended:
        run = "combined-extended"
    if args.vessel:
        run = "detect/runs/vessel-merged-s"
    if args.cctv:
        run = "boat-merged-ships-s-640-e100"
    weights = ROOT / "runs" / run / "weights" / "best.pt"
    if not weights.is_file():
        parser.error(f"학습 가중치를 확인해 주세요. {weights}")
    model = YOLO(str(weights))
    if not args.boat and not args.extended:
        model.model.names = {index: "vessel" for index in model.names}
    size = args.imgsz or (640 if args.vessel or args.cctv else 512)
    output_name = "vessel_predictions" if run == "ships" else f"{Path(run).name.removesuffix('-2')}_predictions"
    if args.vessel or args.cctv:
        output_name = f"{output_name}_{size}"
    print(f"{Path(run).name} · {size}px · {torch.cuda.get_device_name(0)}", flush=True)
    if live:
        print("실시간 화면을 보려면 창을 선택하세요. q 또는 Ctrl+C로 종료합니다.", flush=True)
    results = model.predict(
        source=source,
        device=0,
        imgsz=size,
        conf=args.conf,
        save=not live,
        show=live or args.show,
        stream=True,
        project=str(ROOT / "runs"),
        name=output_name,
        verbose=False,
    )
    frames = 0
    detections = 0
    try:
        for result in results:
            if not result.boxes.data.is_cuda:
                raise SystemExit("GPU에서 탐지를 실행하지 못했습니다.")
            frames += 1
            detections += len(result.boxes)
            output = result.save_dir
    except KeyboardInterrupt:
        print("탐지를 종료했습니다.")
    finally:
        results.close()
    if not frames:
        raise SystemExit("처리할 이미지나 영상 프레임이 없습니다.")
    print(f"처리한 이미지·프레임 {frames}개, 탐지 상자 {detections}개")
    if not live:
        print(f"결과 저장 위치 {output}")


if __name__ == "__main__":
    main()
