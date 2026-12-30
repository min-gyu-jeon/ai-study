package kr.ledgerreader.ledger;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.List;
import kr.ledgerreader.common.ApiException;
import kr.ledgerreader.export.LedgerExport;
import kr.ledgerreader.quick.QuickReader;
import kr.ledgerreader.reader.VisionModel;
import org.springframework.core.io.ClassPathResource;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import tools.jackson.databind.ObjectMapper;

@RestController
@RequestMapping("/api")
class LedgerController {
    private final LedgerService service;
    private final VisionModel visionModel;
    private final QuickReader quick;
    private final LedgerExport excel;
    private final ObjectMapper json;

    LedgerController(LedgerService service, VisionModel visionModel, QuickReader quick, LedgerExport excel,
                     ObjectMapper json) {
        this.service = service;
        this.visionModel = visionModel;
        this.quick = quick;
        this.excel = excel;
        this.json = json;
    }

    record Update(Long version, String title, int year, String openingBalance, List<Row> rows) {
    }

    /** ready는 정밀 읽기, quick은 빠른 읽기를 쓸 수 있는지다. */
    record Engine(boolean ready, String model, String message, boolean quick) {
    }

    @GetMapping("/engine")
    Engine engine() {
        var precise = visionModel.engine();
        return new Engine(precise.ready(), precise.model(), precise.message(), quick.ready());
    }

    @GetMapping("/ledgers")
    List<LedgerView.ListEntry> list() {
        return service.list();
    }

    @PostMapping(value = "/ledgers", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    ResponseEntity<LedgerView> create(@RequestParam MultipartFile photo, @RequestParam String title,
                                      @RequestParam int year, @RequestParam(required = false) String openingBalance)
        throws IOException {
        var input = new LedgerInput(title, year, openingBalance, List.of());
        return ResponseEntity.accepted().body(service.create(input, Photo.validate(photo.getBytes()), true));
    }

    @PostMapping("/ledgers/sample")
    ResponseEntity<LedgerView> sample() throws IOException {
        var image = new ClassPathResource("sample/ledger.jpg");
        var data = new ClassPathResource("sample/ledger.json");
        if (!image.exists() || !data.exists()) {
            throw ApiException.missing();
        }
        try (var photo = image.getInputStream(); var input = data.getInputStream()) {
            return ResponseEntity.status(201).body(service.create(json.readValue(input, LedgerInput.class),
                Photo.validate(photo.readAllBytes()), false));
        }
    }

    @GetMapping("/ledgers/{id}")
    LedgerView get(@PathVariable long id) {
        return service.get(id);
    }

    @GetMapping("/ledgers/{id}/photo")
    ResponseEntity<byte[]> photo(@PathVariable long id) {
        var photo = service.photo(id);
        return ResponseEntity.ok().contentType(MediaType.parseMediaType(photo.type()))
            .header(HttpHeaders.CACHE_CONTROL, "private, no-store").body(photo.bytes());
    }

    @PutMapping("/ledgers/{id}")
    LedgerView update(@PathVariable long id, @RequestBody Update input) {
        if (input.version() == null) {
            throw ApiException.invalid("장부 버전을 입력해 주세요.");
        }
        return service.update(id, input.version(),
            new LedgerInput(input.title(), input.year(), input.openingBalance(), input.rows()));
    }

    record Restore(Long version) {
    }

    @PostMapping("/ledgers/{id}/restore")
    LedgerView restore(@PathVariable long id, @RequestBody Restore input) {
        if (input.version() == null) {
            throw ApiException.invalid("장부 버전을 입력해 주세요.");
        }
        return service.restore(id, input.version());
    }

    @DeleteMapping("/ledgers/{id}/notice")
    LedgerView dismissNotice(@PathVariable long id, @RequestParam long version) {
        return service.dismissNotice(id, version);
    }

    @PostMapping("/ledgers/{id}/read")
    ResponseEntity<LedgerView> read(@PathVariable long id) {
        return ResponseEntity.accepted().body(service.reread(id));
    }

    @PostMapping("/ledgers/{id}/cancel")
    LedgerView cancel(@PathVariable long id) {
        return service.cancel(id);
    }

    @DeleteMapping("/ledgers/{id}")
    ResponseEntity<Void> delete(@PathVariable long id) {
        service.delete(id);
        return ResponseEntity.noContent().build();
    }

    @GetMapping("/ledgers/{id}/export")
    ResponseEntity<byte[]> export(@PathVariable long id, @RequestParam long version) throws IOException {
        var data = service.export(id, version);
        String name = data.title().replaceAll("[\\p{C}\\\\/:*?\"<>|]", "_").strip() + ".xlsx";
        var attachment = ContentDisposition.attachment().filename(name, StandardCharsets.UTF_8).build();
        return ResponseEntity.ok()
            .contentType(MediaType.parseMediaType("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
            .header(HttpHeaders.CONTENT_DISPOSITION, attachment.toString()).body(excel.write(data.check(), data.notice()));
    }
}
