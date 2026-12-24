package kr.revisionapproval.project;
import org.springframework.data.jpa.repository.*;
import jakarta.persistence.LockModeType;
import java.util.Optional;
public interface RevisionRepository extends JpaRepository<Revision, Long> {
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select r from Revision r where r.project.id=:id and r.seq=:seq")
    Optional<Revision> lock(long id, int seq);
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select r from Revision r where r.tokenHash=:hash")
    Optional<Revision> lockToken(String hash);
}
