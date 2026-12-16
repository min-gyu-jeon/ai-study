import { Growth, Versions, Brief } from "./Studio7";
import { Monitor as ActivityPanel, Notes } from "./Studio6";
import React, { useEffect, useState, useRef } from "react";
import {
  Paperclip,
  Mic,
  Monitor,
  ClipboardList,
  Archive,
  X,
  Check,
  Square,
  MessagesSquare,
} from "lucide-react";
import PixelOffice from "./PixelOffice";
import { Answer } from "./Workspace";
import { Preview } from "./Studio4";

export const destination = (j) =>
  j.state === "적용 완료" && j.artifact ? j.artifact : j.project || "";
export function rooms(jobs) {
  const byId = new Map(jobs.map((j) => [j.id, j]));
  const parents = new Set(jobs.map((j) => j.parent));
  return jobs
    .filter((j) => !parents.has(j.id))
    .map((tip) => {
      let root = tip;
      while (byId.has(root.parent)) root = byId.get(root.parent);
      return { root, tip };
    });
}

export function Attachments({ api, project, selected, pick, type, fail }) {
  const [opened, show] = useState(false),
    [files, set] = useState([]),
    [q, query] = useState("");
  const mic = useRef(null),
    [listening, listen] = useState(false);
  useEffect(() => {
    let stale = false;
    if (!opened || !project) return;
    const t = setTimeout(
      () =>
        api(
          "/files?project=" +
            encodeURIComponent(project) +
            "&q=" +
            encodeURIComponent(q || "*"),
        )
          .then((v) => {
            if (!stale) set(v);
          })
          .catch((e) => fail(e.message)),
      200,
    );
    return () => {
      stale = true;
      clearTimeout(t);
    };
  }, [project, opened, q]);
  useEffect(() => () => mic.current?.abort(), []);
  function voice() {
    if (listening) return mic.current.stop();
    const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Speech) return fail("이 브라우저는 음성 입력을 지원하지 않습니다.");
    if (
      !window.confirm(
        "브라우저 음성 인식 서비스로 음성이 전송될 수 있습니다. 시작할까요?",
      )
    )
      return;
    const r = (mic.current = new Speech());
    r.lang = "ko-KR";
    r.onresult = (e) =>
      type((v) => (v + " " + e.results[0][0].transcript).trim().slice(0, 3000));
    r.onerror = () => fail("마이크 권한과 음성 인식 연결을 확인하세요.");
    r.onend = () => listen(false);
    r.start();
    listen(true);
  }
  return (
    <>
      <button aria-label="프로젝트 파일 첨부" onClick={() => show(!opened)}>
        <Paperclip />
        {selected.length || ""}
      </button>
      <button
        aria-label="음성 입력"
        aria-pressed={listening}
        className={listening ? "on" : ""}
        onClick={voice}
      >
        <Mic />
      </button>
      {opened && (
        <div className="attach5">
          <button onClick={() => show(false)}>
            첨부 완료 · {selected.length}/6 <X />
          </button>
          {!project ? (
            "프로젝트를 선택하면 파일을 첨부할 수 있습니다."
          ) : (
            <>
              <input
                placeholder="파일 검색"
                value={q}
                onChange={(e) => query(e.target.value)}
              />
              {files.map((f) => (
                <label key={f}>
                  <input
                    type="checkbox"
                    checked={selected.includes(f)}
                    disabled={selected.length >= 6 && !selected.includes(f)}
                    onChange={() =>
                      pick(
                        selected.includes(f)
                          ? selected.filter((x) => x !== f)
                          : [...selected, f],
                      )
                    }
                  />
                  {f}
                </label>
              ))}
            </>
          )}
        </div>
      )}
    </>
  );
}
function Display({ api, j, project, code = false }) {
  const [index, choose] = useState(0),
    [result, set] = useState({});
  const web =
    !code &&
    j?.autopilot &&
    (j.webAvailable || j.diffs?.some((d) => d.file === "index.html"));
  const path = j?.diffs?.length
    ? web && index === 0
      ? "/artifact/" + j.id
      : "/preview/" + j.id + "?index=" + (index - (web ? 1 : 0))
    : "";
  useEffect(() => {
    let stale = false;
    set({});
    if (path)
      api(path)
        .then((r) => {
          if (!stale) set(r);
        })
        .catch((e) => {
          if (!stale) set({ error: e.message });
        });
    return () => {
      stale = true;
    };
  }, [path, j?.draftVersion]);
  return (
    <div className="ws">
      {path && (
        <select
          aria-label="미리볼 파일"
          value={index}
          onChange={(e) => choose(+e.target.value)}
        >
          {web && <option value={0}>웹 화면 · 실시간</option>}
          {j.diffs.map((f, i) => (
            <option key={f.file} value={i + (web ? 1 : 0)}>
              {f.file}
            </option>
          ))}
        </select>
      )}
      {result.error && (
        <p>
          {j?.state === "진행 중"
            ? "관련 파일 작성 중 · 초안이 갱신되면 자동으로 다시 엽니다."
            : result.error}
        </p>
      )}
      {result.html && (
        <iframe
          sandbox="allow-scripts"
          title="실시간 미리보기"
          referrerPolicy="no-referrer"
          srcDoc={result.html}
        />
      )}
      {result.text != null && <pre>{result.text}</pre>}
      {project && !j?.artifact && (
        <Preview api={api} project={project} job={j} />
      )}
      {!path && !project && (
        <p>파일 초안이 준비되면 여기에서 확인할 수 있어요.</p>
      )}
    </div>
  );
}
function Progress({ j, staff }) {
  const plan = j?.plan || [],
    answers = j?.answers || [],
    route = j?.route || [];
  const active = ["진행 중", "대기", "취소 중"].includes(j?.state);
  const total = plan.length ? plan.length + 3 : Math.max(1, route.length);
  const count = plan.length
    ? 1 +
      plan.filter((x) => ["초안 완료", "변경 없음"].includes(x.state)).length +
      Number(!!j.reports?.at(-1)?.ok) +
      Number(!!j.approved)
    : answers.length;
  const percent = ["완료", "적용 완료", "복원 완료"].includes(j?.state)
    ? 100
    : Math.min(
        95,
        Math.round(
          (100 * count) /
            (j?.autopilot && !plan.length && active
              ? Math.max(total, 2)
              : total),
        ),
      );
  return (
    <>
      <h2>
        현재 업무 <em data-state={j?.state}>{j?.state || "대기"}</em>
      </h2>
      {j ? (
        <>
          <strong>{j.title}</strong>
          <p>
            {j.mode} · {j.artifact || j.project || "일반"}
          </p>
          <div className="meter5">
            <progress max="100" value={percent} />
            {percent}%
          </div>
          {plan.length > 0 ? (
            <>
              <div className="stage5">✓ 민규 · 업무 계획</div>
              <div className="stage5">
                {plan.some((f) => f.state === "작성 중")
                  ? "●"
                  : plan.some((f) => f.state === "대기")
                    ? "○"
                    : "✓"}{" "}
                개발팀 · 파일 작성{" "}
                {
                  plan.filter((f) =>
                    ["초안 완료", "변경 없음"].includes(f.state),
                  ).length
                }
                /{plan.length}
              </div>
              <div className="stage5">
                {j.reports?.at(-1)?.ok
                  ? "✓"
                  : j.reports?.length
                    ? "!"
                    : active && j.role === 4
                      ? "●"
                      : "○"}{" "}
                자동 검증
              </div>
              <div className="stage5">
                {j.approved
                  ? "✓"
                  : active && j.reports?.at(-1)?.ok
                    ? "●"
                    : j.state === "보류"
                      ? "!"
                      : "○"}{" "}
                테오 · 결과 검토
              </div>
            </>
          ) : (
            route.map((r, i) => (
              <div className="stage5" key={i}>
                <b>
                  {answers[i]
                    ? "✓"
                    : active && i === answers.length
                      ? "●"
                      : "○"}
                </b>
                {answers[i]?.name || staff[r]?.[0]} ·{" "}
                {answers[i]?.label ||
                  (active && i === answers.length
                    ? j.events?.at(-1)?.message
                    : staff[r]?.[1])}
              </div>
            ))
          )}
          {j.reports?.map((r, i) => (
            <details key={i}>
              <summary>
                검사 {i + 1} · {r.ok ? "통과" : "실패"}
              </summary>
              <pre>{r.log}</pre>
              {r.shots?.map((shot) => (
                <figure key={shot.width} style={{ margin: 0 }}>
                  <figcaption>{shot.width}px 실패 화면</figcaption>
                  <img
                    loading="lazy"
                    style={{ width: "100%" }}
                    alt={shot.width + "px 검사 실패"}
                    src={"data:image/jpeg;base64," + shot.image}
                  />
                </figure>
              ))}
            </details>
          ))}
        </>
      ) : (
        <p>요청을 보내면 담당자와 단계별 진행 상황이 표시됩니다.</p>
      )}
    </>
  );
}
export function VerifiedDraft({ job }) {
  if (!job?.verifiedKind || window.__studioPreview) return null;
  return <div className="handoff5">
    <small>별도 보관본 · {job.verifiedKind} 통과 · 현재 초안과 다를 수 있습니다. 저장 승인은 별도입니다.</small>
    <a href={"http://127.0.0.1:8000/verified/" + job.id}>
      {job.artifact ? "프로젝트 초안" : "변경 파일"} ZIP 받기
    </a>
  </div>;
}

