package kr.ledgerreader.ledger;

import java.time.Clock;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CancellationException;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import kr.ledgerreader.check.BalanceColumns;
import kr.ledgerreader.check.CrossCheck;
import kr.ledgerreader.check.LedgerCheck;
import kr.ledgerreader.check.SignedAmounts;
import kr.ledgerreader.common.ApiException;
import kr.ledgerreader.quick.QuickReader;
import kr.ledgerreader.reader.VisionModel;
import kr.ledgerreader.reader.ReadQueue;
import org.slf4j.LoggerFactory;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.ObjectMapper;

@Service
public class LedgerService {
    private static final TypeReference<List<Row>> ROWS = new TypeReference<>() {};
    private final LedgerRepository repository;
    private final ObjectMapper json;
    private final Clock clock;
    private final TransactionTemplate transaction;
    private final VisionModel visionModel;
    private final ReadQueue queue;
    private final QuickReader quick;

    LedgerService(LedgerRepository repository, ObjectMapper json, Clock clock, TransactionTemplate transaction,
                  VisionModel visionModel, ReadQueue queue, QuickReader quick) {
        this.repository = repository;
        this.json = json;
        this.clock = clock;
        this.transaction = transaction;
        this.visionModel = visionModel;
        this.queue = queue;
        this.quick = quick;
    }

    synchronized LedgerView create(LedgerInput input, Photo photo, boolean read) {
        var ledger = repository.saveAndFlush(
            new Ledger(input, json.writeValueAsString(input.rows()), photo, clock.instant(), read));
        if (read) {
            enqueue(ledger);
        }
        return view(ledger);
    }

    List<LedgerView.ListEntry> list() {
        return repository.listings().stream().map(item -> LedgerView.ListEntry.from(item,
            LedgerCheck.run(item.getYear(), item.getOpeningBalance(), rows(item.getRowsJson())).summary())).toList();
    }

    LedgerView get(long id) {
        return view(find(id));
    }

    Photo photo(long id) {
        return find(id).photo();
    }

    LedgerView update(long id, long version, LedgerInput input) {
        return transaction.execute(status -> {
            var ledger = lock(id);
            if (!"READY".equals(ledger.status()) || ledger.version() != version) {
                throw ApiException.conflict("장부가 바뀌었거나 읽는 중입니다. 새로고침해 주세요.");
            }
            ledger.replace(input, json.writeValueAsString(input.rows()));
            repository.flush();
            return view(ledger);
        });
    }

    LedgerView restore(long id, long version) {
        return transaction.execute(status -> {
            var ledger = lock(id);
            if (!"READY".equals(ledger.status()) || ledger.version() != version || !ledger.restorable()) {
                throw ApiException.conflict("이전 줄을 복원할 수 없습니다. 장부를 새로고침해 주세요.");
            }
            ledger.restore();
            repository.flush();
            return view(ledger);
        });
    }

    LedgerView dismissNotice(long id, long version) {
        return transaction.execute(status -> {
            var ledger = lock(id);
            if (!"READY".equals(ledger.status()) || ledger.version() != version) {
                throw ApiException.conflict("장부가 바뀌었거나 읽는 중입니다. 새로고침해 주세요.");
            }
            ledger.clearNotice();
            repository.flush();
            return view(ledger);
        });
    }

    synchronized LedgerView reread(long id) {
        var ledger = transaction.execute(status -> {
            var current = lock(id);
            if ("READING".equals(current.status())) {
                throw ApiException.conflict("이미 사진을 읽고 있습니다.");
            }
            current.begin();
            repository.flush();
            return current;
        });
        enqueue(ledger);
        return view(ledger);
    }

    synchronized LedgerView cancel(long id) {
        var result = transaction.execute(status -> {
            var ledger = lock(id);
            if (!"READING".equals(ledger.status())) {
                throw ApiException.conflict("현재 읽는 작업이 없습니다.");
            }
            ledger.fail("읽기를 취소했습니다. 다시 읽을 수 있습니다.", hasRows(ledger));
            repository.flush();
            return view(ledger);
        });
        queue.cancel(id);
        return result;
    }

    synchronized void delete(long id) {
        transaction.executeWithoutResult(status -> repository.delete(lock(id)));
        queue.cancel(id);
    }

    @EventListener(ApplicationReadyEvent.class)
    public synchronized void recover() {
        transaction.executeWithoutResult(status -> {
            for (long id : repository.pending()) {
                var ledger = lock(id);
                ledger.fail("서버가 다시 시작돼 읽기가 중단되었습니다. 다시 읽어 주세요.", hasRows(ledger));
            }
        });
    }

