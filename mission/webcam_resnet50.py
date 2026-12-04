import argparse
from time import perf_counter

import cv2
import torch
from PIL import Image
from torchvision.models import ResNet50_Weights, resnet50

from benchmarks.check_batch1_v2_cuda_graph_amp import build_graph_model
from common.benchmark_utils import RESNET50_WEIGHTS, require_cuda


def model_crop_bounds(width, height, preprocess):
    # 짧은 변을 기준으로 리사이즈한 뒤 중앙을 자르는 전처리 좌표를 원본으로 환산합니다.
    short = min(width, height)
    resize = preprocess.resize_size[0]
    resized_w, resized_h = width * resize // short, height * resize // short
    crop = preprocess.crop_size[0]
    left = round((resized_w - crop) / 2)
    top = round((resized_h - crop) / 2)
    start = (round(left * width / resized_w), round(top * height / resized_h))
    # OpenCV 사각형은 끝 픽셀도 포함합니다.
    end = (round((left + crop) * width / resized_w) - 1,
           round((top + crop) * height / resized_h) - 1)
    return start, end


def predict_top1(model, images, categories):
    probabilities = model(images).float().softmax(dim=1)
    probability, index = probabilities.max(dim=1)
    return categories[index.item()], probability.item() * 100


def draw_prediction(frame, x, width, title, prediction):
    name, confidence = prediction
    font = cv2.FONT_HERSHEY_SIMPLEX
    for text, y in ((title, 20), (f"{name} ({confidence:.1f}%)", 44)):
        # 긴 클래스 이름도 옆 열을 침범하지 않도록 글자를 열 너비에 맞춥니다.
        text_width = cv2.getTextSize(text, font, 1, 1)[0][0]
        scale = min(0.64, (width - 24) / text_width)
        cv2.putText(frame, text, (x + 12, y), font, scale, (100, 240, 160), 1, cv2.LINE_AA)


@torch.inference_mode()
def run_webcam(camera_index):
    require_cuda()

    # 모델은 최종 선정한 V2를 사용하고, 전처리는 기존 정확도 평가와 동일하게 맞춥니다.
    preprocess = RESNET50_WEIGHTS.transforms()
    categories = ResNet50_Weights.IMAGENET1K_V2.meta["categories"]

    camera = cv2.VideoCapture(camera_index)
    try:
        if not camera.isOpened():
            raise RuntimeError(
                f"웹캠 {camera_index}번을 열 수 없습니다. 노트북 로컬 터미널에서 "
                "실행 중인지 확인하고, 카메라를 쓰는 앱을 닫거나 --camera 1을 시도해 주세요."
            )

        # CUDA Graph는 시작할 때 한 번만 캡처하고, 이후에는 프레임마다 재생합니다.
        graph_model = build_graph_model(use_amp=True)
        fp32_model = resnet50(weights=ResNet50_Weights.IMAGENET1K_V2).to("cuda").eval()
        print("물건 하나를 화면 중앙에 비춰 주세요. 종료하려면 영상 창에서 Q 또는 Esc를 누르세요.")

        while True:
            # 프레임을 읽기 시작한 시점부터 예측 결과를 받을 때까지 시간을 잽니다.
            start = perf_counter()
            ok, frame = camera.read()
            if not ok or frame is None:
                raise RuntimeError("웹캠에서 프레임을 읽지 못했습니다. 카메라 연결을 확인해 주세요.")

            # 웹캠의 BGR 영상을 RGB로 바꾸고 배치 1의 GPU 입력을 만듭니다.
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            images = preprocess(Image.fromarray(rgb)).unsqueeze(0).to("cuda")

            # 기존 응답시간은 최적화 모델의 결과가 CPU에 도착한 시점까지입니다.
            graph_prediction = predict_top1(graph_model, images, categories)
            elapsed_ms = (perf_counter() - start) * 1000
            fp32_prediction = predict_top1(fp32_model, images, categories)

            # 첫 줄에는 이름과 예측 확률, 둘째 줄에는 응답시간을 표시합니다.
            cv2.rectangle(frame, (0, 0), (frame.shape[1], 82), (20, 20, 20), -1)
            # 추론과 시간 측정이 끝난 화면에만 모델의 입력 범위를 표시합니다.
            height, width = frame.shape[:2]
            corner1, corner2 = model_crop_bounds(width, height, preprocess)
            cv2.rectangle(frame, corner1, corner2, (0, 220, 255), 2)
            middle = width // 2
            draw_prediction(frame, 0, middle, "V2 FP32", fp32_prediction)
            draw_prediction(frame, middle, width - middle, "V2 FP16 AMP + CUDA Graph", graph_prediction)
            cv2.putText(frame, f"Response: {elapsed_ms:.1f} ms", (12, 73),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255, 255, 255), 2)
            cv2.imshow("ResNet-50 | Webcam", frame)

            if cv2.waitKey(1) & 0xFF in (ord("q"), ord("Q"), 27):
                break
    finally:
        camera.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ResNet-50 배치 1 웹캠 분류")
    parser.add_argument("--camera", type=int, default=0, help="웹캠 번호, 기본값 0")
    args = parser.parse_args()
    run_webcam(args.camera)
