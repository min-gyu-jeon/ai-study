import results from "./role-results.json";
import React, { useEffect, useState } from "react";
import { BookOpen, Cpu, ExternalLink } from "lucide-react";
import "./studio6.css";

export function SkillList({
  studio,
  disabledSkills,
  disable,
  thinking,
  setThinking,
}) {
  return (
    <section className="skill6">
      <h2>Autopilot 4.0</h2>
      <label>
        <input
          type="checkbox"
          checked={thinking}
          onChange={(e) => setThinking(e.target.checked)}
        />
        일반 개발·디자인에도 Thinking 사용
      </label>
      <p>
        전용 Gemma 4와 Qwen 4의 고난도 작업·재시도·3개 파일 이상 검토는 자동으로
        추론합니다. 응답 시간이 길어질 수 있습니다.
      </p>
      <details>
        <summary>역할별 로컬 실측 · 각 역할 1문항, 총 24회</summary>
        {results.map((r) => (
          <p key={r.model + String(r.thinking)}>
            {r.model === "gemma" ? "Gemma 4 31B" : "Qwen 4 35B"} ·{" "}
            {r.thinking ? "켜기" : "끄기"} · 평균 {r.mean}초 · {r.passed}/6 정답
            ({r.roles.join(", ")})
          </p>
        ))}
        <p>
          짧은 정답형 문제 결과입니다. 전체 프로젝트의 성공률과 다를 수
          있습니다.
        </p>
      </details>
      <h2>직원별 GitHub 스킬</h2>
      <p>
        GitHub Awesome Copilot · 선택한 스킬의 아래 지침과 발췌문을 다음
        업무부터 사용합니다. GitHub에 게시하거나 외부 스크립트를 실행하지
        않습니다.
      </p>
      <div>
        {studio.githubSkills?.map((s) => (
          <div key={s.name}>
            <label>
              <input
                type="checkbox"
                checked={!disabledSkills.includes(s.name)}
                onChange={(e) =>
                  disable(
                    e.target.checked
                      ? disabledSkills.filter((n) => n !== s.name)
                      : [...disabledSkills, s.name],
                  )
                }
              />
              {studio.staff[s.role][0]} · {s.title}
            </label>
            <p>{s.guide}</p>
            <small>
              {s.keywords ? "자동 선택 키워드 · " + s.keywords : "역할 기본"}
            </small>
            <details>
              <summary>적용 원문</summary>
              {s.excerpt}
            </details>
            <a href={s.url} target="_blank" rel="noreferrer">
              {s.name} <ExternalLink size={13} />
            </a>
          </div>
        ))}
      </div>
    </section>
  );
}

