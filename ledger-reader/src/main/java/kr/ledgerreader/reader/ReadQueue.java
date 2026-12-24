package kr.ledgerreader.reader;

import jakarta.annotation.PreDestroy;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import org.springframework.stereotype.Component;

/** 한 번에 한 장만 읽는다. H2 파일은 스레드 인터럽트로 닫힐 수 있어, 취소는 신호로만 알린다. */
@Component
public class ReadQueue {
    private final ExecutorService worker =
        Executors.newSingleThreadExecutor(Thread.ofPlatform().daemon().name("ledger-reader").factory());
    private final Map<Long, AtomicBoolean> cancellations = new ConcurrentHashMap<>();

    public void submit(long id, Consumer<BooleanSupplier> work) {
        var cancelled = new AtomicBoolean();
        cancellations.put(id, cancelled);
        worker.execute(() -> {
            try {
                if (!cancelled.get()) {
                    work.accept(cancelled::get);
                }
            } finally {
                cancellations.remove(id, cancelled);
            }
        });
    }

    public void cancel(long id) {
        var cancelled = cancellations.remove(id);
        if (cancelled != null) {
            cancelled.set(true);
        }
    }

    @PreDestroy
    void stop() throws InterruptedException {
        cancellations.values().forEach(cancelled -> cancelled.set(true));
        worker.shutdown();
        worker.awaitTermination(3, TimeUnit.SECONDS);
    }
}