export function OfficeWorkspace({
  api,
  officeProps,
  job: j,
  project,
  loading,
  room,
  change,
  busy,
  go,
  open,
  panel,
  setPanel,
  talk,
  jobs,
  enter,
  contact,
  launch,
  projectMemory,
  semantic,
  dense,
  enableMemory,
  children,
}) {
  const [tab, selectTab] = useState("preview");
  const [past, setPast] = useState([]),
    [err, fail] = useState(""),
    [person, focus] = useState(null);
  useEffect(() => {
    if (launch !== "chat" || (contact < 0 && person !== 5)) focus(null);
  }, [launch, contact]);
  const log = useRef(),
    follow = useRef(true);
  const staff = officeProps.staff;
  const live = ["진행 중", "대기", "취소 중"].includes(j?.state);
  const parent = jobs.find((x) => x.id === room)?.parent || j?.parent;
  useEffect(() => {
    let stale = false;
    fail("");
    setPast([]);
    if (parent)
      api("/conversation/" + parent)
        .then((v) => {
          if (!stale) setPast(v);
        })
        .catch((e) => {
          if (!stale) fail(e.message);
        });
    return () => {
      stale = true;
    };
  }, [parent]);
  useEffect(() => {
    selectTab("preview");
    follow.current = true;
    focus(null);
  }, [room]);
  useEffect(() => {
    if (follow.current) log.current.scrollTop = log.current.scrollHeight;
  }, [past, j?.id, j?.state, j?.stream, j?.answers?.length]);
  function view(name) {
    setPanel(name);
  }
  const extras = {
    versions: "버전 기록 및 복원",
    memory: "프로젝트 기억",
    board: "업무 목록",
    files: "결과물",
    preview: "미리보기",
    diff: "변경 확인",
  };
  const selectPerson = (i) => {
    focus(i);
    talk(i);
  };
  return (
    <div className={"work5" + (j?.diffs?.length ? " split6" : "")}>
      <div className="center5">
        <PixelOffice
          key={room}
          {...officeProps}
          compact
          job={j}
          onTalk={selectPerson}
          onObject={view}
        />
        <div
          className="log5"
          ref={log}
          onScroll={(e) => {
            const el = e.currentTarget;
            follow.current =
              el.scrollHeight - el.scrollTop - el.clientHeight < 70;
          }}
        >
          {!room && !loading && (
            <div className="welcome5">
              <MessagesSquare />
              <h2>무엇을 도와드릴까요?</h2>
              <p>
                요청을 보내면 민규가 담당자를 정하고 결과를 이 대화에 모아
                드려요.
              </p>
            </div>
          )}
          {err && <p>{err}</p>}
          {[...past, ...(j ? [j] : [])].map((t) => (
            <div key={t.id} className="turn5">
              <div className="mine5">{t.title}</div>
              {t.directions?.map((d, i) => (
                <div className="mine5" key={i}>
                  <small>
                    추가 지시 ·{" "}
                    {i < (t.appliedDirections || 0) ? "계획 반영" : "접수"}
                  </small>
                  {d}
                </div>
              ))}
              {t === j &&
                t.meeting &&
                t.answers
                  ?.filter((a) => a.label?.startsWith("팀 회의"))
                  .map((a, i) => (
                    <details key={i} open={live && !j.meetingEnded}>
                      <summary>
                        {a.name || staff[a.role]?.[0]} · {a.label}
                      </summary>
                      <Answer text={a.text} />
                    </details>
                  ))}
              <b>
                {t.direct >= 0
                  ? staff[t.direct]?.[0]
                  : t === j && live
                    ? staff[t.role]?.[0] || "민규"
                    : "민규"}{" "}
                · {t.state}
              </b>
              {t === j && t.plan?.length > 0 && (
                <div className="handoff5">
                  <small>
                    민규 · 파일 {t.plan.length}개를 담당자에게 배정했습니다.
                  </small>
                  {t.diffs?.length > 0 && (
                    <small>
                      개발팀 · {t.diffs.length}개 파일의 초안을 작성했습니다.
                    </small>
                  )}
                  <details>
                    <summary>담당자별 소요 시간 · 검증 {t.reports?.length || 0}회 · {(t.reports || []).reduce((a,r)=>a+(r.seconds||0),0).toFixed(1)}초</summary>
                    {t.copiedFiles?.length > 0 && <small>원본에서 복사 · {t.copiedFiles.join(", ")}</small>}
                    {t.plan.map(f => <small key={f.path}>{f.owner || "준"} · {f.path} · {f.state}
                      {f.seconds != null && " · " + f.seconds + "초"}
                      {f.retryReason && " · 재시도 " + f.retryReason}</small>)}
                  </details>
                  {t.steps?.length > 0 && (
                    <details>
                      <summary>사용자 시나리오 · {t.steps.length}단계</summary>
                      {t.steps.map((s, i) => (
                        <small key={i}>
                          {i + 1}.{" "}
                          {
                            {
                              click: "클릭",
                              fill: "입력",
                              contains: "표시 확인",
                              absent: "숨김 확인",
                            }[s.action]
                          }{" "}
                          · {s.selector} {s.action === "contains" && s.value}
                        </small>
                      ))}
                    </details>
                  )}
                  {t.reports?.length > 0 && (
                    <small>
                      테오 · {t.reports.at(-1).kind || "자동 검사"}{" "}
                      {t.reports.at(-1).ok ? "통과" : "실패"}
                    </small>
                  )}
                </div>
              )}
              {t === j && t.answers?.length > 0 && (
                <details>
                  <summary>직원별 작업 기록 {t.answers.length}건</summary>
                  {t.answers.map((a, i) => (
                    <details key={i}>
                      <summary>
                        {a.name || staff[a.role]?.[0]} ·{" "}
                        {a.label || staff[a.role]?.[1]}
                      </summary>
                      <Answer text={a.text} />
                    </details>
                  ))}
                </details>
              )}
              {t.warnings?.map((w,i)=><p role="alert" key={i}>{w}</p>)}
              {t.final ? (
                <Answer text={t.final} />
              ) : (
                <p aria-live="polite">
                  {t.error || t.stream || t.events?.at(-1)?.message || t.state}
                </p>
              )}
              {t === j && j.verifiedKind && <VerifiedDraft job={j} />}
              {t === j && j.canResume && (
                <div className="handoff5">
                  <small>
                    {j.canRevise
                      ? "검사 결과와 검토 의견을 반영해 다시 수정합니다. 원본은 바뀌지 않습니다."
                      : j.pendingFiles?.length
                      ? "다음 파일 · " +
                        j.pendingFiles[0] +
                        " · 남은 파일 " +
                        j.pendingFiles.length +
                        "개"
                      : "저장된 진행 상황이 있습니다."}
                  </small>
                  <button disabled={busy} onClick={() => change("resume")}>
                    {j.canRevise ? "의견 반영해 다시 수정" : "이어서 실행"}
                  </button>
                  {j.errorDetail && (
                    <details>
                      <summary>오류 원문</summary>
                      {j.errorDetail}
                    </details>
                  )}
                </div>
              )}
              {t === j && !live && t.modelStats?.length > 0 && (
                <small>
                  {t.modelStats.at(-1).model}
                  {t.modelStats.at(-1).firstSeconds != null &&
                    " · 첫 응답 " + t.modelStats.at(-1).firstSeconds + "초"}
                  {" · 마지막 응답 " + t.modelStats.at(-1).seconds + "초"}
                  {t.seconds != null && " · 전체 작업 " + t.seconds + "초"}
                </small>
              )}
              {t !== j && (
                <button onClick={() => enter(t)}>이 시점의 작업 보기 ›</button>
              )}
            </div>
          ))}
          {j && (
            <button
              className="mobileStatus5"
              onClick={() =>
                document
                  .querySelector(".rail5")
                  .scrollIntoView({ behavior: "smooth" })
              }
            >
              현재 업무 · {j.state} ↓
            </button>
          )}
          {loading && <small>대화 불러오는 중…</small>}
        </div>
        {person !== null && (
          <div className="profile5">
            <b>
              {staff[person]?.[0]} · {staff[person]?.[1]}
            </b>{" "}
            {staff[person]?.[3]}
            <Growth jobs={jobs} role={person} />
            <button onClick={() => focus(null)}>
              <X />
            </button>
          </div>
        )}
        <div className="compose5">{children}</div>
      </div>
      <div className="rail5">
        <Progress j={j} staff={staff} />
        {j?.autopilot && (
          <div className="route7">
            {j.localOnly
              ? "로컬 전용"
              : j.allowCodex
                ? "Codex " + (j.calls || 0) + " / " + j.callLimit + "회"
                : "로컬 자동"}
            {j.routeReason && " · " + j.routeReason}
            {j.externalDown && " · 로컬 대체 실행"}
            {j.reviewParts > 0 && " · 변경 검토 " + j.reviewParts + "묶음"}
          </div>
        )}
        <Brief jobs={jobs} enter={enter} />
        {j && <ActivityPanel key={j.id} {...{ api, j, staff, live }} />}
        {project && (
          <button onClick={() => view("memory")}>
            프로젝트 기억 · {projectMemory ? "사용" : "꺼짐"}
          </button>
        )}
        {!!j?.diffs?.length && (
          <div className="live6">
            <div className="tabs">
              {[
                ["preview", "실행 화면"],
                ["code", "코드"],
                ["diff", "변경"],
              ].map(([id, name]) => (
                <button
                  key={id}
                  onClick={() => selectTab(id)}
                  className={tab === id ? "on" : ""}
                >
                  {name}
                </button>
              ))}
              <button onClick={() => view(tab === "diff" ? "diff" : "preview")}>
                확대
              </button>
            </div>
            {tab === "diff" ? (
              j.diffs.map((f) => (
                <details open key={f.file}>
                  <summary>{f.file}</summary>
                  <pre>{f.lines.join("\n")}</pre>
                </details>
              ))
            ) : (
              <Display
                key={room + tab}
                {...{ api, j, project }}
                code={tab === "code"}
              />
            )}
          </div>
        )}
        <hr />
        <h2>
          결과물 <small>{j?.diffs?.length || 0}개 파일</small>
        </h2>
        {live && j?.plan?.length
          ? j.plan.map((f) => (
              <small key={f.path}>
                {f.owner || '준'} · {f.path} · {f.state}
              </small>
            ))
          : j?.diffs?.map((f) => <small key={f.file}>{f.file}</small>)}
        <button onClick={() => view("preview")}>
          <Monitor />
          미리보기
        </button>
        <button disabled={!j?.diffs?.length} onClick={() => view("diff")}>
          변경 확인
        </button>
        {live && j.autopilot && j.state !== "취소 중" && (
          <button
            disabled={busy || j.pauseRequested}
            onClick={() => change("pause")}
          >
            {j.pauseRequested ? "정지 중…" : "일시정지"}
          </button>
        )}
        {(live || j?.state === "일시정지") && (
          <button
            className="red"
            disabled={busy || j.state === "취소 중"}
            onClick={() => change("cancel")}
          >
            <Square />
            작업 취소
          </button>
        )}
        {j?.canResume && (
          <button disabled={busy} onClick={() => change("resume")}>
            {j.canRevise ? "의견 반영해 다시 수정" : "이어서 실행"}
          </button>
        )}
        {j?.state === "검토 대기" && j.approved && (
          <button
            className="solid"
            disabled={busy}
            onClick={() => change("apply")}
          >
            <Check />
            전체 승인 및 저장
          </button>
        )}
        {j?.state === "적용 완료" && (
          <button
            disabled={busy}
            onClick={() => {
              if (confirm("이 작업의 변경을 되돌릴까요?")) change("undo");
            }}
          >
            변경 되돌리기
          </button>
        )}
        {j && <button onClick={() => open(j.id)}>작업 상세 ›</button>}
        {project && (
          <button onClick={() => view("versions")}>버전 기록 및 복원</button>
        )}
        <hr />
        <button onClick={() => view("board")}>
          <ClipboardList />
          게시판 · 업무 목록
        </button>
        <button onClick={() => view("files")}>
          <Archive />
          서류함 · 결과물
        </button>
      </div>
      {extras[panel] && (
        <dialog
          className="dialog5"
          ref={(el) => {
            if (el && !el.open) el.showModal();
          }}
          onCancel={() => view("status")}
        >
          <h2>
            {extras[panel]}
            <button aria-label="닫기" onClick={() => view("status")}>
              <X />
            </button>
          </h2>
          {panel === "versions" && (
            <Versions {...{ api, project, jobs, enter }} />
          )}
          {panel === "memory" && (
            <Notes
              key={project}
              {...{
                api,
                project,
                projectMemory,
                enableMemory,
                semantic,
                dense,
              }}
            />
          )}
          {panel === "preview" && (
            <Display key={room} {...{ api, j, project }} />
          )}
          {panel === "diff" &&
            j?.diffs?.map((f) => (
              <details open key={f.file}>
                <summary>{f.file}</summary>
                <pre>
                  {f.lines.map((line, i) => (
                    <div
                      key={i}
                      className={
                        line.startsWith("+")
                          ? "add"
                          : line.startsWith("-")
                            ? "del"
                            : ""
                      }
                    >
                      {line}
                    </div>
                  ))}
                </pre>
              </details>
            ))}
          {["board", "files"].includes(panel) && (
            <>
              {jobs
                .filter(
                  (t) =>
                    panel === "board" ||
                    t.artifact ||
                    [
                      "검토 대기",
                      "적용 완료",
                      "보류",
                      "완료",
                      "복원 완료",
                    ].includes(t.state),
                )
                .map((t) => (
                  <button key={t.id} onClick={() => enter(t)}>
                    {t.title} · {t.state}
                  </button>
                ))}
              <button onClick={() => go(panel === "board" ? 5 : 6)}>
                전체 보기 ›
              </button>
            </>
          )}
        </dialog>
      )}
    </div>
  );
}