    record ExportData(String title, LedgerCheck.Result check, String notice) {
    }

    ExportData export(long id, long version) {
        var ledger = find(id);
        if (ledger.version() != version) {
            throw ApiException.conflict("장부가 바뀌었습니다. 새로고침해 주세요.");
        }
        var check = check(ledger);
        if (!"READY".equals(ledger.status()) || check.rows().isEmpty() || check.summary().blocked() > 0) {
            throw ApiException.conflict("읽기가 끝난 장부에 줄이 있어야 하며 합계 줄이나 해석할 수 없는 칸을 먼저 확인해 주세요.");
        }
        return new ExportData(ledger.title(), check, ledger.error());
    }

    private void enqueue(Ledger ledger) {
        long id = ledger.id();
        long attempt = ledger.attempt();
        queue.submit(id, cancelled -> read(id, attempt, cancelled));
    }

    private void read(long id, long attempt, BooleanSupplier cancelled) {
        try {
            var photo = repository.readPhoto(id, attempt);
            if (photo.isEmpty()) {
                return;
            }
            String opening = repository.findById(id).map(Ledger::openingBalance).orElse("");
            var draft = SignedAmounts.split(opening, quick.read(photo.get()));
            if (!draft.isEmpty()) {
                whileReading(id, attempt, ledger -> ledger.draft(json.writeValueAsString(draft)));
            }
            var precise = SignedAmounts.split(opening,
                visionModel.read(photo.get(), count -> progress(id, attempt, count), cancelled));
            var placed = BalanceColumns.place(opening, precise);
            var rows = placed.rows();
            var compared = CrossCheck.compare(rows, draft);
            var notices = new ArrayList<String>();
            if (placed.moved() > 0) {
                notices.add("잔액에 맞춰 %d줄의 금액을 수입과 지출 칸 사이에서 옮겼습니다. 사진과 비교해 주세요."
                    .formatted(placed.moved()));
            }
            if (compared.missed() > 0) {
                notices.add("다른 모델은 %d줄을 더 찾았습니다. 빠진 줄이 없는지 사진과 비교해 주세요."
                    .formatted(compared.missed()));
            }
            String notice = notices.isEmpty() ? null : String.join(" ", notices);
            whileReading(id, attempt, ledger -> ledger.complete(
                json.writeValueAsString(draft.isEmpty() ? rows : compared.rows()), notice, hasRows(ledger)));
        } catch (CancellationException ex) {
            // 취소한 쪽에서 이미 상태를 바꿨다.
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
        } catch (VisionModel.ReadFailure ex) {
            whileReading(id, attempt, ledger -> ledger.fail(ex.getMessage(), hasRows(ledger)));
        } catch (RuntimeException ex) {
            var safe = new RuntimeException(ex.getClass().getName());
            safe.setStackTrace(ex.getStackTrace());
            LoggerFactory.getLogger(LedgerService.class).error("Unexpected reader error", safe);
            whileReading(id, attempt,
                ledger -> ledger.fail("읽기 작업에 오류가 발생했습니다. 다시 읽어 주세요.", hasRows(ledger)));
        }
    }

    private void progress(long id, long attempt, int count) {
        whileReading(id, attempt, ledger -> ledger.progress(count));
    }

    /** 취소됐거나 새로 시작한 읽기가 있으면, 지난 읽기의 결과는 버린다. */
    private void whileReading(long id, long attempt, Consumer<Ledger> change) {
        transaction.executeWithoutResult(status ->
            repository.lock(id).filter(ledger -> ledger.reading(attempt)).ifPresent(change));
    }

    private boolean hasRows(Ledger ledger) {
        return !rows(ledger.rowsJson()).isEmpty();
    }

    private Ledger lock(long id) {
        return repository.lock(id).orElseThrow(ApiException::missing);
    }

    private Ledger find(long id) {
        return repository.findById(id).orElseThrow(ApiException::missing);
    }

    private List<Row> rows(String stored) {
        return json.readValue(stored, ROWS);
    }

    private LedgerView view(Ledger ledger) {
        var draft = ledger.draftJson() == null ? List.<Row>of() : rows(ledger.draftJson());
        return LedgerView.from(ledger, check(ledger), draft);
    }

    private LedgerCheck.Result check(Ledger ledger) {
        return LedgerCheck.run(ledger.year(), ledger.openingBalance(), rows(ledger.rowsJson()));
    }
}
