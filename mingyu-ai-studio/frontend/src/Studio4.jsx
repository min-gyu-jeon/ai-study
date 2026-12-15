import React, { useState, useEffect, useRef } from "react";
import {
  Monitor,
  Smartphone,
  RefreshCw,
  ArrowUp,
  MessagesSquare,
  Search,
  ShieldCheck,
  Cloud,
} from "lucide-react";

export function Preview({ api, project, job }) {
  const [html, set] = useState(""),
    [busy, wait] = useState(false),
    [log, report] = useState(""),
    [mobile, size] = useState(false),
    [draft, select] = useState(false),
    [errors, add] = useState([]),
    [version, reload] = useState(0);
  const frame = useRef();
  const [watch, track] = useState(false);
  useEffect(() => {
    if (!watch || busy || draft || !html) return;
    let stop = false,
      prev,
      t;
    async function poll() {
      try {
        const id = await api(
          "/source-version?project=" + encodeURIComponent(project),
        );
        if (stop) return;
        if (prev && id !== prev) {
          await build(false);
          return;
        }
        prev = id;
        t = setTimeout(poll, 3000);
      } catch (e) {
        if (!stop) {
          track(false);
          report(e.message);
        }
      }
    }
    poll();
    return () => {
      stop = true;
      clearTimeout(t);
    };
  }, [watch, busy, draft, html, project]);

  useEffect(() => {
    function receive(e) {
      if (
        e.source === frame.current?.contentWindow &&
        typeof e.data?.studioError === "string"
      )
        add((prev) =>
          Array.from(
            new Set([...prev, e.data.studioError.slice(0, 450)]),
          ).slice(-8),
        );
    }
    window.addEventListener("message", receive);
    return () => window.removeEventListener("message", receive);
  }, []);
  async function build(changed) {
    wait(true);
    add([]);
    set("");
    report("");
    select(changed);
    try {
      const result = await api("/web-preview", {
        project,
        key: changed ? job.id : "",
      });
      report(result.log);
      if (result.ok) set(result.html);
    } catch (e) {
      report(e.message);
    } finally {
      wait(false);
    }
  }
  return (
    <details className="panel webTest">
      <summary>웹 실행 · Vite 미리보기</summary>
      <p>
        격리된 복사본을 빌드합니다. 신뢰하는 프로젝트만 실행하세요. 외부 API와
        로그인은 연결되지 않습니다.
      </p>
      <div className="bar">
        <button disabled={busy} onClick={() => build(false)}>
          현재 소스 실행
        </button>
        {job?.diffs?.length > 0 && job.state !== "적용 완료" && (
          <button disabled={busy} onClick={() => build(true)}>
            수정안 실행
          </button>
        )}
        {busy && <span>빌드 중…</span>}
      </div>
      {html && (
        <>
          {!draft && (
            <label>
              <input
                type="checkbox"
                checked={watch}
                onChange={(e) => track(e.target.checked)}
              />
              현재 소스 변경 시 자동 빌드 · 3초 간격
            </label>
          )}
          <div className="bar">
            <b>{draft ? "수정안" : "현재 소스"}</b>
            <button aria-pressed={!mobile} onClick={() => size(false)}>
              <Monitor />
              PC
            </button>
            <button aria-pressed={mobile} onClick={() => size(true)}>
              <Smartphone />
              모바일
            </button>
            <button
              onClick={() => {
                add([]);
                reload(version + 1);
              }}
            >
              <RefreshCw />
              다시 열기
            </button>
            <button onClick={() => frame.current?.requestFullscreen?.()}>
              전체 화면
            </button>
            <button
              onClick={() => {
                track(false);
                set("");
              }}
            >
              실행 닫기
            </button>
          </div>
          <iframe
            key={version}
            ref={frame}
            sandbox="allow-scripts"
            referrerPolicy="no-referrer"
            srcDoc={html}
            title="실행 화면"
            style={{
              width: mobile ? "390px" : "100%",
              height: mobile ? 690 : 565,
              maxWidth: "100%",
              display: "block",
              margin: "auto",
            }}
          />
        </>
      )}
      {errors.map((err) => (
        <p key={err} className="red">
          {err}
        </p>
      ))}
      {log && (
        <details open={!html}>
          <summary>빌드 출력</summary>
          <pre>{log}</pre>
        </details>
      )}
    </details>
  );
}

