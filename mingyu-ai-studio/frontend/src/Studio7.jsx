import React, { useState } from "react";
import "./studio7.css";

function rollup(jobs, role) {
  const finished = jobs.filter(
    (j) =>
      ["검토 대기", "완료", "복원 완료", "적용 완료", "보류", "오류"].includes(
        j.state,
      ) &&
      !j.restoreFrom &&
      (role == null || j.route?.includes(role)),
  );
  const success = finished.filter((j) => !["보류", "오류"].includes(j.state));
  const stats = finished.flatMap((j) =>
    (j.modelStats || []).filter((s) => role == null || s.role === role),
  );
  const skills = [
    ...new Set(
      finished.flatMap((j) =>
        (j.usedSkills || []).filter((s) => s.role === role).map((s) => s.name),
      ),
    ),
  ];
  const retries = finished.filter((j) => j.repair > 0).length;
  return {
    total: finished.length,
    good: success.length,
    level: 1 + Math.floor(success.length / 5),
    stats,
    skills,
    retries,
  };
}

export function Growth({ jobs, role }) {
  const { total, good, level, skills, retries, stats } = rollup(jobs, role);
  return (
    <div className="growth7">
      <b>
        Lv. {level} · 참여 {total}건
      </b>
      <progress max={5} value={good % 5} />
      <small>
        참여 업무 통과 {good}건{" "}
        {total > 0 ? "(" + Math.round((good / total) * 100) + "%)" : ""} ·
        재작업 {retries}건{" "}
        {stats.length > 0 &&
          "· 평균 호출 " +
            (stats.reduce((a, r) => a + r.seconds, 0) / stats.length).toFixed(
              1,
            ) +
            "초"}
      </small>
      {skills.length > 0 && (
        <small>사용 스킬 · {skills.slice(0, 4).join(" · ")}</small>
      )}
    </div>
  );
}

export function Usage({ jobs, studio }) {
  const stats = jobs.flatMap((j) => j.modelStats || []);
  const calls = jobs.reduce((a, j) => a + (j.calls || 0), 0);
  return (
    <section className="card usage7">
      <h2>팀 성과와 사용량</h2>
      <p>
        전체 기록 · 외부 요청 {calls}회 · 로컬 응답{" "}
        {stats
          .filter((s) => !s.external)
          .reduce((a, s) => a + (s.tokens || 0), 0)
          .toLocaleString()}
        토큰
      </p>
      <small>
        응답 토큰은 모델이 보고한 수치만 합산합니다. 구독 잔여량과 청구액은
        제공되지 않습니다.
      </small>
      <div className="models7">
        {[...new Set(stats.map((s) => s.model))].map((model) => {
          const group = stats.filter((s) => s.model === model);
          const timed=group.filter(s=>s.seconds>0 && s.tokens>0);
          const speed=timed.reduce((a,s)=>a+s.tokens,0)/timed.reduce((a,s)=>a+s.seconds,0);
          return (
            <div key={model}>
              <b>{model}</b> · {group.length}회 · 평균{" "}
              {(
                group.reduce((a, s) => a + s.seconds, 0) / group.length
              ).toFixed(1)}
              초 {timed.length>0 && " · 요청 시간 기준 "+speed.toFixed(1)+" 토큰/초"}
            </div>
          );
        })}
      </div>
      <div className="team7">
        {studio.staff.map(([name, role], i) => (
          <article key={i}>
            <b>
              {name} · {role}
            </b>
            <Growth jobs={jobs} role={i} />
          </article>
        ))}
      </div>
      <small>
        참여 업무 5건 통과마다 1레벨 상승합니다. 자동 배정은 최근 100건 중
        역할별 모델마다 5건 이상 기록된 경우 첫 시도 성공률이 10%p 이상 높은
        모델을 우선합니다.
      </small>
    </section>
  );
}

export function Versions({ api, jobs, project, enter }) {
  const [message, set] = useState("");
  const [busy, wait] = useState(false);
  const rows = jobs.filter(
    (j) =>
      (j.artifact || j.project) === project &&
      ["적용 완료", "복원 완료"].includes(j.state),
  );
  async function compare(id, before = false) {
    wait(true);
    try {
      enter(await api("/versions/" + id + (before ? "?before=true" : ""), {}));
    } catch (e) {
      set(e.message);
    } finally {
      wait(false);
    }
  }
  return (
    <div className="versions7">
      <p>
        선택한 작업의 변경 파일을 현재 내용과 비교합니다. 승인 전에는 저장되지
        않습니다. 다른 작업에서 추가한 파일은 유지됩니다.
      </p>
      {message && <p role="alert">{message}</p>}
      {!rows.length && <p>저장된 버전이 없습니다.</p>}
      {rows.map((j) => (
        <article key={j.id}>
          <small>
            {new Date(j.time * 1000).toLocaleString()} · {j.state}{" "}
            {j.reviewParts ? "· 검토 통과" : ""}
          </small>
          <h3>{j.title}</h3>
          <button disabled={busy} onClick={() => compare(j.id)}>
            저장 버전 비교
          </button>
          {j.hasSnapshot && (
            <button disabled={busy} onClick={() => compare(j.id, true)}>
              작업 전 원본 비교
            </button>
          )}
        </article>
      ))}
    </div>
  );
}

export function Brief({ jobs, enter }) {
  const [since, set] = useState(() =>
    (() => {
      let v = localStorage.getItem("studio.seen7");
      if (!v) {
        v = String(Date.now() / 1000);
        localStorage.setItem("studio.seen7", v);
      }
      return Number(v);
    })(),
  );
  const updates = jobs.filter(
    (j) =>
      j.ended > since &&
      ["검토 대기", "보류", "오류", "완료"].includes(j.state),
  );
  if (!updates.length) return null;
  return (
    <details className="brief7">
      <summary>
        새 결과 {updates.length}건 · 승인 대기{" "}
        {updates.filter((j) => j.state === "검토 대기").length}건
      </summary>
      {updates.slice(0, 6).map((j) => (
        <button key={j.id} onClick={() => enter(j)}>
          {j.state} · {j.title.slice(0, 42)}
        </button>
      ))}
      <button
        onClick={() => {
          const t = Date.now() / 1000;
          localStorage.setItem("studio.seen7", t);
          set(t);
        }}
      >
        모두 확인
      </button>
    </details>
  );
}
