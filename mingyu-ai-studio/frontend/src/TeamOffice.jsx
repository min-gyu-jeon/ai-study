import OfficeMemory from "./OfficeMemory";
import OfficeConversation from "./OfficeConversation";
import LiveMetrics from "./LiveMetrics";
import React, { useEffect, useRef, useState } from "react";
import { ClipboardList, FileText, GitCompare, ScrollText, Send } from "lucide-react";
import { Answer } from "./Workspace";
import { ART_H, ART_W, S, paint, target } from "./officeScene";
import "./office10.css";

const preferenceKey = "office10.models";
const labels = { fast: "빠르게", deep: "심층 추론", low: "낮음", medium: "보통", high: "높음", xhigh: "매우 높음" };
function describe(settings) {
  return Object.entries(settings).map(([id, {model, effort}]) =>
    [id, model || "CLI 기본", labels[effort] || effort || "기본"].join(" · ")
  ).join("   /   ");
}

const RUNNING = ["계획 대기", "계획 중", "진행", "보고 중"];
const COLUMNS = [
  ["할 일", ["할 일"]],
  ["진행", ["진행"]],
  ["완료", ["완료", "실패", "취소"]],
];
const TABS = [
  ["board", "업무판", ClipboardList],
  ["report", "보고서", FileText],
  ["diff", "바뀐 파일", GitCompare],
  ["log", "진행 기록", ScrollText],

];

function when(t) {
  if (!t) return "";
  const d = new Date(t * 1000);
  return (t * 1000 - Date.now()) / 86400000 > 1
    ? `${d.getMonth() + 1}/${d.getDate()} ${d.getHours()}시`
    : d.toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" });
}

function Scene({ members, board, onPick, picked }) {
  const ref = useRef();
  const live = useRef({ members, board });
  live.current = { members, board };
  const spots = useRef({});
  useEffect(() => {
    const ctx = ref.current.getContext("2d");
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let tick = 0,
      last = performance.now(),
      frame,
      timer;
    const step = (now) => {
      const dt = Math.max(0, Math.min(0.25, (now - last) / 1000));
      last = Math.max(last, now);
      const { members, board } = live.current;
      for (const m of members) {
        const t = target(m);
        const s = spots.current[m.id] || (spots.current[m.id] = { ...t, arrived: true });
        const dx = t.x - s.x,
          dy = t.y - s.y,
          dist = Math.hypot(dx, dy);
        const move = still ? dist : 70 * dt;
        if (!Number.isFinite(s.x + s.y) || dist <= Math.max(move, 0.01)) Object.assign(s, { x: t.x, y: t.y, arrived: true });
        else {
          s.x += (dx / dist) * move;
          s.y += (dy / dist) * move;
          s.arrived = false;
        }
        s.pose = t.pose;
        s.hidden = t.pose === "away" && s.arrived;
      }
      paint(ctx, { members, spots: spots.current, board, tick });
    };
    const loop = (now) => {
      if (!document.hidden) {
        tick = Math.floor(now / 350);
        step(now);
      }
      frame = requestAnimationFrame(loop);
    };
    (document.fonts?.load('12px "Galmuri11"') || Promise.resolve()).finally(() => step(performance.now()));
    if (still) timer = setInterval(() => step(performance.now()), 1000);
    else frame = requestAnimationFrame(loop);
    return () => {
      cancelAnimationFrame(frame);
      clearInterval(timer);
    };
  }, []);
  return (
    <canvas
      ref={ref}
      width={ART_W * S}
      height={ART_H * S}
      className="scene10"
      role="img"
      aria-label={"팀 오피스. " + members.map((m) => `${m.name} ${m.state}${m.bubble ? ", " + m.bubble : ""}`).join(". ")}
      onClick={(e) => {
        const box = e.currentTarget.getBoundingClientRect();
        const x = ((e.clientX - box.left) * ART_W) / box.width,
          y = ((e.clientY - box.top) * ART_H) / box.height;
        const hit = members.find((m) => {
          const s = spots.current[m.id];
          return s && !s.hidden && Math.abs(s.x - x) < 12 && y > s.y - 34 && y < s.y + 6;
        });
        if (hit) onPick(hit.id === picked ? null : hit.id);
      }}
    />
  );
}

