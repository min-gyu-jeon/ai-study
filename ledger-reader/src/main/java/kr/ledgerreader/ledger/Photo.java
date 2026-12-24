package kr.ledgerreader.ledger;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import javax.imageio.ImageIO;
import javax.imageio.stream.MemoryCacheImageInputStream;
import kr.ledgerreader.common.ApiException;

record Photo(byte[] bytes, String type) {
    static Photo validate(byte[] bytes) {
        if (bytes.length > 12 * 1024 * 1024) {
            throw new ApiException(413, "TOO_LARGE", "사진은 12MB 이하여야 합니다.");
        }
        try (var input = new MemoryCacheImageInputStream(new ByteArrayInputStream(bytes))) {
            var readers = ImageIO.getImageReaders(input);
            if (!readers.hasNext()) {
                throw badImage();
            }
            var reader = readers.next();
            try {
                String type = switch (reader.getFormatName()) {
                    case "JPEG", "jpeg" -> "image/jpeg";
                    case "PNG", "png" -> "image/png";
                    default -> throw badImage();
                };
                reader.setInput(input, true, true);
                if ((long) reader.getWidth(0) * reader.getHeight(0) > 40_000_000) {
                    throw new ApiException(413, "TOO_LARGE", "사진은 4천만 화소 이하여야 합니다.");
                }
                if (reader.read(0) == null) {
                    throw badImage();
                }
                return new Photo(bytes, type);
            } finally {
                reader.dispose();
            }
        } catch (IOException | IllegalArgumentException ex) {
            throw badImage();
        }
    }

    private static ApiException badImage() {
        return new ApiException(415, "BAD_IMAGE", "열 수 있는 JPEG 또는 PNG 사진을 올려 주세요.");
    }
}
