package kr.ledgerreader.quick;

import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OrtEnvironment;
import ai.onnxruntime.OrtException;
import ai.onnxruntime.OrtLoggingLevel;
import ai.onnxruntime.OrtSession;
import ai.onnxruntime.providers.OrtCUDAProviderOptions;
import java.awt.Color;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.FloatBuffer;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.stream.Stream;

/** PP-OCR 모델 두 개로 글자 자리를 찾고(find.onnx) 읽는다(read.onnx). GPU(CUDA 12)에서만 돈다. */
class WordReader implements AutoCloseable {
    /** 옆의 나머지 cuDNN 파일은 이 파일이 스스로 찾아 연다. */
    private static final String CUDNN = "cudnn/libcudnn.so.9";
    private static final int MAX_SIDE = 1600;
    private static final int LINE_HEIGHT = 48;
    // GPU는 크기가 바뀔 때마다 준비 시간이 든다. 비슷한 폭끼리 묶어 몇 번만 돌린다.
    private static final List<Integer> BATCH_WIDTHS = List.of(160, 320, 640, 1280, 3200);
    private static final int BATCH_WIDTH = 10240;
    private static final int MAX_WORDS = 2000;
    private static final float INK = 0.3f;
    private static final float WORD = 0.6f;
    // PP-OCR 찾기 모델은 글자보다 좁은 영역을 내놓으므로, 학습 때와 같은 비율로 넓힌다.
    private static final double WIDEN = 1.5;
    private static final float[] FIND_MEAN = {0.485f, 0.456f, 0.406f};
    private static final float[] FIND_STD = {0.229f, 0.224f, 0.225f};
    private static final float[] READ_NORM = {0.5f, 0.5f, 0.5f};

    private final OrtEnvironment environment = OrtEnvironment.getEnvironment();
    private final OrtSession finder;
    private final OrtSession reader;
    private final List<String> letters;

    WordReader(Path directory) throws OrtException, IOException {
        letters = Files.readAllLines(directory.resolve("letters.txt"));
        System.load(directory.resolve(CUDNN).toAbsolutePath().toString());
        try (var gpu = new OrtCUDAProviderOptions(0); var options = new OrtSession.SessionOptions()) {
            // CUDA를 못 쓰면 여기서 예외가 난다. CPU로 대신 돌리지 않는다.
            gpu.add("cudnn_conv_algo_search", "HEURISTIC");
            gpu.add("arena_extend_strategy", "kSameAsRequested");
            options.addCUDA(gpu);
            // 크기 계산 같은 작은 연산을 CPU에 둔다는 경고가 매번 나와 오류만 남긴다.
            options.setSessionLogLevel(OrtLoggingLevel.ORT_LOGGING_LEVEL_ERROR);
            finder = environment.createSession(directory.resolve("find.onnx").toString(), options);
            try {
                reader = environment.createSession(directory.resolve("read.onnx").toString(), options);
            } catch (OrtException ex) {
                finder.close();
                throw ex;
            }
        }
    }

    @Override
    public void close() throws OrtException {
        finder.close();
        reader.close();
    }

    static boolean installed(Path directory) {
        return List.of("find.onnx", "read.onnx", "letters.txt", CUDNN).stream()
            .allMatch(name -> Files.isRegularFile(directory.resolve(name)));
    }

    List<Word> read(BufferedImage photo) throws OrtException {
        var places = new ArrayList<Word>();
        var lines = new ArrayList<BufferedImage>();
        var buckets = new TreeMap<Integer, List<Integer>>();
        for (Word place : find(photo)) {
            int left = (int) Math.max(0, place.left());
            int top = (int) Math.max(0, place.top());
            int width = (int) Math.min(photo.getWidth(), Math.ceil(place.right())) - left;
            int height = (int) Math.min(photo.getHeight(), Math.ceil(place.bottom())) - top;
            if (width < 4 || height < 4) {
                continue;
            }
            var line = scale(photo.getSubimage(left, top, width, height),
                Math.clamp(Math.round(width * (double) LINE_HEIGHT / height), LINE_HEIGHT, 3200), LINE_HEIGHT);
            int bucket = BATCH_WIDTHS.stream().filter(limit -> line.getWidth() <= limit).findFirst().orElseThrow();
            buckets.computeIfAbsent(bucket, key -> new ArrayList<>()).add(lines.size());
            places.add(place);
            lines.add(line);
        }
        var words = new Word[lines.size()];
        for (var bucket : buckets.entrySet()) {
            int size = Math.max(1, BATCH_WIDTH / bucket.getKey());
            for (int from = 0; from < bucket.getValue().size(); from += size) {
                var batch = bucket.getValue().subList(from, Math.min(from + size, bucket.getValue().size()));
                var output = (float[][][]) run(reader, batch.stream().map(lines::get).toList(), bucket.getKey(),
                    READ_NORM, READ_NORM);
                for (int i = 0; i < batch.size(); i++) {
                    words[batch.get(i)] = decode(output[i], places.get(batch.get(i)));
                }
            }
        }
        return Stream.of(words).filter(word -> !word.text().isBlank()).toList();
    }