function Gauge({ label, value, reset }) {
  const pct = Math.round((value || 0) * 100);
  const lit = Math.round(pct / 10);
  return (
    <span className="gauge10" title={reset ? "초기화 " + when(reset) : ""}>
      <span>{label}</span>
      <i data-level={pct >= 90 ? "high" : pct >= 70 ? "mid" : "low"}>
        {Array.from({ length: 10 }, (_, k) => (
          <b key={k} className={k < lit ? "on" : ""} />
        ))}
      </i>
      <small>{pct}%</small>
    </span>
  );
}

function Staff({ m, picked, pick }) {
  return (
    <button className={"staff10" + (picked ? " on" : "")} onClick={pick} aria-pressed={picked}>
      <span className="face10" style={{ background: m.color }}>
        {m.name[0]}
      </span>
      <span className="who10">
        <b>{m.name}</b>
        <small>{m.title}</small>
      </span>
      <em data-state={m.state}>{m.state}</em>
      {m.kind === "local" ? (
        <span className="free10">로컬 추론 · 컨텍스트 제한 적용</span>
      ) : m.quota?.checked ? (
        <span className="meters10">
          <Gauge label="5시간" value={m.quota.five} reset={m.quota.fiveReset} />
          <Gauge label="주간" value={m.quota.week} reset={m.quota.weekReset} />
        </span>
      ) : (
        <span className="free10">한도 확인 전</span>
      )}
    </button>
  );
}

