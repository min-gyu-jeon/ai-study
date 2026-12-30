package kr.ledgerreader;

import com.sun.net.httpserver.HttpServer;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import javax.imageio.ImageIO;
import org.apache.poi.ss.usermodel.CellType;
import org.apache.poi.ss.usermodel.IndexedColors;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import java.util.List;
import kr.ledgerreader.ledger.LedgerService;
import kr.ledgerreader.ledger.Row;
import kr.ledgerreader.quick.QuickReader;
import kr.ledgerreader.reader.VisionModel;
import org.springframework.test.context.bean.override.mockito.MockitoBean;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties = "spring.datasource.url=jdbc:h2:mem:ledger-test;DB_CLOSE_DELAY=-1")
@AutoConfigureMockMvc
class ServerTest {
    private static final HttpServer MODEL_SERVER = start();
    private static volatile byte[] requestBody;
    private static final String MODEL = "qwen4:35b-a3b-q4_K_M";
    private static final String LOADING = "모델을 불러오는 중입니다. 2분쯤 뒤에 다시 시도해 주세요.";
    private static volatile String mode = "ok";
    private static volatile CountDownLatch release = new CountDownLatch(0);
    private static final String BASE = "/api/ledgers";

    @Autowired private MockMvc mvc;
    @Autowired private ObjectMapper json;
    @Autowired private JdbcTemplate jdbc;
    @Autowired private LedgerService service;
    @Autowired private VisionModel visionModel;
    @MockitoBean private QuickReader quick;

    @DynamicPropertySource
    static void configuration(DynamicPropertyRegistry registry) {
        registry.add("ledger.model", () -> MODEL);
        registry.add("ledger.model-url", () -> "http://127.0.0.1:" + MODEL_SERVER.getAddress().getPort());
    }

    @AfterAll
    static void stop() {
        MODEL_SERVER.stop(0);
    }

    @Test
    void rejectsHostHeadersAndInvalidPhotos() throws Exception {
        mvc.perform(get(BASE).header("Host", "evil.example")).andExpect(status().isForbidden());
        mvc.perform(post(BASE)).andExpect(status().isForbidden());
        mvc.perform(upload(new byte[]{1, 2})).andExpect(status().isUnsupportedMediaType());
        byte[] huge = png();
        huge[16] = 1;
        huge[20] = 1;
        mvc.perform(upload(huge)).andExpect(status().isPayloadTooLarge());
    }

    @Test
    void readsEditsExportsAndDeletes() throws Exception {
        mode = "ok";
        String path = create();
        var ready = await(path, "READY");
        mvc.perform(get(path + "/photo")).andExpect(header().string("Cache-Control", "private, no-store"))
            .andExpect(header().string("X-Content-Type-Options", "nosniff"));
        mvc.perform(put(path).header("X-Ledger", "1").contentType("application/json")
            .content(edit(-1, "20"))).andExpect(status().isConflict());
        mvc.perform(put(path).header("X-Ledger", "1").contentType("application/json")
            .content(edit(ready.get("version").asLong(), "20"))).andExpect(status().isOk());
        var bytes = mvc.perform(get(path + "/export").param("version", getLedger(path).get("version").asString())).andExpect(status().isOk())
            .andReturn().getResponse().getContentAsByteArray();
        try (var book = new XSSFWorkbook(new ByteArrayInputStream(bytes))) {
            var sheet = book.getSheet("장부");
            var row = sheet.getRow(1);
            assertThat(row.getCell(0).getLocalDateTimeCellValue().toLocalDate().toString()).isEqualTo("2024-02-03");
            assertThat(row.getCell(1).getCellType()).isEqualTo(CellType.STRING);
            assertThat(row.getCell(1).getStringCellValue()).isEqualTo("=1+1");
            assertThat(row.getCell(2).getNumericCellValue()).isEqualTo(20);
            assertThat(row.getCell(4).getCellStyle().getFillForegroundColor())
                .isEqualTo(IndexedColors.YELLOW.getIndex());
            assertThat(row.getCell(6).getStringCellValue()).isNotBlank();
            assertThat(sheet.getRow(2).getCell(2).getCellFormula()).isEqualTo("SUM(C2:C2)");
        }
        var current = getLedger(path);
        mvc.perform(put(path).header("X-Ledger", "1").contentType("application/json")
            .content(edit(current.get("version").asLong(), "?"))).andExpect(status().isOk());
        mvc.perform(get(path + "/export").param("version", getLedger(path).get("version").asString()))
            .andExpect(status().isConflict());
        mvc.perform(delete(path).header("X-Ledger", "1")).andExpect(status().isNoContent());
        mvc.perform(get(path)).andExpect(status().isNotFound());
    }

