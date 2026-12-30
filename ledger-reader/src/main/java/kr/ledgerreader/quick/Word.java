package kr.ledgerreader.quick;

/** 사진에서 찾은 글자 묶음과 그 자리(사진 픽셀). score는 0에서 1 사이의 확신도다. */
public record Word(String text, double left, double top, double right, double bottom, double score) {
    double centerX() {
        return (left + right) / 2;
    }

    double centerY() {
        return (top + bottom) / 2;
    }

    double height() {
        return bottom - top;
    }
}
