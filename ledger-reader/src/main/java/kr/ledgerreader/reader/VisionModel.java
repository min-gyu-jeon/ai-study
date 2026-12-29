package kr.ledgerreader.reader;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CancellationException;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.Flow;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.function.BooleanSupplier;
import java.util.function.IntConsumer;
import kr.ledgerreader.ledger.Row;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

@Component
public class VisionModel {
    private static final long CANCEL_CHECK = Duration.ofMillis(300).toNanos();
    private static final String LOADING = "모델을 불러오는 중입니다. 2분쯤 뒤에 다시 시도해 주세요.";
    private static final String CONNECTION = "사진 읽기 모델에 연결할 수 없습니다. 실행 상태를 확인해 주세요.";
    private static final String REQUEST_FAILED = "사진 읽기 모델이 요청을 처리하지 못했습니다. 실행 상태를 확인해 주세요.";
    private static final String INTERRUPTED = "모델 응답이 중간에 끊겼습니다. 다시 읽어 주세요.";
    private final HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(2)).build();
    private final ObjectMapper json;
    private final String url;
    private final String model;
    private final Duration limit;
    private final Duration idle;

    public record Engine(boolean ready, String model, String message) {
    }

    public VisionModel(ObjectMapper json, @Value("${ledger.model-url}") String url,
                  @Value("${ledger.model}") String model, @Value("${ledger.read-limit:PT10M}") Duration limit,
                  @Value("${ledger.idle-limit:PT5M}") Duration idle) {
        this.json = json;
        this.url = url.replaceFirst("/+$", "");
        this.model = model;
        this.limit = limit;
        this.idle = idle;
    }

    public Engine engine() {
        long deadline = System.nanoTime() + Duration.ofSeconds(2).toNanos();
        try {
            var models = query(request("/v1/models").GET().build(), deadline);
            boolean found = false;
            for (var entry : models.path("data")) {
                if (!model.equals(entry.path("id").asString())) {
                    continue;
                }
                found = true;
                var modalities = entry.path("architecture").path("input_modalities");
                if (modalities.isMissingNode()) {
                    return new Engine(true, model, "사진을 읽을 수 있습니다.");
                }
                for (var modality : modalities) {
                    if ("image".equals(modality.asString())) {
                        return new Engine(true, model, "사진을 읽을 수 있습니다.");
                    }
                }
            }
            return new Engine(false, model, found ? "사진을 읽을 수 있는 비전 모델을 지정해 주세요."
                : "모델 서버에 지정된 사진 읽기 모델이 없습니다.");
        } catch (ReadFailure ex) {
            return new Engine(false, model, ex.getMessage());
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
        } catch (Exception ex) {
            return new Engine(false, model, CONNECTION);
        }
        return new Engine(false, model, "모델 확인이 중단되었습니다.");
    }

    public List<Row> read(byte[] photo, IntConsumer progress, BooleanSupplier cancelled) throws InterruptedException {
        if (cancelled.getAsBoolean()) {
            throw new CancellationException();
        }
        Stream stream = new Stream(progress);
        CompletableFuture<HttpResponse<Void>> response = null;
        try {
            String prompt = resource("reader/prompt.txt");
            var schema = json.readTree(resource("reader/schema.json"));
            String mime = photo.length >= 3 && photo[0] == (byte) 0xff && photo[1] == (byte) 0xd8
                && photo[2] == (byte) 0xff ? "image/jpeg" : "image/png";
            String image = "data:" + mime + ";base64," + Base64.getEncoder().encodeToString(photo);
            var message = Map.of("role", "user", "content", List.of(
                Map.of("type", "image_url", "image_url", Map.of("url", image)),
                Map.of("type", "text", "text", prompt)));
            var format = Map.of("type", "json_schema",
                "json_schema", Map.of("name", "ledger", "strict", true, "schema", schema));
            var body = Map.of("model", model, "messages", List.of(message), "response_format", format,
                "stream", true, "temperature", 0, "max_tokens", 11000);
            response = client.sendAsync(post("/v1/chat/completions", body), info -> {
                checkStatus(info.statusCode());
                return HttpResponse.BodySubscribers.fromLineSubscriber(stream);
            });
            var completion = CompletableFuture.anyOf(response, stream.finished);
            long deadline = System.nanoTime() + limit.toNanos();
            while (true) {
                if (cancelled.getAsBoolean()) {
                    throw new CancellationException();
                }
                long remaining = Math.min(deadline - System.nanoTime(),
                    stream.lastText + idle.toNanos() - System.nanoTime());
                if (remaining <= 0) {
                    throw new ReadFailure("사진 읽기 시간이 초과되었습니다. 사진을 나누어 다시 읽어 주세요.");
                }
                try {
                    completion.get(Math.min(remaining, CANCEL_CHECK), TimeUnit.NANOSECONDS);
                    break;
                } catch (TimeoutException ex) {
                    // 새 글자가 왔거나 취소됐는지 다시 확인한다.
                }
            }
            if (stream.failure != null) {
                throw stream.failure;
            }
            if (!stream.done || !stream.stopped) {
                throw new ReadFailure(INTERRUPTED);
            }
            return decode(stream.content.toString());
        } catch (ExecutionException ex) {
            Throwable cause = ex;
            while (cause != null) {
                if (cause instanceof ReadFailure failure) {
                    throw failure;
                }
                cause = cause.getCause();
            }
            throw new ReadFailure(CONNECTION);
        } catch (IOException ex) {
            throw new ReadFailure("읽기 설정 파일을 열 수 없습니다. 설치 파일을 확인해 주세요.");
        } finally {
            stream.cancel();
            if (response != null) {
                response.cancel(true);
            }
        }
    }

    List<Row> decode(String content) {
        try {
            var root = json.readTree(content);
            var rows = root.path("rows");
            if (root.size() != 1 || !rows.isArray() || rows.size() > 300) {
                throw malformed();
            }
            var result = new ArrayList<Row>();
            for (var row : rows) {
                var cells = row.path("c");
                var doubts = row.path("d");
                if (row.size() != 2 || !cells.isArray() || cells.size() != 6 || !doubts.isArray()) {
                    throw malformed();
                }
                var values = new ArrayList<String>();
                for (var cell : cells) {
                    if (!cell.isString()) {
                        throw malformed();
                    }
                    values.add(cell.asString());
                }
                var fields = new ArrayList<String>();
                for (var field : doubts) {
                    if (!field.isIntegralNumber() || !field.canConvertToInt() || field.asInt() < 0
                        || field.asInt() >= Row.FIELDS.size()) {
                        throw malformed();
                    }
                    fields.add(Row.FIELDS.get(field.asInt()));
                }
                if (values.stream().allMatch(String::isBlank)) {
                    continue;
                }
                result.add(new Row(values.get(0), values.get(1), values.get(2), values.get(3), values.get(4),
                    values.get(5), fields, false));
            }
            if (result.isEmpty()) {
                throw new ReadFailure("사진에서 장부 줄을 찾지 못했습니다. 장부가 크게 나오도록 다시 찍어 주세요.");
            }
            return List.copyOf(result);
        } catch (ReadFailure ex) {
            throw ex;
        } catch (RuntimeException ex) {
            throw malformed();
        }
    }

    private JsonNode query(HttpRequest request, long deadline) throws Exception {
        var future = client.sendAsync(request, HttpResponse.BodyHandlers.ofString());
        try {
            var response = future.get(Math.max(0, deadline - System.nanoTime()), TimeUnit.NANOSECONDS);
            checkStatus(response.statusCode());
            return json.readTree(response.body());
        } finally {
            future.cancel(true);
        }
    }

    private void checkStatus(int status) {
        switch (status) {
            case 200 -> { }
            case 503 -> throw new ReadFailure(LOADING);
            case 404 -> throw new ReadFailure("모델 서버에 지정된 사진 읽기 모델이 없습니다.");
            default -> throw new ReadFailure(REQUEST_FAILED);
        }
    }

    private HttpRequest.Builder request(String path) {
        return HttpRequest.newBuilder(URI.create(url + path));
    }

    private HttpRequest post(String path, Object body) {
        return request(path).header("Content-Type", "application/json")
            .POST(HttpRequest.BodyPublishers.ofString(json.writeValueAsString(body))).build();
    }

    private String resource(String path) throws IOException {
        try (var input = new ClassPathResource(path).getInputStream()) {
            return new String(input.readAllBytes(), StandardCharsets.UTF_8);
        }
    }

    private ReadFailure malformed() {
        return new ReadFailure("모델 응답 형식이 잘못되었습니다. 사진을 확인하고 다시 읽어 주세요.");
    }

    public static class ReadFailure extends RuntimeException {
        ReadFailure(String message) {
            super(message);
        }
    }

    private class Stream implements Flow.Subscriber<String> {
        private final IntConsumer progress;
        private final StringBuilder content = new StringBuilder();
        private volatile long lastText = System.nanoTime();
        private volatile Flow.Subscription subscription;
        private volatile boolean cancelled;
        private final CompletableFuture<Void> finished = new CompletableFuture<>();
        private boolean done;
        private boolean stopped;
        private ReadFailure failure;
        private int objects;
        private int arrays;
        private int count;
        private boolean quoted;
        private boolean escaped;

        Stream(IntConsumer progress) {
            this.progress = progress;
        }

        @Override
        public void onSubscribe(Flow.Subscription value) {
            subscription = value;
            if (cancelled) {
                value.cancel();
            } else {
                value.request(Long.MAX_VALUE);
            }
        }

        @Override
        public void onNext(String line) {
            if (cancelled || finished.isDone() || !line.startsWith("data:")) {
                return;
            }
            try {
                String data = line.substring(5).strip();
                if ("[DONE]".equals(data)) {
                    done = true;
                    finished.complete(null);
                    return;
                }
                var chunk = json.readTree(data);
                if (chunk.has("error")) {
                    throw new ReadFailure(REQUEST_FAILED);
                }
                var choice = chunk.path("choices").path(0);
                String reason = choice.path("finish_reason").asString();
                if ("length".equals(reason)) {
                    throw new ReadFailure("모델 응답이 너무 길어 잘렸습니다. 사진을 나누어 다시 읽어 주세요.");
                }
                stopped |= "stop".equals(reason);
                var value = choice.path("delta").path("content");
                if (value.isString() && !value.asString().isEmpty()) {
                    lastText = System.nanoTime();
                    String text = value.asString();
                    if (content.length() + text.length() > 2_000_000) {
                        throw malformed();
                    }
                    content.append(text);
                    countRows(text);
                }
            } catch (RuntimeException ex) {
                failure = ex instanceof ReadFailure readFailure ? readFailure : malformed();
                finished.complete(null);
            }
        }

        private void countRows(String text) {
            for (int i = 0; i < text.length(); i++) {
                char ch = text.charAt(i);
                if (quoted) {
                    if (escaped) {
                        escaped = false;
                    } else if (ch == '\\') {
                        escaped = true;
                    } else if (ch == '"') {
                        quoted = false;
                    }
                    continue;
                }
                switch (ch) {
                    case '"' -> quoted = true;
                    case '{' -> objects++;
                    case '[' -> arrays++;
                    case ']' -> arrays--;
                    case '}' -> {
                        objects--;
                        if (objects == 1 && arrays == 1 && ++count <= 300) {
                            progress.accept(count);
                        }
                    }
                    default -> {
                    }
                }
            }
        }

        @Override
        public void onError(Throwable error) {
            if (!finished.isDone()) {
                failure = new ReadFailure(INTERRUPTED);
                finished.complete(null);
            }
        }

        @Override
        public void onComplete() {
        }

        void cancel() {
            cancelled = true;
            var active = subscription;
            if (active != null) {
                active.cancel();
            }
        }
    }
}