export default function TeamOffice({ text, type, page, initialTab, manage, api, projects, office, setOffice, reload, offline, focus, setFocus, orderTick, local, setLocal }) {
  const [picked, pick] = useState(null);
  const input = useRef();
  const [detail, setDetail] = useState(null);

  const [saved, setSaved] = useState(() => {
    try { return JSON.parse(localStorage.getItem(preferenceKey)) || {} }
    catch { return {} }
  });
  const options = office.modelOptions || {};
  const settings = {};
  for (const {id, model: fallback} of office.members) {
    if (!options[id] || (local && id === "codex")) continue;
    const previous = saved[id];
    const model = Object.hasOwn(options[id], previous?.model) ? previous.model : fallback;
    const levels = options[id][model] || [];
    const effort = levels.includes(previous?.effort) ? previous.effort : id === "codex" ? "" : levels[0];
    settings[id] = { model, effort };
  }
  function configure(id, change) {
    const next = { ...saved, [id]: { ...settings[id], ...change } };
    setSaved(next);
    localStorage.setItem(preferenceKey, JSON.stringify(next));
  }
  const [remember, setRemember] = useState(()=>localStorage.getItem("office.memory")!=="off");
  const [mode, setMode] = useState("auto");
  const [to, send] = useState("leader");
  const [project, choose] = useState(() => localStorage.getItem("office10.project") || "");
  const [tab, setTab] = useState(initialTab);
  const [busy, wait] = useState(false);
  const [error, fail] = useState("");
  const panel = useRef(null);
  useEffect(()=>{
    if (page===9 && focus) panel.current?.scrollIntoView({block:"start"});
  },[focus,page]);
  useEffect(() => {
    if (orderTick && !focus && page===9) {
      setMode("auto");
      choose(localStorage.getItem("office10.project") || "");
      input.current?.focus();
    }
  }, [orderTick]);
  useEffect(() => {
    if (local && !["leader", "gemma", "qwen"].includes(to)) send("leader");
  }, [local]);

  const visible = office.missions.filter((m) => !m.archived);
  const mission = focus ? office.missions.find((m) => m.id === focus) : orderTick ? null :
    visible.find((m) => [...RUNNING, "승인 대기"].includes(m.state)) ||
    visible[0];
  const needsReview = mission?.state === "오류" && mission.review?.verdict === "수정 필요";
  const needsSetup = Boolean(mission?.check?.environment?.length);
  const awaitingReply = mission?.quick && RUNNING.includes(mission.state) &&
    mission.project === project && Boolean(mission.local) === local;
  const previous = (focus || !orderTick) && mission?.report && !mission.archived &&
    mission.project === project && Boolean(mission.local) === local ? mission : null;
  const waiting = visible.filter((m) => m.state === "승인 대기" && m.id !== mission?.id);
  useEffect(() => {
    if (!mission || mission.quick || page!==9) return setDetail(null);
    let stop = false;
    api("/office/missions/" + mission.id)
      .then((d) => !stop && setDetail(d))
      .catch(() => {});
    return () => {
      stop = true;
    };
  }, [mission?.id, mission?.state, mission?.events?.length]);

  const cards = mission?.cards || [];
  const board = COLUMNS.map(([, states]) => cards.filter((c) => states.includes(c.state)).length);
  const members = office.members.map((m) => {
    const card = m.job && m.job[0] === mission?.id && cards.find((c) => c.id === m.job[1]);
    return {
      ...m,
      returns: when(m.quota?.weekReset),
      bubble: !m.job
        ? ""
        : m.job[1] === "plan"
          ? "업무 계획 중"
          : m.job[1] === "review"
            ? "코드 검토 중"
            : m.job[1] === "report" ? "보고서 작성 중" : card?.title || "다른 업무 중",
    };
  });
  const pickedMember = office.members.find((m) => m.id === picked);
  const recipient = to === "leader" ? "팀장" : office.members.find((m) => m.id === to)?.name;

  function startFromAnswer() {
    send("leader");
    setMode("work");
    if (!text.trim()) type("방금 제안한 내용을 바탕으로 구현해줘.");
    requestAnimationFrame(()=>{input.current?.focus(); input.current?.select();});
  }

  async function submit() {
    if (!text.trim() || busy || awaitingReply) return;
    wait(true);
    fail("");
    try {
      const m = await api("/office/missions", { text: text.trim(), project, to, local, settings, mode, remember, parent: previous?.id || "" });
      setOffice(old => ({...old, missions: [m,...old.missions.filter(row=>row.id!==m.id)]}));
      setFocus(m.id);
      setTab(m.quick ? "report" : "board");
      type("");
      if (m.fromChat) setMode("auto");
      if (m.quick) requestAnimationFrame(() => input.current?.focus({preventScroll:true}));
    } catch (e) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  async function act(action) {
    wait(true);
    fail("");
    try {
      await api(`/office/missions/${mission.id}/${action}`, {});
      await reload();
    } catch (e) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  async function refresh() {
    wait(true);
    try {
      setOffice(await api("/office/refresh", {}));
    } catch (e) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  const owner = (c) => office.members.find((m) => m.id === (c.owner || c.who));
  const skillName = (id) => office.skills.find((k) => k.id === id)?.title || id;

  if(page===7) return <div className="game10"><section className="panel10"><h2>스킬 목록 · {office.skills.length}</h2>
          <div className="skills10">
            <p>
              계획, 작업, 교차 검토, 조사 보고에 맞춰 단계별로 최대 3개를 선택합니다. 작업 카드에서 Codex는 원문을 참고하고, 로컬 모델은 요약을 받습니다.
            </p>
            <table>
              <thead>
                <tr>
                  <th>스킬</th>
                  {office.members.map((m) => (
                    <th key={m.id}>{m.name}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {office.skills.map((k) => (
                  <tr key={k.id}>
                    <td>
                      <a href={k.url} target="_blank" rel="noreferrer">
                        {k.title}
                      </a>
                      <small>{k.repo}</small>
                    </td>
                    {office.members.map((m) => (
                      <td key={m.id} aria-label={k.members.includes(m.id) ? "사용" : "없음"}>
                        {k.members.includes(m.id) ? "●" : ""}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
</section></div>;
  if(page===3 || page===8) return <div className="game10"><section className="panel10">
    <h2>{page===3?"AI 직원":"실행 현황"}</h2>
    {page===8 && <LiveMetrics api={api} members={members}/>}
    <div className="staffGrid">{members.map(m=><div key={m.id}>
      <b style={{color:"var(--coin)"}}>{m.name} · {m.state}</b>
      <p>{m.title} · {settings[m.id]?.model || m.model || "CLI 기본 모델"}</p>
      {page===3 ? <small>{m.kind==="local"?"로컬 모델":local?"로컬 전용으로 배정 제외":"외부 AI"} · 스킬 {m.skills.length}개</small>
       : <><p>{m.bubble || "배정된 작업 없음"}</p>
       {m.kind==="local" ? <small>입력 길이에 따라 출력 예산 조정</small> :
        m.quota?.checked ? <><Gauge label="5시간" value={m.quota.five} reset={m.quota.fiveReset}/><Gauge label="주간" value={m.quota.week} reset={m.quota.weekReset}/></> : <small>사용 한도 확인 전</small>}</>}
    </div>)}</div>
    {page===3 ? (        <details open className="models10">
          <summary>모델 · 추론 강도 <small>{describe(settings)}</small></summary>
          <div>
            {office.members.filter(m => settings[m.id]).map(({id, name}) => {
              const {model, effort} = settings[id];
              const levels = options[id][model];
              return <section key={id}>
                <b>{name}</b>
                <select aria-label={name+" 모델"} value={model}
                  onChange={e => configure(id, {model:e.target.value, effort:""})}>
                  {Object.keys(options[id]).map(v => <option key={v} value={v}>{v || "CLI 기본 모델"}</option>)}
                </select>
                <select aria-label={name+" 추론 강도"} value={effort} disabled={id !== "codex" && levels.length === 1}
                  onChange={e => configure(id, {effort:e.target.value})}>
                  {id === "codex" && <option value="">기본 강도</option>}
                  {levels.map(v => <option key={v} value={v}>{labels[v] || v}</option>)}
                </select>
              </section>
            })}
          </div>
          <small>이 브라우저에 저장되며 다음 지시부터 적용됩니다. 심층 추론은 시간이 더 걸릴 수 있습니다.</small>
        </details>
) : <>
      <h3>오류 및 인계 기록</h3>
      {office.missions.flatMap(m=>[m.error,...m.cards.flatMap(c=>c.notes||[])].filter(Boolean).map((note,i)=>
        <details key={m.id+i}><summary>{m.text.slice(0,55)}</summary><pre>{note}</pre></details>)).slice(0,15)}
      {!office.missions.some(m=>m.error||m.cards.some(c=>c.notes?.length)) && <small>기록된 오류가 없습니다.</small>}
    </>}
    </section></div>
  const composer = <>
      <div className="console10">
        <div className="to10" role="radiogroup" aria-label="받는 사람">
          {[["leader", "팀장에게", "local"], ...office.members.map((m) => [m.id, m.name, m.kind])].map(([id, label, kind]) => (
            <button
              key={id}
              role="radio"
              aria-checked={to === id}
              className={to === id ? "on" : ""}
              disabled={local && kind !== "local"}
              title={local && kind !== "local" ? "로컬 전용에서는 외부 AI에게 지시할 수 없습니다." : ""}
              onClick={() => send(id)}
            >
              {label}
            </button>
          ))}
          <select
            value={project}
            aria-label="프로젝트"
            onChange={(e) => {
              choose(e.target.value);
              localStorage.setItem("office10.project", e.target.value);
            }}
          >
            <option value="">새 프로젝트 만들기</option>
            {Object.keys(projects || {}).map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </div>
        <button className="modelLink" onClick={manage}>직원별 모델 설정</button>
        <div className="to10" role="group" aria-label="응답 방식">
          {[["auto","자동"],["chat","대화"],["work","작업"]].map(([id,label]) =>
            <button key={id} className={mode===id?"on":""} aria-pressed={mode===id} onClick={()=>setMode(id)}>{label}</button>)}
          {previous?.quick && <button onClick={startFromAnswer}>이 답변으로 작업하기</button>}
          <small>{awaitingReply ? "답변을 기다리는 동안 다음 질문을 적어두세요." : previous ? "이어서 대화 · "+previous.text.slice(0,36) : "새 대화"}</small>
        </div>
        {mode==="work" && to==="leader" && previous?.quick && <small>이전 답변을 팀장에게 전달합니다. 작업 범위를 적고 보내기를 누르세요. 승인 전에는 복사본에서만 작업합니다.</small>}
        <OfficeMemory key={JSON.stringify([project,local,previous?.id])} api={api} project={project}
          local={local} parent={previous?.id || ""} used={previous?.memoryIds || []}
          remember={remember} toggle={value=>{
            setRemember(value);
            localStorage.setItem("office.memory",value?"on":"off");
          }}/>
        <div className="say10">
          <textarea
            ref={input}
            rows={2}
            value={text}
            aria-label={recipient + "에게 보낼 지시"}
            placeholder={
              mode === "chat" ? "질문하거나 앞선 답변에 이어서 말하세요. 파일은 변경하지 않습니다." :
              to === "leader"
                ? "팀장에게 일을 맡기세요. 팀장이 카드로 나눠 팀원에게 배정합니다."
                : recipient + "에게 바로 맡길 일을 적으세요."
            }
            onChange={(e) => type(e.target.value)}
            onKeyDown={(e) => {
              if (!e.nativeEvent.isComposing && e.key === "Enter" && (e.metaKey || e.ctrlKey || (mode==="chat" && !e.shiftKey))) {
                e.preventDefault();
                submit();
              }
            }}
          />
          <button className="go10" disabled={busy || awaitingReply || !text.trim()} onClick={submit}>
            <Send />
            보내기
          </button>
        </div>
        <small>
          {mode==="chat" && "읽기 전용 · Enter로 전송, Shift+Enter로 줄바꿈. "}
          {local
            ? "로컬 전용: Gemma와 Qwen만 일하고 외부로 아무것도 보내지 않습니다."
            : mode==="chat" ? "선택한 프로젝트의 문서 발췌를 참고합니다." : "질문은 바로 답하고, 작업은 팀장이 카드로 나눕니다."}{" "}
          승인하기 전에는 원본 프로젝트를 바꾸지 않습니다. Ctrl+Enter로 보낼 수 있습니다.
        </small>
        {waiting.length > 0 && (
          <button className="waiting10" onClick={() => (setFocus(waiting[0].id), setTab("report"))}>
            승인을 기다리는 결과 {waiting.length}건이 있습니다. {waiting[0].text.slice(0, 40)} 보기
          </button>
        )}
      </div>

      {(error || offline) && (
        <div className="alert10" role="alert">
          {error || offline}
        </div>
      )}

  </>;
  return (
    <div className="game10">
      <div className="hud10">
        <strong>팀 오피스</strong>
        <span>진행 중 {visible.filter(m=>RUNNING.includes(m.state)).length}</span>
        <span className="coin10">승인 대기 {visible.filter(m=>m.state==="승인 대기").length}</span>
      </div>

      <div className="stage10">
        <nav className="menu10" aria-label="아래 패널">
          {TABS.map(([id, label, Icon]) => (
            <button key={id} className={tab === id ? "on" : ""} onClick={() => {setTab(id); panel.current?.scrollIntoView({block:"start"})}} aria-pressed={tab === id}>
              <Icon />
              {label}
            </button>
          ))}
        </nav>
        <div className="view10">
          <Scene members={members} board={board} picked={picked} onPick={pick} />
        </div>
        <div className="roster10" role="region" aria-label="팀원">
          <div className="rosterHead10">
            <b>팀원</b>
            <button disabled={busy} onClick={refresh} title="Codex 사용 기록에서 한도를 다시 읽습니다.">
              한도 확인
            </button>
          </div>
          {office.members.map((m) => (
            <Staff key={m.id} m={m} picked={picked === m.id} pick={() => pick(picked === m.id ? null : m.id)} />
          ))}
        </div>
      </div>

      {!mission?.quick && composer}

      {pickedMember && (
        <section className="panel10 talk10">
          <div className="panelHead10">
            <h3>{pickedMember.name}의 대화</h3>
            <button onClick={() => pick(null)}>닫기</button>
          </div>
          {pickedMember.log?.length ? (
            [...pickedMember.log].reverse().map((l, i) => (
              <details key={i} open={i === 0}>
                <summary>
                  {new Date(l.time * 1000).toLocaleTimeString("ko-KR")} {l.title}
                </summary>
                <pre>{l.reply}</pre>
                <details>
                  <summary>받은 지시</summary>
                  <pre>{l.prompt}</pre>
                </details>
              </details>
            ))
          ) : (
            <p>서버가 켜진 뒤로 받은 지시가 없습니다. 아래 콘솔에서 {pickedMember.name}에게 일을 맡겨 보세요.</p>
          )}
        </section>
      )}

      <section className="panel10" ref={panel} style={{scrollMarginTop:75}}>
        {mission && !mission.quick && <nav className="detailTabs">{TABS.map(([id,label])=><button key={id} aria-pressed={tab===id} onClick={()=>setTab(id)}>{label}</button>)}</nav>}
        {mission ? (
          <>
            <div className="panelHead10">
              <h3 className="title10">
                <em data-state={mission.state}>{mission.state}</em>
                {mission.quick ? "대화" : mission.text.length > 90 ? mission.text.slice(0, 89) + "…" : mission.text}
              </h3>
              <div className="actions10">
                {RUNNING.includes(mission.state) && (
                  <button disabled={busy} onClick={() => act("cancel")}>
                    지시 취소
                  </button>
                )}
                {["오류", "취소"].includes(mission.state) && !mission.archived && !needsReview && !needsSetup && (
                  <button className="go10" disabled={busy} onClick={() => act("retry")}>이어서 재시도</button>
                )}
                {mission.state === "승인 대기" && mission.review?.verdict !== "수정 필요" && mission.check?.ok!==false && (
                  <>
                    <button disabled={busy} onClick={() => act("discard")}>
                      버리기
                    </button>
                    <button className="go10" disabled={busy} onClick={() => act("approve")}>
                      승인하고 반영
                    </button>
                  </>
                )}
                {mission.state === "반영 완료" && (
                  <button disabled={busy} onClick={() => act("revert")}>
                    반영 되돌리기
                  </button>
                )}
                {["오류", "취소"].includes(mission.state) && !mission.quick && (
                  <button disabled={busy} onClick={() => act("discard")}>
                    복사본 삭제
                  </button>
                )}
                {["완료", "반영 완료", "되돌림", "버림", "취소", "오류"].includes(mission.state) && !mission.archived && (
                  <button disabled={busy} onClick={() => act("archive")} title="목록에서 숨깁니다. 기록은 남습니다.">
                    보관
                  </button>
                )}
              </div>
            </div>
            <p className="meta10">
              {mission.project || mission.artifact || (mission.quick ? "일반 대화" : "새 프로젝트")}
              {mission.local ? ", 로컬 전용" : ""}
              {mission.summary && !mission.quick ? `. ${mission.summary}` : ""}
            </p>
            {mission.settings && !mission.quick && <p className="meta10">접수 당시 설정 · {describe(mission.settings)}</p>}
            {mission.fromChat && <button className="modelLink" onClick={()=>setFocus(mission.fromChat)}>작업을 시작한 대화 보기</button>}
            {mission.quick && mission.cards[0]?.sources?.length>0 && <details><summary>참고한 파일 {mission.cards[0].sources.length}개</summary>
              {mission.cards[0].sources.map(file=><div key={file}>{file}</div>)}</details>}
            {mission.error && <div className="alert10">{mission.error}</div>}
            {mission.state === "오류" && (needsReview || needsSetup) && (
              <div className="review10 bad">
                {needsReview && mission.review.issues.map((issue,k) => <p key={k}><code>{issue.file}</code> · {issue.problem}</p>)}
                {needsSetup && <p>검사 환경에 {mission.check.environment.join(", ")} 설치 후 다시 검사하세요.</p>}
                {!mission.archived && <button disabled={busy} onClick={() => act("retry")}>
                  {needsSetup ? "환경 변경 후 재검사" : mission.check?.ok === false ? "실패한 검사 다시 실행" : "검토 지적 사항 수정"}
                </button>}
              </div>
            )}
          </>
        ) : (
          <p className="empty10">아직 지시가 없습니다. 위 콘솔에서 팀장에게 첫 일을 맡겨 보세요.</p>
        )}

        {mission?.quick && <OfficeConversation key={mission.id} mission={mission} members={office.members} api={api}/>}
        {tab === "board" && mission && !mission.quick && (
          <div className="kanban10">
            {COLUMNS.map(([label, states]) => (
              <div key={label} className="col10">
                <h4>
                  {label} <small>{cards.filter((c) => states.includes(c.state)).length}</small>
                </h4>
                {cards
                  .filter((c) => states.includes(c.state))
                  .map((c) => (
                    <article key={c.id} data-state={c.state} style={{ "--who": owner(c)?.color || "#8a95a5" }}>
                      <b>{c.title}</b>
                      <small>
                        {c.owner ? owner(c)?.name : c.who === "any" ? "누구나" : owner(c)?.name + " 희망"}
                        {c.seconds ? `, ${c.seconds}초` : ""}
                        {c.state === "실패" ? ", 실패" : ""}
                      </small>
                      {c.files?.length > 0 && <code>{c.files.join(" ")}</code>}
                      {c.delegation && <small className="handoff10">위임 · {c.delegation}</small>}
                      {c.sources?.length>0 && <details><summary>참고한 파일 {c.sources.length}개</summary>
                        {c.sources.map(file=><div key={file}>{file}</div>)}</details>}
                      {c.skills?.length > 0 && (
                        <span className="chips10">
                          {c.skills.map((k) => (
                            <i key={k}>{skillName(k)}</i>
                          ))}
                        </span>
                      )}
                      {c.repair && <span className="chips10"><i className="fix10">자동 수리</i></span>}
                      {c.notes?.length > 0 && c.notes.at(-1)!==c.delegation && <small className="handoff10">{c.notes.at(-1).slice(0, 160)}</small>}
                      {c.result && (
                        <details>
                          <summary>결과 보기</summary>
                          <pre>{c.result}</pre>
                        </details>
                      )}
                    </article>
                  ))}
              </div>
            ))}
          </div>
        )}

        {tab === "report" && mission && !mission.quick && (
          <div className="report10">
            {mission.check && (
              <p className={"check10 " + (mission.check.ok ? "ok" : "bad")}>
                {mission.check.stages ? "자동 검사" : "기존 검사"} {mission.check.ok ? "통과" : "실패"} ({mission.check.kind})
              </p>
            )}
            {mission.check?.stages?.map((s,k) => (
              <details key={k} open={s.ok===false}>
                <summary>{s.ok == null ? "참고" : s.ok ? "통과" : "실패"} · {s.name}</summary>
                <pre>{s.detail}</pre>
              </details>
            ))}
            {mission.review?.requirements?.map((r,k) => (
              <p key={k}>{r.status} · {r.goal} <code>{r.file}</code></p>
            ))}
            {mission.review && (
              <div className={"review10 " + (mission.review.verdict === "수정 필요" ? "bad" : "")}>
                <b>
                  교차 검토 {mission.review.verdict}
                  {mission.review.by ? ` (${office.members.find((m) => m.id === mission.review.by)?.name})` : ""}
                </b>
                {mission.review.issues?.map((i, k) => (
                  <p key={k}>
                    <code>{i.file}</code> {i.problem}
                  </p>
                ))}
                {mission.review.ignored > 0 && <small>근거 코드가 없는 지적 {mission.review.ignored}건은 제외했습니다.</small>}
              </div>
            )}
            {mission.repairs > 0 && <p className="meta10">자동 수리 {mission.repairs}회를 거쳤습니다.</p>}
            {mission.report ? <Answer text={mission.report} /> : <p>카드가 모두 끝나면 팀장이 보고서를 씁니다.</p>}
            {mission.check?.log && (
              <details>
                <summary>검사 로그</summary>
                <pre>{mission.check.log}</pre>
              </details>
            )}
          </div>
        )}

        {tab === "diff" && mission && (
          <div className="diffs10">
            {detail?.diffs?.length ? (
              detail.diffs.map((d) => (
                <details key={d.file} open={detail.diffs.length < 4}>
                  <summary>
                    {d.created ? "새 파일 " : ""}
                    {d.file}
                  </summary>
                  <pre>
                    {d.lines.map((l, i) => (
                      <span key={i} className={l[0] === "+" ? "add" : l[0] === "-" ? "del" : ""}>
                        {l + "\n"}
                      </span>
                    ))}
                  </pre>
                </details>
              ))
            ) : (
              <p>아직 바뀐 파일이 없습니다.</p>
            )}
          </div>
        )}

        {tab === "log" && mission && !mission.quick && (
          <ol className="events10">
            {(mission.events || []).map((e, i) => (
              <li key={i}>
                <time>{new Date(e.time * 1000).toLocaleTimeString("ko-KR")}</time>
                {e.text}
              </li>
            ))}
          </ol>
        )}

      </section>
      {mission?.quick && composer}
    </div>
  );
}