    @Test
    void reportsProgressAndDiscardsCancelledResult() throws Exception {
        mode = "pause";
        release = new CountDownLatch(1);
        String path = create();
        try {
            for (int i = 0; i < 200 && getLedger(path).get("progress").asInt() != 1; i++) {
                Thread.sleep(15);
            }
            assertThat(getLedger(path).get("progress").asInt()).isEqualTo(1);
            mvc.perform(post(path + "/cancel").header("X-Ledger", "1")).andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("FAILED"));
        } finally {
            release.countDown();
        }
        mode = "ok";
        await(create(), "READY");
        assertThat(getLedger(path).get("rows").size()).isZero();
        assertThat(getLedger(path).get("status").asString()).isEqualTo("FAILED");
    }

    @Test
    void streamFailuresAndRestartPreserveRows() throws Exception {
        mode = "ok";
        String path = create();
        await(path, "READY");
        for (String failure : new String[]{"length", "bad", "missing", "empty"}) {
            mode = failure;
            mvc.perform(post(path + "/read").header("X-Ledger", "1")).andExpect(status().isAccepted());
            var kept = await(path, "READY");
            assertThat(kept.get("rows").size()).isEqualTo(1);
            assertThat(kept.get("error").asString()).isNotBlank();
        }
        long id = Long.parseLong(path.substring(BASE.length() + 1));
        jdbc.update("update ledger set status = 'READING' where id = ?", id);
        service.recover();
        assertThat(getLedger(path).get("status").asString()).isEqualTo("READY");
    }

    @Test
    void draftIsComparedAndUsedWhenPreciseReadingStops() throws Exception {
        when(quick.read(any())).thenReturn(List.of(
            new Row("2/3", "다른 항목", "10", "", "110", "", List.of(), false)));
        mode = "ok";
        var compared = await(create(), "READY").get("rows").get(0);
        assertThat(compared.get("item").asString()).isEqualTo("항목");
        assertThat(compared.get("issues").get(0).get("suggestion").asString()).isEqualTo("다른 항목");
        mode = "missing";
        var fallback = await(create(), "READY");
        assertThat(fallback.get("rows").get(0).get("item").asString()).isEqualTo("다른 항목");
        assertThat(fallback.get("error").asString()).contains("초안");
        assertThat(fallback.get("draft").size()).isZero();
    }

    @Test
    void engineChecksVisionAndConnectionRefusal() throws Exception {
        mode = "ok";
        mvc.perform(get("/api/engine")).andExpect(jsonPath("$.ready").value(true));
        mode = "missing";
        mvc.perform(get("/api/engine")).andExpect(jsonPath("$.ready").value(false));
        int port;
        try (var socket = new java.net.ServerSocket(0)) {
            port = socket.getLocalPort();
        }
        var disconnected = new VisionModel(json, "http://127.0.0.1:" + port, "test",
            java.time.Duration.ofSeconds(2), java.time.Duration.ofSeconds(1));
        assertThat(disconnected.engine().ready()).isFalse();
        assertThatThrownBy(() -> disconnected.read(png(), count -> { }, () -> false))
            .isInstanceOf(VisionModel.ReadFailure.class).hasMessageContaining("연결");
    }

    @Test
    void sendsImagesAndStructuredOutputSettings() throws Exception {
        mode = "ok";
        for (String format : List.of("png", "jpeg")) {
            var image = photo(format);
            visionModel.read(image, count -> { }, () -> false);
            var body = json.readTree(requestBody);
            assertThat(body.path("model").asString()).isEqualTo(MODEL);
            assertThat(body.path("max_tokens").asInt()).isEqualTo(11000);
            assertThat(body.path("temperature").asInt()).isZero();
            assertThat(body.path("stream").asBoolean()).isTrue();
            var message = body.path("messages").path(0);
            assertThat(message.path("role").asString()).isEqualTo("user");
            var content = message.path("content");
            assertThat(content.path(0).path("type").asString()).isEqualTo("image_url");
            assertThat(content.path(0).path("image_url").path("url").asString())
                .isEqualTo("data:image/" + format + ";base64," + java.util.Base64.getEncoder().encodeToString(image));
            assertThat(content.path(1).path("type").asString()).isEqualTo("text");
            assertThat(content.path(1).path("text").asString()).isNotBlank();
            var responseFormat = body.path("response_format");
            assertThat(responseFormat.path("type").asString()).isEqualTo("json_schema");
            var schema = responseFormat.path("json_schema");
            assertThat(schema.path("name").asString()).isEqualTo("ledger");
            assertThat(schema.path("strict").asBoolean()).isTrue();
            try (var expected = getClass().getResourceAsStream("/reader/schema.json")) {
                assertThat(schema.path("schema")).isEqualTo(json.readTree(expected));
            }
        }
    }

    @Test
    void handlesModelLoadingAndImageModalities() throws Exception {
        mode = "loading";
        mvc.perform(get("/api/engine")).andExpect(jsonPath("$.ready").value(false))
            .andExpect(jsonPath("$.message").value(LOADING));
        assertThatThrownBy(() -> visionModel.read(png(), count -> { }, () -> false))
            .isInstanceOf(VisionModel.ReadFailure.class).hasMessage(LOADING);
        mode = "text-only";
        mvc.perform(get("/api/engine")).andExpect(jsonPath("$.ready").value(false));
        mode = "image";
        mvc.perform(get("/api/engine")).andExpect(jsonPath("$.ready").value(true));
    }

    @Test
    void rejectsStreamErrorsAndIncompleteStreams() {
        for (String scenario : List.of("error", "no-done", "no-finish", "length")) {
            mode = scenario;
            String message = switch (scenario) {
                case "error" -> "사진 읽기 모델";
                case "length" -> "잘렸습니다";
                default -> "중간에 끊겼습니다";
            };
            assertThatThrownBy(() -> visionModel.read(png(), count -> { }, () -> false))
                .isInstanceOf(VisionModel.ReadFailure.class).hasMessageContaining(message);
        }
    }

    private String edit(long version, String income) {
        return """
            {"version":%d,"title":"장부","year":2024,"openingBalance":"100","rows":[
            {"date":"2/3","item":"=1+1","income":"%s","expense":"","balance":"110","memo":"",
            "doubts":[],"checked":false}]}
            """.formatted(version, income);
    }

    private String create() throws Exception {
        var response = mvc.perform(upload(png())).andExpect(status().isAccepted()).andReturn().getResponse();
        return BASE + "/" + json.readTree(response.getContentAsByteArray()).get("id").asLong();
    }

    private org.springframework.test.web.servlet.RequestBuilder upload(byte[] bytes) {
        return multipart(BASE).file(new MockMultipartFile("photo", "a.png", "image/png", bytes))
            .param("title", "장부").param("year", "2024").param("openingBalance", "100").header("X-Ledger", "1");
    }

    private byte[] png() throws Exception {
        return photo("png");
    }

    private byte[] photo(String format) throws Exception {
        var bytes = new ByteArrayOutputStream();
        ImageIO.write(new BufferedImage(2, 2, BufferedImage.TYPE_INT_RGB), format, bytes);
        return bytes.toByteArray();
    }

    private JsonNode getLedger(String path) throws Exception {
        var response = mvc.perform(get(path)).andExpect(status().isOk()).andReturn().getResponse();
        return json.readTree(response.getContentAsByteArray());
    }

    private JsonNode await(String path, String status) throws Exception {
        for (int i = 0; i < 200; i++) {
            var result = getLedger(path);
            if (result.get("status").asString().equals(status)) {
                return result;
            }
            Thread.sleep(15);
        }
        throw new AssertionError("Expected " + status + " at " + path);
    }

    private static HttpServer start() {
        try {
            var server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
            server.createContext("/v1/models", exchange -> {
                String architecture = switch (mode) {
                    case "text-only" -> ",\"architecture\":{\"input_modalities\":[\"text\"]}";
                    case "image" -> ",\"architecture\":{\"input_modalities\":[\"text\",\"image\"]}";
                    default -> "";
                };
                String models = mode.equals("missing") ? "[]" : "[{\"id\":\"" + MODEL + "\"" + architecture + "}]";
                byte[] bytes = (mode.equals("loading") ? "{\"error\":{\"message\":\"Loading model\"}}"
                    : "{\"data\":" + models + "}").getBytes(StandardCharsets.UTF_8);
                exchange.sendResponseHeaders(mode.equals("loading") ? 503 : 200, bytes.length);
                try (exchange) {
                    exchange.getResponseBody().write(bytes);
                }
            });
            server.createContext("/v1/chat/completions", exchange -> {
                requestBody = exchange.getRequestBody().readAllBytes();
                String current = mode;
                exchange.getResponseHeaders().set("Content-Type", "text/event-stream");
                int status = current.equals("missing") ? 404 : current.equals("loading") ? 503 : 200;
                exchange.sendResponseHeaders(status, 0);
                try (exchange) {
                    var output = exchange.getResponseBody();
                    if (current.equals("loading")) {
                        output.write("{\"error\":{\"message\":\"Loading model\"}}".getBytes(StandardCharsets.UTF_8));
                        return;
                    }
                    if (current.equals("missing")) {
                        return;
                    }
                    output.write((": 시작\n\ndata: {\"choices\":[{\"finish_reason\":null,"
                        + "\"delta\":{\"role\":\"assistant\",\"content\":null}}]}\n\n")
                        .getBytes(StandardCharsets.UTF_8));
                    String part = "{\\\"rows\\\":[{\\\"c\\\":[\\\"2/3\\\",\\\"항목\\\","
                        + "\\\"10\\\",\\\"\\\",\\\"110\\\",\\\"\\\"],\\\"d\\\":[]}";
                    if (current.equals("bad")) {
                        part = "{\\\"rows\\\":[{\\\"c\\\":[1],\\\"d\\\":[]}";
                    }
                    if (current.equals("empty")) {
                        part = "{\\\"rows\\\":[";
                    }
                    output.write(("data: {\"choices\":[{\"delta\":{\"content\":\"" + part
                        + "\"},\"finish_reason\":null}]}\n\n").getBytes(StandardCharsets.UTF_8));
                    output.flush();
                    if (current.equals("pause")) {
                        try {
                            release.await(4, TimeUnit.SECONDS);
                        } catch (InterruptedException e) {
                            Thread.currentThread().interrupt();
                        }
                    }
                    if (current.equals("error")) {
                        output.write("data: {\"error\":{\"message\":\"generation failed\"}}\n\n"
                            .getBytes(StandardCharsets.UTF_8));
                        return;
                    }
                    String reason = switch (current) {
                        case "length" -> "\"length\"";
                        case "no-finish" -> "null";
                        default -> "\"stop\"";
                    };
                    output.write(("data: {\"choices\":[{\"delta\":{\"content\":\"]}\"},\"finish_reason\":"
                        + reason + "}]}\n\n").getBytes(StandardCharsets.UTF_8));
                    if (!current.equals("no-done")) {
                        output.write("data: {\"choices\":[],\"usage\":{}}\n\ndata: [DONE]\n\n"
                            .getBytes(StandardCharsets.UTF_8));
                    }
                }
            });
            server.start();
            return server;
        } catch (java.io.IOException e) {
            throw new IllegalStateException(e);
        }
    }
}