export function Notes({
  api,
  project,
  projectMemory,
  enableMemory,
  semantic,
  dense,
}) {
  const [list, set] = useState([]),
    [text, write] = useState(""),
    [key, edit] = useState(""),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const query = "?project=" + encodeURIComponent(project);
  useEffect(() => {
    let stale = false;
    api("/memories" + query)
      .then((v) => {
        if (!stale) set(v);
      })
      .catch((e) => fail(e.message));
    return () => {
      stale = true;
    };
  }, [query]);
  async function update(id) {
    wait(true);
    fail("");
    try {
      const path =
        (id ? "/forget" : "/memories") +
        query +
        "&key=" +
        encodeURIComponent(id || key);
      set(await api(path, id ? {} : { text }));
      edit("");
      write("");
    } catch (e) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  return (
    <div className="notes6">
      <h3>
        <BookOpen /> {project}
      </h3>
      <label>
        <input
          type="checkbox"
          checked={projectMemory}
          onChange={(e) => enableMemory(e.target.checked)}
        />{" "}
        이 프로젝트의 새 작업 기록과 로컬 답변에 기억 사용
      </label>
      <label>
        <input
          type="checkbox"
          checked={semantic}
          onChange={(e) => dense(e.target.checked)}
        />
        Qwen3 의미 검색 · 기억 및 프로젝트 RAG (CPU)
      </label>
      <p>
        완료된 대화의 요청·답변 일부와 저장한 파일 목록을 이 PC에 보관합니다.
        로컬 요청에 관련 기억 최대 4건을 참고합니다. 삭제해도 원래 대화는
        남습니다.
      </p>
      <textarea
        value={text}
        maxLength={800}
        onChange={(e) => write(e.target.value)}
        placeholder="프로젝트 결정 사항이나 유지할 요구사항"
      />
      <div className="bar">
        <button
          className="solid"
          disabled={busy || !text.trim()}
          onClick={() => update()}
        >
          {key ? "수정 저장" : "기억 추가"}
        </button>
        {key && (
          <button
            onClick={() => {
              edit("");
              write("");
            }}
          >
            취소
          </button>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {list.map((r) => (
        <div key={r.id}>
          <hr />
          <small>{new Date(r.created * 1000).toLocaleString("ko-KR")}</small>
          <p>{r.text}</p>
          <div className="bar">
            <button
              disabled={busy}
              onClick={() => {
                write(r.text);
                edit(r.id);
                document.querySelector(".notes6 textarea")?.focus();
              }}
            >
              편집
            </button>
            <button
              disabled={busy}
              onClick={() => {
                if (confirm("이 기억을 삭제할까요?")) update(r.id);
              }}
            >
              삭제
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}

export function Monitor({ api, j, staff, live }) {
  const [hardware, set] = useState(null),
    [now, tick] = useState(Date.now());
  useEffect(() => {
    if (!live) return;
    let stale = false,
      timer;
    const clock = setInterval(() => tick(Date.now()), 1000);
    async function poll() {
      try {
        const v = await api("/metrics");
        if (!stale) set(v);
      } catch {
        if (!stale) set(null);
      }
      if (!stale) timer = setTimeout(poll, 5000);
    }
    poll();
    return () => {
      stale = true;
      clearTimeout(timer);
      clearInterval(clock);
    };
  }, [live, j.id]);
  const elapsed =
    live && j.started
      ? Math.max(0, Math.floor(now / 1000 - j.started))
      : j.seconds;
  const last = j.modelStats?.at(-1);
  const gpu = hardware?.gpu?.[0]?.split(",").map((x) => x.trim());
  return (
    <div className="monitor6">
      {live && (
        <>
          <b>
            <Cpu /> {j.activeName || staff[j.role]?.[0] || "팀"} ·{" "}
            {j.activeModel || j.models?.[j.role]}
          </b>
          <div role="status">{j.phase || j.events?.at(-1)?.message}</div>
        </>
      )}
      <small>
        {elapsed != null ? elapsed + "초 경과 · " : ""}
        {j.batchCount
          ? "작업 묶음 " + (j.batch || 1) + "/" + j.batchCount + " · "
          : ""}
        자동 수정 {j.repair || 0}회
      </small>
      {live && gpu && (
        <small>
          GPU {gpu[1]}% · VRAM {(Number(gpu[2]) / 1024).toFixed(1)} /{" "}
          {Math.round(Number(gpu[3]) / 1024)} GB
        </small>
      )}
      {last?.tokens && last.seconds > 0 && (
        <small>
          직전 응답 평균 {(last.tokens / last.seconds).toFixed(1)} 토큰/초
          {last.cachedTokens != null && " · 캐시 " + last.cachedTokens + "토큰"}
        </small>
      )}
      {j.agentGuideChars > 0 && <small>AGENTS.md · 지침 {j.agentGuideChars.toLocaleString()}자 적용</small>}
      {j.memorySearch && (
        <small>
          {j.memorySearch} · 기억 {j.memoryCount}건 참조
        </small>
      )}
      {j.modelStats?.some((s) => s.thinking) && (
        <small>
          Thinking 사용 {j.modelStats.filter((s) => s.thinking).length}회
        </small>
      )}
      {j.appliedLessons?.length > 0 && (
        <details>
          <summary>
            이전 작업에서 반영한 주의점 {j.appliedLessons.length}개
          </summary>
          {j.appliedLessons.map((s) => (
            <p key={s}>{s}</p>
          ))}
        </details>
      )}
      {j.recoveries > 0 && <small>체크포인트 복구 {j.recoveries}회</small>}
      {j.usedSkills?.length > 0 && (
        <details>
          <summary>사용한 스킬 {j.usedSkills.length}개</summary>
          {j.usedSkills.map((s, i) => (
            <small key={i}>
              {staff[s.role]?.[0]} · {s.name}
            </small>
          ))}
        </details>
      )}
      <details>
        <summary>작업 이력</summary>
        {j.events
          ?.slice()
          .reverse()
          .map((e, i) => (
            <small key={i}>
              {new Date(e.time * 1000).toLocaleTimeString("ko-KR")} ·{" "}
              {e.message}
            </small>
          ))}
      </details>
    </div>
  );
}
