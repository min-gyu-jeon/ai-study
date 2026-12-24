package kr.revisionapproval.project;
import org.springframework.data.jpa.repository.*;
import jakarta.persistence.LockModeType;
import java.util.*;
public interface ProjectRepository extends JpaRepository<Project, Long> {
    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select p from Project p where p.id=:id")
    Optional<Project> lock(long id);
    List<Project> findAllByOrderByCreatedAtDescIdDesc();
}
