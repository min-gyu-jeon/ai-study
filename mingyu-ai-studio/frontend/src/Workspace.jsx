import { Knowledge, Preview } from "./Studio4";
import React, { useEffect, useState, useRef } from "react";
import {
  Files,
  Clock3,
  ArrowUpRight,
  CheckCircle2,
  Activity,
  ChevronRight,
  Plus,
  Copy,
} from "lucide-react";
import "./workspace.css";

const time = (n) => new Date(n * 1000).toLocaleString("ko-KR");
const pending = (j) => ["진행 중", "대기", "취소 중"].includes(j.state);
const toggle = (arr, x) =>
  arr.includes(x) ? arr.filter((i) => i !== x) : [...arr, x];
const roles = ["기획", "리서치", "백엔드", "UI/UX", "검토", "총괄", "프론트엔드", "QA", "AI 엔지니어"];
export function stored(key, initial) {
  const [val, set] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("v3." + key)) ?? initial;
    } catch {
      return initial;
    }
  });
  return [
    val,
    (next) => {
      localStorage.setItem("v3." + key, JSON.stringify(next));
      set(next);
    },
  ];
}
function CopyText({ text }) {
  const [message, set] = useState("복사");
  return (
    <button
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          set("복사됨");
        } catch {
          set("복사 실패");
        }
      }}
    >
      <Copy />
      {message}
    </button>
  );
}
const RichAnswer = React.lazy(() => import("./Answer"));
export function Answer({ text }) {
  return (
    <React.Suspense fallback={<pre>{text}</pre>}>
      <RichAnswer text={text} />
    </React.Suspense>
  );
}
export function Board({ jobs, open, results = false }) {
  const [q, search] = useState("");
  const rows = jobs.filter((j) =>
    (j.title + j.project + j.mode + j.state)
      .toLowerCase()
      .includes(q.toLowerCase()),
  );
  const columns = results
    ? [
        ["파일 저장", ["적용 완료"]],
        ["검토·보류", ["검토 대기", "보류"]],
        ["답변·복원", ["완료", "복원 완료"]],
      ]
    : [
        ["대기 · 예약", ["대기"]],
        ["실행", ["진행 중", "취소 중"]],
        ["승인 대기", ["검토 대기"]],
        ["재작업 필요", ["보류"]],
        ["종료", ["완료", "적용 완료", "복원 완료", "중단", "오류", "취소"]],
      ];
  return (
    <div className="ws">
      <input
        placeholder="요청 · 프로젝트 · 상태 검색"
        value={q}
        onChange={(e) => search(e.target.value)}
      />
      <div className="lanes">
        {columns.map(([name, states]) => {
          const items = rows.filter((j) => states.includes(j.state));
          if (states[0] === "대기")
            items.sort((a, b) => b.priority - a.priority || a.due - b.due);
          return (
            <div key={name}>
              <h3>
                {name} · {items.length}
              </h3>
              {!items.length && <small>작업 없음</small>}
              {items.map((j) => (
                <button key={j.id} onClick={() => open(j.id)}>
                  <small>
                    {j.project || "일반"} · {j.mode}
                  </small>
                  <b>{j.title}</b>
                  <span>
                    {j.state} {j.priority === 2 ? "· 긴급" : ""}
                  </span>
                  <small>
                    {time(j.due || j.time)} {j.repeat ? "· 반복" : ""}
                  </small>
                </button>
              ))}
            </div>
          );
        })}
      </div>
    </div>
  );
}
export function Explorer({
  api,
  studio,
  project,
  choose,
  selected,
  pick,
  start,
  memory,
  remember,
}) {
  const [q, search] = useState(""),
    [rows, set] = useState([]),
    [file, view] = useState(null),
    [error, fail] = useState(""),
    [report, log] = useState(""),
    [busy, wait] = useState(false);
  const prefix = "/files?project=" + encodeURIComponent(project);
  useEffect(() => {
    if (!project) return;
    let stale = false;
    const t = setTimeout(
      () =>
        api(prefix + "&q=" + encodeURIComponent(q || "*"))
          .then((r) => {
            if (!stale) {
              set(r);
              fail("");
            }
          })
          .catch((e) => {
            if (!stale) fail(e.message);
          }),
      280,
    );
    return () => {
      stale = true;
      clearTimeout(t);
    };
  }, [q, project]);
  async function run(kind) {
    wait(true);
    log("격리된 복사본에서 검사 중…");
    try {
      const r = await api("/check", { project, kind });
      log((r.ok ? "통과" : "실패 또는 테스트 없음") + "\n" + r.log);
    } catch (e) {
      log(e.message);
    } finally {
      wait(false);
    }
  }
  return (
    <div className="ws">
      <div className="bar">
        <select
          aria-label="탐색 프로젝트"
          value={project}
          onChange={(e) => choose(e.target.value)}
        >
          <option value="">프로젝트 선택</option>
          {Object.keys(studio.projects).map((p) => (
            <option key={p}>{p}</option>
          ))}
        </select>
        {project && (
          <>
            <button className="primary" onClick={start}>
              {selected.length
                ? selected.length + "개 파일로 요청"
                : "자동 탐색으로 요청"}
              <ArrowUpRight />
            </button>
            <button onClick={() => pick([])}>선택 해제</button>
          </>
        )}
      </div>
      {!project ? (
        <div className="cards">
          {Object.entries(studio.projects).map(([p, n]) => (
            <button key={p} onClick={() => choose(p)}>
              <Files />
              <b>{p}</b>
              <small>파일 {n}개</small>
            </button>
          ))}
        </div>
      ) : (
        <>
          <div className="panel">
            <div className="bar">
              <b>프로젝트 기억</b>
              <small>
                이 브라우저에 저장 · 요청마다 선택한 총괄과 담당자에게 전달
              </small>
            </div>
            <textarea
              maxLength={2000}
              value={memory}
              onChange={(e) => remember(e.target.value)}
              placeholder="코딩 규칙, 기술 스택, 합의한 요구사항을 기록하세요."
            />
          </div>
          <div className="explore">
            <div className="panel">
              <input
                value={q}
                onChange={(e) => search(e.target.value)}
                placeholder="파일명 또는 본문 검색"
              />
              <small>
                텍스트 파일 {rows.length}개 · 선택 {selected.length}/6
              </small>
              {error && <p className="red">{error}</p>}
              <div className="paths">
                {rows.map((f) => (
                  <div key={f} className={file?.name === f ? "chosen" : ""}>
                    <input
                      aria-label={f + " 선택"}
                      type="checkbox"
                      checked={selected.includes(f)}
                      disabled={selected.length >= 6 && !selected.includes(f)}
                      onChange={() => pick(toggle(selected, f))}
                    />
                    <button
                      onClick={async () => {
                        try {
                          view({
                            name: f,
                            ...(await api(
                              prefix + "&name=" + encodeURIComponent(f),
                            )),
                          });
                        } catch (e) {
                          fail(e.message);
                        }
                      }}
                    >
                      {f}
                    </button>
                  </div>
                ))}
              </div>
            </div>
            <div className="panel">
              {file ? (
                <>
                  <div className="bar">
                    <b>{file.name}</b>
                    <CopyText text={file.source} />
                  </div>
                  <pre className="source">{file.source}</pre>
                </>
              ) : (
                <p>
                  경로를 누르면 파일 내용을 확인할 수 있습니다. 체크한 파일의
                  관련 부분만 요청에 첨부합니다. 선택하지 않으면 3개를 먼저
                  검색하며 총괄이 최대 3개를 더 참조할 수 있습니다.
                </p>
              )}
            </div>
          </div>
          <Knowledge api={api} project={project} />
          <Preview api={api} project={project} />
          <div className="panel">
            <b>현재 소스 검사</b>
            <p>
              네트워크가 차단된 임시 복사본에서 프로젝트 코드를 실행합니다.
              설치된 의존성을 사용합니다.
            </p>
            <div className="bar">
              <button disabled={busy} onClick={() => run("python")}>
                Python 테스트
              </button>
              <button disabled={busy} onClick={() => run("build")}>
                Vite 빌드
              </button>
            </div>
            {report && <pre>{report}</pre>}
          </div>
        </>
      )}
    </div>
  );
}
export function Options({
  options: o,
  update,
  mode,
  project,
  selected,
  go,
  auto,
  skills,
  profiles,
}) {
  return (
    <div className="ws opts">
      {o.parent && (
        <div className="bar">
          이전 대화 연결됨 · 최근 5회
          <button onClick={() => update({ parent: "" })}>연결 해제</button>
        </div>
      )}
      <div className="bar">
        {project && (
          <button onClick={() => go(1)}>
            <Files />
            {selected.length
              ? "선택 " + selected.length + "개"
              : "참조 파일 선택"}
          </button>
        )}
        {selected.map((f) => (
          <small key={f}>{f}</small>
        ))}
      </div>
      <details>
        <summary>
          담당자 · 우선순위 · 예약{" "}
          {o.due ? " / " + o.due.replace("T", " ") : ""}{" "}
          {o.helpers.length ? " / " + o.helpers.length + "명 추가" : ""}
        </summary>
        <p>자동 배정에 추가할 담당자</p>
        <div className="bar">
          {roles.map((s, i) => i !== 5 && (
            <label key={i}>
              <input
                type="checkbox"
                checked={o.helpers.includes(i)}
                onChange={() => update({ helpers: toggle(o.helpers, i) })}
              />
              {s}
            </label>
          ))}
        </div>
        <div className="bar">
          <label>
            우선순위
            <select
              value={o.priority}
              onChange={(e) => update({ priority: +e.target.value })}
            >
              <option value={0}>일반</option>
              <option value={1}>높음</option>
              <option value={2}>긴급</option>
            </select>
          </label>
          <label>
            예약 시각
            <input
              type="datetime-local"
              value={o.due}
              onChange={(e) => update({ due: e.target.value })}
            />
          </label>
          <select
            aria-label="반복"
            value={o.repeat}
            onChange={(e) => update({ repeat: +e.target.value })}
          >
            <option value={0}>한 번</option>
            <option value={1}>매일</option>
            <option value={7}>매주</option>
          </select>
        </div>
        <small>
          서비스 실행 중 순서대로 처리하며 반복 작업은 다음 회차를 자동
          등록합니다. 오류 시 반복을 중지합니다.
        </small>
      </details>
      {mode === "수정안" && (
        <div className="bar">
          <label>
            새 파일
            <input
              value={o.newFile}
              onChange={(e) => update({ newFile: e.target.value })}
              pattern="^[\w./\-]+\.\w{1,5}$"
              title="영문, 숫자, . _ - / 만 사용"
              placeholder="선택 · 기존 폴더/파일.py"
            />
          </label>
          <label>
            저장 전 검사
            <select
              value={o.check}
              onChange={(e) => update({ check: e.target.value })}
            >
              <option value="">기본 대조</option>
              <option value="python">Python 구문 검사</option>
              <option value="unittest">Python unittest</option>
              <option value="build">Vite 빌드</option>
            </select>
          </label>
        </div>
      )}
      {(skills.length > 0 || profiles.length > 0 || o.repeat > 0 || o.due) && (
        <small>
          스킬 {skills.length}개 · 사용자 프로필 {profiles.length}개 · 수정안은
          직접 승인 후 저장
        </small>
      )}
    </div>
  );
}
export function TeamEditor({ api, items, set, skill = false }) {
  const empty = skill
    ? { name: "", roles: [], text: "", keyword: "", active: false }
    : { role: 0, name: "", prompt: "", active: false };
  const [draft, edit] = useState(empty),
    [url, link] = useState(""),
    [error, fail] = useState("");
  const change = (x) => edit({ ...draft, ...x });
  function save() {
    const rest = items.filter((i) => i.id !== draft.id);
    if (!skill && draft.active)
      rest.forEach((i) => {
        if (i.role === draft.role) i.active = false;
      });
    if (!draft.id && items.length >= (skill ? 20 : 15)) {
      fail("등록 가능한 항목 수를 초과했습니다.");
      return;
    }
    const old = items.find((i) => i.id === draft.id);
    const versions =
      skill && old && old.text !== draft.text
        ? [
            { text: old.text, time: Date.now() / 1000 },
            ...(old.versions || []),
          ].slice(0, 3)
        : draft.versions;
    set([...rest, { ...draft, versions, id: draft.id || crypto.randomUUID() }]);
    edit(empty);
    link("");
    fail("");
  }
  return (
    <div className="ws">
      <div className="panel">
        <h2>{skill ? "스킬 라이브러리" : "직원 프로필"}</h2>
        <p>
          {skill
            ? "공개 SKILL.md의 지침만 전달합니다. 스크립트는 실행하지 않습니다. 내용을 검토하고 활성화하세요."
            : "같은 역할에는 프로필 하나만 활성화됩니다. 기본 역할과 승인 절차는 유지됩니다."}
        </p>
        {items.map((i) => (
          <div key={i.id} className="bar item">
            <b>{i.name}</b>
            <small>
              {i.active ? "활성" : "꺼짐"} ·{" "}
              {skill ? i.roles.map((r) => roles[r]).join(", ") : roles[i.role]}
            </small>
            <button onClick={() => edit(i)}>편집</button>
            <button
              onClick={() => {
                if (confirm("삭제할까요?")) {
                  set(items.filter((x) => x.id !== i.id));
                  edit(empty);
                }
              }}
            >
              삭제
            </button>
          </div>
        ))}
      </div>
      <div className="panel">
        <h3>{draft.id ? "편집" : "새로 등록"}</h3>
        {skill && (
          <div className="bar">
            <input
              placeholder="https://github.com/…/blob/main/…/SKILL.md"
              value={url}
              onChange={(e) => link(e.target.value)}
            />
            <button
              onClick={async () => {
                try {
                  const r = await api("/skill", { url });
                  change({ ...r, active: false });
                  fail("");
                } catch (e) {
                  fail(e.message);
                }
              }}
            >
              GitHub에서 읽기
            </button>
          </div>
        )}
        {error && <p className="red">{error}</p>}
        <div className="bar">
          <input
            value={draft.name}
            maxLength={50}
            placeholder="이름"
            onChange={(e) => change({ name: e.target.value })}
          />
          {skill ? (
            <input
              value={draft.keyword}
              placeholder="요청에 포함할 키워드 · 비우면 항상"
              onChange={(e) => change({ keyword: e.target.value })}
            />
          ) : (
            <select
              value={draft.role}
              onChange={(e) => change({ role: +e.target.value })}
            >
              {roles.map((r, i) => i !== 5 && (
                <option key={r} value={i}>
                  {r}
                </option>
              ))}
            </select>
          )}
        </div>
        {skill && (
          <div className="bar">
            {roles.map((r, i) => i !== 5 && (
              <label key={r}>
                <input
                  type="checkbox"
                  checked={draft.roles.includes(i)}
                  onChange={() => change({ roles: toggle(draft.roles, i) })}
                />
                {r}
              </label>
            ))}
          </div>
        )}
        {skill &&
          draft.versions?.map((v) => (
            <button
              key={v.time}
              onClick={() => change({ text: v.text, active: false })}
            >
              {time(v.time)} 이전 지침 불러오기
            </button>
          ))}
        <textarea
          rows={6}
          placeholder="업무 지침을 입력하세요."
          value={skill ? draft.text : draft.prompt}
          onChange={(e) =>
            change({ [skill ? "text" : "prompt"]: e.target.value })
          }
        />
        <small>
          담당자별 지침 합계 중 앞 6,000자만 사용합니다. 브라우저에 저장됩니다.
        </small>
        <div className="bar">
          <label>
            <input
              type="checkbox"
              checked={draft.active}
              onChange={(e) => change({ active: e.target.checked })}
            />
            활성화
          </label>
          <button
            className="primary"
            disabled={
              !draft.name.trim() ||
              (skill
                ? !draft.roles.length ||
                  !draft.text.trim() ||
                  draft.text.length > 60000
                : !draft.prompt.trim())
            }
            onClick={save}
          >
            저장
          </button>
          <button onClick={() => edit(empty)}>초기화</button>
        </div>
      </div>
    </div>
  );
}
export function MonitorPage({ api, jobs, studio }) {
  const [data, set] = useState({}),
    [err, fail] = useState(""),
    [busy, wait] = useState(false),
    [message, tell] = useState("");
  async function manage(model, load) {
    wait(true);
    tell("처리 중…");
    try {
      await api("/model", { model, load });
      set(await api("/metrics"));
      tell("변경 완료");
    } catch (e) {
      tell(e.message);
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    let stop = false,
      t;
    async function poll() {
      try {
        const r = await api("/metrics");
        if (!stop) {
          set(r);
          fail("");
        }
      } catch (e) {
        if (!stop) fail(e.message);
      }
      if (!stop) t = setTimeout(poll, 6000);
    }
    poll();
    return () => {
      stop = true;
      clearTimeout(t);
    };
  }, []);
  const stats = jobs.flatMap((j) => j.modelStats || []);
  const done = jobs.filter((j) =>
    ["완료", "적용 완료", "복원 완료", "오류", "보류", "중단"].includes(
      j.state,
    ),
  );
  return (
    <div className="ws">
      <div className="panel">
        <h2>시스템 자원</h2>
        {err && <p>{err}</p>}
        {data.ram && (
          <>
            <p>RAM · {data.ram.join(" / ")} GiB</p>
            <progress value={data.ram[0]} max={data.ram[1]} />
          </>
        )}
        {data.gpu?.map((row) => {
          const [name, util, used, total] = row.split(",");
          return (
            <div key={row}>
              <p>
                {name} · GPU {util}%
              </p>
              <progress max="100" value={util} />
              <p>
                VRAM · {used} / {total} MiB
              </p>
              <progress max={total} value={used} />
            </div>
          );
        }) || <p>GPU 정보 없음</p>}
        <p>Qwen4 · {studio.qwenReady ? "준비됨" : "연결 확인 필요"}</p>
        <p>대화 모델 · {studio.chatModel || "기본 로컬 모델"}</p>
        <p>Ollama 메모리에 로드된 모델 · {data.loaded?.join(", ") || "없음"}</p>
        {studio.models
          .filter((m) => m !== studio.qwen4 && m !== studio.chatModel)
          .map((m) => (
            <div className="bar" key={m}>
              {m}
              <button
                disabled={busy}
                onClick={() => manage(m, !data.loaded?.includes(m))}
              >
                {data.loaded?.includes(m) ? "메모리 해제" : "5분 로드"}
              </button>
            </div>
          ))}
        <small>{message}</small>
      </div>
      <div className="panel">
        <h2>작업 통계</h2>
        <p>
          종료 {done.length}건 · 답변 또는 적용 완료{" "}
          {
            done.filter((j) =>
              ["완료", "적용 완료", "복원 완료"].includes(j.state),
            ).length
          }
          건 · 오류 {done.filter((j) => j.state === "오류").length}건
        </p>
        <p>
          기록된 외부 AI 호출 시도 {jobs.reduce((n, j) => n + (j.calls || 0), 0)}
          회 · 로컬 단계 완료 {stats.length}회
        </p>
        {[...new Set(stats.map((s) => s.model))].map((model) => {
          const rows = stats.filter((s) => s.model === model);
          const last = rows.find((r) => r.rate || r.effective);
          return (
            <p key={model}>
              {model} · {rows.length}회 · 단계 평균{" "}
              {(rows.reduce((n, r) => n + r.seconds, 0) / rows.length).toFixed(
                1,
              )}
              초{" "}
              {last &&
                " · 최근 " +
                  (last.rate ? "생성 " : "요청 평균 ") +
                  (last.rate || last.effective) +
                  " 토큰/초"}
            </p>
          );
        })}
        <small>
          업데이트 이후 작업 기준 · 단계 시간은 재시도와 검사 시간을 포함합니다.
        </small>
      </div>
      <div className="panel">
        <h2>외부 연동</h2>
        <p>
          GitHub · {data.github ? "토큰 설정됨" : "STUDIO_GITHUB_TOKEN 필요"}
        </p>
        <p>
          Notion · {data.notion ? "토큰 설정됨" : "STUDIO_NOTION_TOKEN 필요"}
        </p>
        <small>
          API 서비스 환경에 설정한 뒤 작업 상세에서 전송합니다. 토큰은 화면에
          입력하지 마세요.
        </small>
      </div>
    </div>
  );
}
function Publish({ api, j, jobs }) {
  const [service, select] = useState("notion"),
    [target, set] = useState(""),
    [prefix, path] = useState(j.project),
    [title, name] = useState(j.title.slice(0, 95)),
    [text, edit] = useState(j.title + "\n" + (j.final || j.state)),
    [error, fail] = useState(""),
    [url, link] = useState(""),
    [busy, wait] = useState(false);
  function digest(days) {
    const after = new Date();
    after.setHours(0, 0, 0, 0);
    after.setDate(after.getDate() - days + 1);
    name(days === 1 ? "오늘의 작업 일지" : "최근 7일 작업 보고서");
    edit(
      jobs
        .filter((r) => r.time * 1000 >= +after)
        .map(
          (r) =>
            time(r.time) +
            " · " +
            (r.project || "일반") +
            " · " +
            r.state +
            "\n" +
            r.title,
        )
        .join("\n\n"),
    );
  }
  async function send() {
    if (
      !confirm(
        service === "github"
          ? "저장된 변경 파일 전체를 " +
              target +
              "의 새 브랜치로 보내고 초안 PR을 만들까요?"
          : "표시된 제목과 본문으로 Notion 페이지를 만들까요?",
      )
    )
      return;
    wait(true);
    fail("");
    link("");
    try {
      link(
        (
          await api("/publish/" + j.id, {
            service,
            target,
            prefix,
            title,
            text,
            confirm: true,
          })
        ).url,
      );
    } catch (e) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  return (
    <details className="panel">
      <summary>외부 연동 · 개발 일지와 GitHub</summary>
      <div className="bar">
        <select
          value={service}
          onChange={(e) => {
            select(e.target.value);
            set("");
            link("");
            fail("");
          }}
        >
          <option value="notion">Notion 페이지</option>
          <option value="github" disabled={j.state !== "적용 완료"}>
            GitHub · 저장 완료 시 사용 가능
          </option>
        </select>
        <input
          value={target}
          placeholder={
            service === "github" ? "owner/repo" : "Notion 상위 페이지 ID"
          }
          onChange={(e) => set(e.target.value)}
        />
      </div>
      <input
        placeholder="제목"
        value={title}
        onChange={(e) => name(e.target.value)}
      />
      {service === "notion" ? (
        <>
          <div className="bar">
            <button onClick={() => digest(1)}>오늘 일지</button>
            <button onClick={() => digest(7)}>주간 보고서</button>
          </div>
          <textarea
            rows={7}
            value={text}
            onChange={(e) => edit(e.target.value)}
          />
        </>
      ) : (
        <>
          <p>원격 저장소의 폴더 · 루트라면 비워두세요.</p>
          <input value={prefix} onChange={(e) => path(e.target.value)} />
          <p>
            {j.diffs?.map((d) => d.file).join(", ")} 파일 전체가 전송됩니다.
            민감 정보가 없는지 확인하세요.
          </p>
        </>
      )}
      <div className="bar">
        <button disabled={busy || !target || !title} onClick={send}>
          {busy ? "전송 중…" : "내용 확인 후 전송"}
        </button>
        {error && <span className="red">{error}</span>}
        {url && (
          <a href={url} target="_blank" rel="noreferrer">
            결과 열기
          </a>
        )}
      </div>
    </details>
  );
}
export function JobTools({ j, jobs, api, onCancel, resume, view }) {
  const [file, showFile] = useState(null),
    [error, fail] = useState("");
  const lines = j.diffs?.flatMap((d) => d.lines.slice(2)) || [];
  const html = file?.name.endsWith(".html");
  return (
    <div className="ws">
      {view === "main" && (
        <>
          {" "}
          <div className="bar">
            {pending(j) ? (
              <button disabled={j.state === "취소 중"} onClick={onCancel}>
                {j.state === "취소 중" ? "실행 중단 중" : "작업 취소"}
              </button>
            ) : (
              <button className="primary" onClick={resume}>
                이어서 대화
                <ChevronRight />
              </button>
            )}
            {j.parent && <small>이전 대화 연결됨</small>}
            {j.final && <CopyText text={j.final} />}
            {j.seconds != null && <small>총 {j.seconds}초</small>}
            {j.state === "대기" && (
              <span>
                {time(j.due)} 이후 · {["일반", "높음", "긴급"][j.priority]}{" "}
                {j.repeat ? "· 반복" : ""}
              </span>
            )}
          </div>
          {j.stream && (
            <div className="panel">
              <b>로컬 응답 생성 중</b>
              <pre>{j.stream.slice(-1200)}</pre>
            </div>
          )}
        </>
      )}
      {view === "logs" && (
        <>
          {" "}
          {j.conversation?.length > 0 && (
            <details className="panel">
              <summary>참조한 이전 대화 {j.conversation.length}개</summary>
              {j.conversation.map((c, i) => (
                <div key={i}>
                  <b>{c.요청}</b>
                  <p>{c.결과}</p>
                </div>
              ))}
            </details>
          )}
        </>
      )}
      {(view === "logs" || (pending(j) && view === "main")) && (
        <>
          {" "}
          {j.events?.length > 0 && (
            <details className="panel" open>
              <summary>실행 기록 · {j.events.at(-1).message}</summary>
              {j.events.map((e, i) => (
                <div className="event" key={i}>
                  <time>
                    {new Date(e.time * 1000).toLocaleTimeString("ko-KR")}
                  </time>
                  {e.message}
                </div>
              ))}
            </details>
          )}
        </>
      )}
      {(view === "logs" || view === "changes") && (
        <>
          {" "}
          {j.reports?.map((r, i) => (
            <details className="panel" key={i}>
              <summary>
                {r.kind} · {r.ok ? "검사 통과" : "검사 실패"} · {i + 1}차
              </summary>
              <pre>{r.log}</pre>
            </details>
          ))}
        </>
      )}
      {view === "changes" && (
        <>
          {" "}
          {j.diffs?.length > 0 && (
            <div className="panel">
              <b>
                수정안 {j.diffs.length}개 · +
                {lines.filter((l) => l.startsWith("+")).length} / −
                {lines.filter((l) => l.startsWith("-")).length}
              </b>
              <div className="bar">
                {j.diffs.map((d, i) => (
                  <button
                    key={i}
                    onClick={async () => {
                      try {
                        showFile({
                          name: d.file,
                          ...(await api("/preview/" + j.id + "?index=" + i)),
                        });
                      } catch (e) {
                        fail(e.message);
                      }
                    }}
                  >
                    {d.created ? "신규" : "변경"} · {d.file} 미리보기
                  </button>
                ))}
              </div>
              {error && <p>{error}</p>}
              {file && (
                <>
                  <div className="bar">
                    <CopyText text={file.text} />
                    <button onClick={() => showFile(null)}>닫기</button>
                  </div>
                  {html && (
                    <iframe
                      sandbox=""
                      title="HTML 미리보기"
                      srcDoc={
                        `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">` +
                        file.text
                      }
                    />
                  )}
                  <pre className="source">{file.text}</pre>
                </>
              )}
            </div>
          )}
        </>
      )}
      {view === "logs" && !pending(j) && (
        <Publish api={api} j={j} jobs={jobs} />
      )}
    </div>
  );
}