export function Knowledge({ api, project }) {
  const [semantic, dense] = useState(false);
  const [q, type] = useState(""),
    [info, set] = useState(),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  async function search(refresh) {
    wait(true);
    fail("");
    try {
      set(await api("/knowledge", { project, query: q, refresh, semantic }));
    } catch (e) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  return (
    <div className="panel">
      <b>프로젝트 지식 검색</b>
      <p>
        파일과 함수, 모듈 참조를 로컬에서 색인합니다. 검색할 때 변경된 파일을
        갱신합니다.
      </p>
      <label>
        <input
          type="checkbox"
          checked={semantic}
          onChange={(e) => dense(e.target.checked)}
        />
        Qwen3 의미 검색 · CPU 처리로 시간이 걸립니다
      </label>
      <div className="bar">
        <input
          placeholder="예시 · 작업 취소를 처리하는 함수"
          value={q}
          onChange={(e) => type(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !busy) search(false);
          }}
        />
        <button disabled={busy} onClick={() => search(false)}>
          <Search />
          검색
        </button>
        <button disabled={busy} onClick={() => search(true)}>
          색인 재생성
        </button>
      </div>
      {error && <p className="red">{error}</p>}
      {info && (
        <>
          <small>
            파일 {info.files}개 · 코드 구간 {info.chunks}개 · 기호{" "}
            {info.symbols}개 · 갱신 {info.updated}개{" "}
            {info.fallback ||
              (info.embedded != null
                ? " · Qwen3 신규 벡터 " + info.embedded + "개"
                : "")}
          </small>
          {info.sources.map((s, i) => (
            <details key={s.file}>
              <summary>
                {s.file} · {s.line}행 {s.symbols.slice(0, 2).join(" / ")}
              </summary>
              <pre>{info.excerpts[i]}</pre>
            </details>
          ))}
        </>
      )}
    </div>
  );
}
export function Routing({
  local,
  engine,
  leader,
  setLeader,
  studio,
  meeting,
  meet,
  direct,
  chat,
  mode,
  revisions,
  revise,
  rag,
  index,
  project,
  models,
  semantic,
  dense,
}) {
  const available = studio.models;
  return (
    <div className="routing">
      <div className="bar">
        <div className="switch4">
          <button
            aria-pressed={!local}
            onClick={() => {
              engine("hybrid");
              chat(-1);
            }}
          >
            <Cloud />
            하이브리드
          </button>
          <button aria-pressed={local} onClick={() => engine("local")}>
            <ShieldCheck />
            로컬 전용
          </button>
        </div>
        {local && mode === "질문" && (
          <select
            aria-label="대화 상대"
            value={direct}
            onChange={(e) => chat(+e.target.value)}
          >
            <option value={-1}>총괄 민규</option>
            {studio.staff.slice(0, 5).map(([name, role], i) => (
              <option value={i} key={i}>
                {name} · {role} 1:1
              </option>
            ))}
          </select>
        )}
        {local && (direct < 0 || mode !== "질문") && (
          <select
            aria-label="로컬 총괄 모델"
            value={leader}
            onChange={(e) => setLeader(e.target.value)}
          >
            {[...new Set([leader, ...available])].filter(Boolean).map((m) => (
              <option key={m} value={m}>
                {m === studio.qwen4 ? "Qwen4 · GPU" : m}
                {available.includes(m) ? "" : " (연결 확인)"}
              </option>
            ))}
          </select>
        )}
        {local && direct >= 0 && mode === "질문" && (
          <small>{models[direct]}</small>
        )}
      </div>
      <div className="bar">
        {(!local || direct < 0 || mode !== "질문") && (
          <label>
            <input
              type="checkbox"
              checked={meeting}
              onChange={(e) => meet(e.target.checked)}
            />
            팀 회의
          </label>
        )}
        {project && (
          <label>
            <input
              type="checkbox"
              checked={rag}
              onChange={(e) => index(e.target.checked)}
            />
            프로젝트 RAG
          </label>
        )}
        {project && rag && (
          <label>
            <input
              type="checkbox"
              checked={semantic}
              onChange={(e) => dense(e.target.checked)}
            />
            Qwen3 의미 검색 · CPU
          </label>
        )}
        {mode === "수정안" && (
          <label>
            보류 시 재작업
            <select value={revisions} onChange={(e) => revise(+e.target.value)}>
              {[0, 1, 2, 3].map((n) => (
                <option key={n} value={n}>
                  {n ? n + "회" : "안 함"}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      {meeting && (!local || direct < 0 || mode !== "질문") && (
        <small>
          기획자와 리서처가 의견을 내고 검토자가 확인합니다. 수정안은 개발자에게
          보류 사유를 전달합니다.
        </small>
      )}
    </div>
  );
}

export function Follow({ j, api, open, local }) {
  const [text, type] = useState(""),
    [busy, wait] = useState(false),
    [error, fail] = useState("");
  async function send() {
    if (!text.trim() || busy) return;
    if (
      local &&
      j.engine !== "local" &&
      !confirm(
        "이 대화는 하이브리드입니다. 이전 대화와 코드 발췌를 Codex로 전송할까요? 로컬로 전환하려면 취소하고 새 대화를 시작하세요.",
      )
    )
      return;
    wait(true);
    try {
      const next = await api("/follow/" + j.id, { title: text });
      open(next.id);
    } catch (e) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  return (
    <div className="follow">
      <div>
        <MessagesSquare />
        <textarea
          rows={1}
          placeholder="이 대화에 이어서 질문하기"
          value={text}
          onChange={(e) => type(e.target.value)}
          onKeyDown={(e) => {
            if (
              e.key === "Enter" &&
              !e.shiftKey &&
              !e.nativeEvent.isComposing
            ) {
              e.preventDefault();
              send();
            }
          }}
        />
        <button
          className="solid"
          disabled={busy || !text.trim()}
          onClick={send}
          aria-label="이어서 질문 보내기"
        >
          <ArrowUp />
        </button>
      </div>
      <small>
        {j.engine === "local"
          ? "로컬 전용 · 외부 전송 없음"
          : "하이브리드 · 이전 대화와 코드 발췌를 Codex에 전달"}{" "}
        · 현재 대화 설정 유지
      </small>
      {error && <p className="red">{error}</p>}
    </div>
  );
}
