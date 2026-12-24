package kr.revisionapproval.approval;
import kr.revisionapproval.project.*;
import kr.revisionapproval.common.ApiException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import java.time.*;
import java.util.*;
import java.security.*;
import java.nio.charset.StandardCharsets;
@Service @Transactional
public class ApprovalService {
    private final RevisionRepository revisions;
    private final Clock clock;
    private final SecureRandom random = new SecureRandom();
    public ApprovalService(RevisionRepository revisions, Clock clock) {
        this.revisions = revisions;
        this.clock = clock;
    }
    private String hash(String token) {
        if (token == null || !token.matches("[A-Za-z0-9_-]{43}")) {
            throw ApiException.linkMissing();
        }
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                    .digest(token.getBytes(StandardCharsets.UTF_8)));
        }
        catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
    public Link issue(long id, int seq) {
        Revision r = revisions.lock(id, seq).orElseThrow(ApiException::missing);
        byte[] bytes = new byte[32];
        random.nextBytes(bytes);
        String token = Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
        r.issue(hash(token), clock.instant());
        return new Link(token, r.linkExpiresAt());
    }
    private Revision find(String token) {
        Revision r = revisions.lockToken(hash(token)).orElseThrow(ApiException::linkMissing);
        r.checkLink(clock.instant());
        return r;
    }
    public Approval view(String token, boolean maker) {
        Revision r = find(token);
        if (!maker) {
            r.markViewed(clock.instant());
        }
        return Approval.from(r);
    }
    public Approval decide(String token, String decision, String name, String note, long amount) {
        Revision r = find(token);
        if (decision == null) {
            throw ApiException.invalid();
        }
        r.decide(decision, ApiException.trim(name, 1, 40), ApiException.trim(note, 0, 300), amount, clock.instant());
        return Approval.from(r);
    }
}
