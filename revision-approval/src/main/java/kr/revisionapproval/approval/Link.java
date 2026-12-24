package kr.revisionapproval.approval;
import java.time.*;
import java.util.*;
import kr.revisionapproval.project.*;
public record Link(String token, Instant expiresAt) {
}