    private List<Word> find(BufferedImage photo) throws OrtException {
        double ratio = Math.min(1, (double) MAX_SIDE / Math.max(photo.getWidth(), photo.getHeight()));
        int width = Math.max(32, (int) Math.round(photo.getWidth() * ratio / 32) * 32);
        int height = Math.max(32, (int) Math.round(photo.getHeight() * ratio / 32) * 32);
        float[][] ink = ((float[][][][]) run(finder, List.of(scale(photo, width, height)), width, FIND_MEAN, FIND_STD))[0][0];
        double scaleX = (double) photo.getWidth() / width;
        double scaleY = (double) photo.getHeight() / height;
        var seen = new boolean[height][width];
        var places = new ArrayList<Word>();
        for (int y = 0; y < height; y++) {
            for (int x = 0; x < width && places.size() < MAX_WORDS; x++) {
                if (!seen[y][x] && ink[y][x] > INK) {
                    var place = flood(ink, seen, x, y, scaleX, scaleY);
                    if (place != null) {
                        places.add(place);
                    }
                }
            }
        }
        return places;
    }

    /** 이어진 잉크 영역 하나를 글자 자리로 바꾼다. 너무 작거나 흐리면 null이다. */
    private Word flood(float[][] ink, boolean[][] seen, int startX, int startY, double scaleX, double scaleY) {
        int left = startX;
        int right = startX;
        int top = startY;
        int bottom = startY;
        int count = 0;
        double total = 0;
        var queue = new ArrayDeque<int[]>();
        queue.add(new int[] {startX, startY});
        seen[startY][startX] = true;
        while (!queue.isEmpty()) {
            var point = queue.poll();
            int x = point[0];
            int y = point[1];
            count++;
            total += ink[y][x];
            left = Math.min(left, x);
            right = Math.max(right, x);
            top = Math.min(top, y);
            bottom = Math.max(bottom, y);
            for (int nextY = Math.max(0, y - 1); nextY <= Math.min(ink.length - 1, y + 1); nextY++) {
                for (int nextX = Math.max(0, x - 1); nextX <= Math.min(ink[0].length - 1, x + 1); nextX++) {
                    if (!seen[nextY][nextX] && ink[nextY][nextX] > INK) {
                        seen[nextY][nextX] = true;
                        queue.add(new int[] {nextX, nextY});
                    }
                }
            }
        }
        double width = right - left + 1;
        double height = bottom - top + 1;
        if (Math.min(width, height) < 3 || total / count < WORD) {
            return null;
        }
        double margin = width * height * WIDEN / (2 * (width + height));
        return new Word("", (left - margin) * scaleX, (top - margin) * scaleY, (right + 1 + margin) * scaleX,
            (bottom + 1 + margin) * scaleY, total / count);
    }

    /** CTC: 연달아 나온 같은 글자는 하나로 합치고, 0번(빈칸 신호)은 버린다. */
    private Word decode(float[][] output, Word place) {
        var text = new StringBuilder();
        double score = 0;
        int count = 0;
        int previous = 0;
        for (float[] step : output) {
            int best = 0;
            for (int i = 1; i < step.length; i++) {
                if (step[i] > step[best]) {
                    best = i;
                }
            }
            if (best != 0 && best != previous) {
                text.append(best <= letters.size() ? letters.get(best - 1) : " ");
                score += step[best];
                count++;
            }
            previous = best;
        }
        return new Word(text.toString().strip(), place.left(), place.top(), place.right(), place.bottom(),
            count == 0 ? 0 : score / count);
    }

    /** 높이가 같은 그림을 한 번에 돌린다. 폭이 모자란 오른쪽은 학습 때처럼 0으로 채운다. */
    private Object run(OrtSession session, List<BufferedImage> images, int width, float[] mean, float[] std)
        throws OrtException {
        int height = images.getFirst().getHeight();
        var values = FloatBuffer.allocate(images.size() * 3 * height * width);
        for (int i = 0; i < images.size(); i++) {
            var image = images.get(i);
            int filled = image.getWidth();
            int[] pixels = image.getRGB(0, 0, filled, height, null, 0, filled);
            // 두 모델 모두 파랑, 초록, 빨강 순서로 학습됐다.
            for (int channel = 0; channel < 3; channel++) {
                for (int y = 0; y < height; y++) {
                    int start = ((i * 3 + channel) * height + y) * width;
                    for (int x = 0; x < filled; x++) {
                        values.put(start + x,
                            ((pixels[y * filled + x] >> 8 * channel & 255) / 255f - mean[channel]) / std[channel]);
                    }
                }
            }
        }
        try (var input = OnnxTensor.createTensor(environment, values, new long[] {images.size(), 3, height, width});
             var result = session.run(Map.of(session.getInputNames().iterator().next(), input))) {
            return result.get(0).getValue();
        }
    }

    private static BufferedImage scale(BufferedImage image, int width, int height) {
        var scaled = new BufferedImage(width, height, BufferedImage.TYPE_INT_RGB);
        var graphics = scaled.createGraphics();
        graphics.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BILINEAR);
        graphics.drawImage(image, 0, 0, width, height, Color.WHITE, null);
        graphics.dispose();
        return scaled;
    }
}
