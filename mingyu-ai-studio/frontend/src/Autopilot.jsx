import React, { useState } from "react";

export function Artifact({ job, api }) {
  const [page, setPage] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  async function preview() {
    setLoading(true);
    setError("");
    try {
      setPage((await api("/artifact/" + job.id)).html);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }
  return (
    <div className="card artifact">
      {job.artifact && (
        <p>
          새 프로젝트 <strong>{job.artifact}</strong>
        </p>
      )}
      <p>
        파일 {job.diffs.length}개 ·{" "}
        {job.state === "적용 완료"
          ? "저장됨"
          : job.state === "복원 완료"
            ? "복원됨"
            : "미저장"}
      </p>
      {job.diffs.some((file) => file.file === "index.html") && (
        <button className="solid" onClick={preview} disabled={loading}>
          {loading ? "여는 중…" : "웹 결과 미리보기"}
        </button>
      )}
      {error && <p role="alert">{error}</p>}
      {page && (
        <iframe
          title="웹 결과 미리보기"
          sandbox="allow-scripts"
          referrerPolicy="no-referrer"
          srcDoc={page}
        />
      )}
    </div>
  );
}
