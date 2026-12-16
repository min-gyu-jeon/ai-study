import { Usage } from "./Studio7";
import { SkillList } from "./Studio6";
import React, { useEffect, useState, useRef } from "react";
import measured from "../../benchmarks/results.json";
import { createRoot } from "react-dom/client";
import {
  Archive,
  Undo2,
  Boxes,
  Armchair,
  FolderOpen,
  History,
  Users,
  SlidersHorizontal,
  ArrowUp,
  ChevronsUpDown,
  ChevronRight,
  PanelLeft,
  Plus,
  FileCode2,
  ArrowLeft,
  Check,
  Monitor,
  RotateCcw,
  ChevronDown,
  SquareTerminal,
  Clock3,
  Sun,
  Moon,
  Menu,
  X,
  MessagesSquare,
} from "lucide-react";
import { palette } from "../../office/room";
import "./style.css";
import {
  Board,
  Explorer,
  Options,
  JobTools,
  Answer,
  MonitorPage,
  TeamEditor,
  stored,
} from "./Workspace";
const fresh = {
  parent: "",
  newFile: "",
  due: "",
  repeat: 0,
  helpers: [],
  priority: 0,
  check: "",
};

function outcome(j) {
  const labels = {
    완료: j.mode === "질문" ? "답변 완료" : j.mode + " 완료",
    "검토 대기": "미저장 · 검토 대기",
    보류: "보류 · 미저장",
    "적용 완료": "파일 저장 완료",
    "복원 완료": "되돌리기 완료",
    오류: "작업 실패",
  };
  return labels[j.state] || j.state;
}

const base = "http://127.0.0.1:8000";
async function api(path, body) {
  if (window.__studioPreview) {
    if (path.startsWith("/studio"))
      return { projects: {}, staff: [], models: [], codex: false };
    if (path === "/jobs") return [];
    throw Error("격리된 미리보기에는 실제 API가 연결되지 않습니다.");
  }
  const res = await fetch(
    base + path,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {},
  );
  const data = await res.json();
  if (!res.ok)
    throw Error(
      typeof data.detail === "string" ? data.detail : "요청 내용을 확인하세요.",
    );
  return data;
}
const nav = [
  ["AI 오피스", Armchair],
  ["프로젝트", FolderOpen],
  ["작업 기록", History],
  ["직원 관리", Users],
  ["설정", SlidersHorizontal],
  ["업무 관리", PanelLeft],
  ["결과물", FileCode2],
  ["스킬 관리", Boxes],
  ["모니터링", Monitor],
  ["팀 오피스", Users],
];
const modes = ["질문", "디자인", "코드 검토", "수정안"];
import { Artifact } from "./Autopilot";
import PixelOffice from "./PixelOffice";
const TeamOffice = React.lazy(() => import("./TeamOffice"));
import { Routing, Follow, Preview } from "./Studio4";
import "./studio4.css";
import { Result, Filters, matches } from "./Visibility";
import "./visibility.css";
import {
  OfficeWorkspace,
  Attachments,
  VerifiedDraft,
  rooms,
  destination,
} from "./OfficeWorkspace";
import "./office5.css";
function App() {
  const [filter, filterBy] = useState(0);
  const [view, showView] = useState("main");

  const [engine, setEngine] = stored("engine", "hybrid"),
    [model4, setLeader] = stored("leader", "");
  const [direct, chat] = stored("direct5", -1),
    [meeting, meet] = useState(false),
    [revisions, revise] = useState(1),
    [rag, index] = useState(true);
  const [semanticPrefs, saveSemantic] = stored("semantic7", {});
  const [forkProject, setForkProject] = useState(false);
  const [allowCodex, allow] = useState(false);
  const [callLimit, limit] = stored("callLimit7", 3);
  const local = engine === "local";

  const seen = useRef({});
  const [toast, notify] = useState(null);
  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => notify(null), 8000);
    return () => clearTimeout(id);
  }, [toast]);
  const [theme, setTheme] = useState(
    () => localStorage.getItem("studioTheme") || "system",
  );
  const [systemDark, setSystemDark] = useState(
    () => matchMedia("(prefers-color-scheme: dark)").matches,
  );
  const night = theme === "system" ? systemDark : theme === "dark";
  useEffect(() => {
    const media = matchMedia("(prefers-color-scheme: dark)");
    const update = () => setSystemDark(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = night ? "dark" : "light";
    localStorage.setItem("studioTheme", theme);
  }, [theme, night]);
  const [room, rememberRoom] = stored("room5", "");
  const [page, setPage] = useState(9),
    [studio, setStudio] = useState({ projects: {}, models: [], staff: [] }),
    [jobs, setJobs] = useState([]),
    [key, select] = useState(room),
    [job, setJob] = useState(null);
  const [launch, setLaunch] = stored("launch5", "auto");
  const [project, choose] = stored("lastProject", "");
  const [disabledSkills, disable] = stored("disabledSkills6", []);
  const [thinking, setThinking] = stored("autoThinking61", false);
  const [memoryPrefs, saveMemoryPrefs] = stored("memoryPrefs6", {});
  const semantic = !!semanticPrefs[project];
  const dense = (value) => saveSemantic({ ...semanticPrefs, [project]: value });
  const projectMemory = memoryPrefs[project] !== false;
  const enableMemory = (value) =>
    saveMemoryPrefs({ ...memoryPrefs, [project]: value });
  const automatic = ["auto", "local"].includes(launch) && page === 0;
  const [mode, setMode] = useState("질문"),
    [title, type] = useState(""),
    [auto, toggle] = useState(false),
    [models, setModels] = useState([]),
    [error, fail] = useState(""),
    [busy, wait] = useState(false),
    [menu, show] = useState(false);
  const [codexModel, setCodex] = useState(
    () => localStorage.getItem("studio.codexModel") || "",
  );
  const [effort, setEffort] = useState(
    () => localStorage.getItem("studio.effort") || "",
  );
  const leader =
    (page === 0 && launch !== "expert" && studio.chatModel) ||
    (launch === "expert" || studio.models.includes(model4) ? model4 : "") ||
    (studio.qwenReady ? studio.qwen4 : studio.models[0]) ||
    "";
  const chatLocal = launch === "chat" || local;
  const contact =
    !automatic && chatLocal && (launch === "chat" || mode === "질문")
      ? direct
      : -1;
  const [shelf, openShelf] = useState(false);
  const [office, setOffice] = useState({ members: [], missions: [], skills: [] });
  const [officeError, setOfficeError] = useState("");
  const [focusMission, setFocusMission] = useState("");
  const [orderTick, newOrder] = useState(0);
  const [localOnly, setLocalOnly] = stored("office10.local", false);
  const reloadOffice = React.useCallback(async () => {
    try {
      setOffice(await api("/office"));
      setOfficeError("");
    } catch {
      setOfficeError("서버에 연결할 수 없습니다. Studio 서버가 켜져 있는지 확인하세요.");
    }
  }, []);
  useEffect(() => {
    let stop = false,
      timer;
    const poll = async () => {
      if (!document.hidden) await reloadOffice();
      if (!stop) timer = setTimeout(poll, page === 9 ? 1500 : 5000);
    };
    poll();
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [page]);
  const threads = office.missions.filter((m) => !m.archived === !shelf);
  const shelved = office.missions.filter((m) => m.archived).length;
  async function tidy(path) {
    try {
      await api(path, {});
      await reloadOffice();
    } catch (e) {
      fail(e.message);
    }
  }
  const [panel, setPanel] = useState("status");
  useEffect(() => {
    allow(false);
    setForkProject(false);
  }, [project, launch]);
  function talk(i) {
    chat(i === 5 ? -1 : i);
    setLaunch("chat");
    setMode("질문");
    meet(false);
    configure(fresh);
    input.current?.focus();
  }
  const directModels = models.map((v, i) =>
    launch === "chat" && i === contact && !studio.models.includes(v)
      ? leader
      : v,
  );
  const catalog = studio.codexModels || {};
  const levels = codexModel
    ? catalog[codexModel] || []
    : ["low", "medium", "high"];
  const invalid =
    !local &&
    !!studio.codexModels &&
    ((codexModel && !catalog[codexModel]) ||
      (effort && !levels.includes(effort)));
  function pickEffort(value) {
    setEffort(value);
    localStorage.setItem("studio.effort", value);
  }
  function pickCodex(value) {
    setCodex(value);
    localStorage.setItem("studio.codexModel", value);
    if (value && !catalog[value].includes(effort)) pickEffort("");
  }
  const codexPicker = (
    <div className="codexPicker">
      <label>
        Codex 모델
        <select value={codexModel} onChange={(e) => pickCodex(e.target.value)}>
          <option value="">CLI 기본값</option>
          {Object.keys(catalog).map((m) => (
            <option key={m}>{m}</option>
          ))}
          {codexModel && !catalog[codexModel] && (
            <option value={codexModel} disabled>
              {codexModel} (확인 필요)
            </option>
          )}
        </select>
      </label>
      <label>
        추론 강도
        <select value={effort} onChange={(e) => pickEffort(e.target.value)}>
          <option value="">{automatic ? "자동 배정" : "기본값"}</option>
          {levels.map((v) => (
            <option key={v} value={v}>
              {
                {
                  low: "Low · 낮음",
                  medium: "Medium · 보통",
                  high: "High · 높음",
                }[v] || v
              }
            </option>
          ))}
        </select>
      </label>
      {invalid && <span className="red">모델과 강도를 다시 선택하세요.</span>}
      {studio.codexModels && !Object.keys(catalog).length && (
        <small>
          모델 목록을 불러오지 못해 CLI 기본 모델만 사용할 수 있습니다.
        </small>
      )}
    </div>
  );
  const input = useRef();
  const [selected, pick] = useState([]),
    [options, configure] = useState(fresh);
  const [memories, memo] = stored("memories", {}),
    [allSkills, saveSkills] = stored("skills", []),
    [profiles, saveProfiles] = stored("profiles", []);
  const skills = allSkills
    .filter((s) => s.active)
    .map(({ versions, ...current }) => current);
  const activeProfiles = profiles.filter((p) => p.active);
  const memory = memories[project] || "";
  const manual =
    local ||
    !!(skills.length || activeProfiles.length || options.repeat || options.due);
  function switchProject(p) {
    if (p !== project) {
      choose(p);
      rememberRoom("");
      if (page === 0) {
        select("");
        setJob(null);
      }
      pick([]);
      configure(fresh);
      toggle(false);
    }
  }
  const running = jobs.find((j) => ["진행 중", "취소 중"].includes(j.state));
  useEffect(() => {
    if (page === 0 && job?.id === room && job?.artifact && !activeJob) {
      const target = destination(job);
      if (target !== project) {
        choose(target);
        pick([]);
        refresh();
      }
    }
  }, [page, job?.id, job?.state, room]);
  const activeJob = job && ["진행 중", "대기", "취소 중"].includes(job.state);
  function editAgain() {
    setLaunch(job.autopilot ? (job.localOnly ? "local" : "auto") : "expert");
    type(job.title);
    setMode(job.mode);
    reuse(job);
    newJob(job.project);
    pick(job.selected || []);
    configure({
      ...fresh,
      newFile: job.newFile || "",
      parent: job.parent || "",
      check: job.check || "",
      helpers: job.helpers || [],
    });
  }
  const refreshGeneration = useRef(0);
  function refresh() {
    const generation = ++refreshGeneration.current;
    api(
      launch === "local" || (local && !allowCodex)
        ? "/studio?local=true"
        : "/studio",
    )
      .then((s) => {
        if (refreshGeneration.current !== generation) return;
        setStudio(s);
        setModels((prev) =>
          s.staff.map((entry, i) =>
            i === 5
              ? "Codex"
              : prev[i] ||
                localStorage.getItem("studio.q4.staff." + i) ||
                entry[2],
          ),
        );
      })
      .catch((e) => fail(e.message));
  }
  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 30000);
    return () => clearInterval(id);
  }, [local, launch, allowCodex]);
  useEffect(() => {
    let done = false,
      timer;
    async function sync() {
      try {
        const list = await api("/jobs");
        if (!done) {
          fail((prev) => (prev === "서버 연결을 확인하세요." ? "" : prev));
          const finished = list.find(
            (j) =>
              ["진행 중", "취소 중", "대기"].includes(seen.current[j.id]) &&
              !["진행 중", "취소 중", "대기"].includes(j.state),
          );
          seen.current = Object.fromEntries(list.map((j) => [j.id, j.state]));
          if (finished) {
            if (key !== finished.id) notify(finished);
            if (
              window.Notification?.permission === "granted" &&
              document.hidden
            )
              new Notification("Mingyu · " + outcome(finished));
          }
          setJobs(list);
          if (key && !list.some((item) => item.id === key)) {
            if (room === key) rememberRoom("");
            select("");
            setJob(null);
            fail("대화 기록을 찾지 못했습니다. 새 대화를 시작하세요.");
            return;
          }
        }
        if (key) {
          const detail = await api("/jobs/" + key);
          if (!done) setJob(detail);
        }
      } catch (e) {
        if (!done) fail("서버 연결을 확인하세요.");
      }
      if (!done) timer = setTimeout(sync, key ? 1000 : 2500);
    }
    sync();
    return () => {
      done = true;
      clearTimeout(timer);
    };
  }, [key]);
  function go(i) {
    setPanel("status");
    filterBy(0);
    showView("main");
    setPage(i);
    select(i === 0 ? room : "");
    setJob(null);

    show(false);
    fail("");
    window.scrollTo(0, 0);
  }
  function open(id) {
    go(2);
    select(id);
  }
  function enter(j) {
    go(0);
    choose(destination(j));
    rememberRoom(j.id);
    select(j.id);
    setPanel("status");
    pick([]);
    configure(fresh);
    type("");
    chat(j.direct ?? -1);
    setLaunch(
      j.direct >= 0
        ? "chat"
        : j.localOnly || launch === "local"
          ? "local"
          : "auto",
    );
    meet(false);
    toggle(false);
  }
  function newJob(p = project) {
    rememberRoom("");
    go(0);
    select("");
    setPanel("status");
    switchProject(p);
    toggle(false);
    setTimeout(() => input.current?.focus(), 50);
  }
  const steering =
    page === 0 &&
    job?.id === room &&
    job?.autopilot &&
    ["진행 중", "대기"].includes(job.state);
  async function submit() {
    if (steering) {
      if (!title.trim() || busy) return;
      wait(true);
      fail("");
      try {
        const result = await api("/steer/" + job.id, { text: title.trim() });
        setJob((prev) => (prev?.id === job.id ? result : prev));
        type("");
      } catch (e) {
        fail(e.message);
      } finally {
        wait(false);
      }
      return;
    }
    if (
      (launch === "expert" && invalid) ||
      (room && (!job || activeJob)) ||
      !title.trim() ||
      busy ||
      !online ||
      (!automatic && launch === "expert" && mode === "수정안" && !project)
    )
      return;
    wait(true);
    fail("");
    try {
      const j = await api("/jobs", {
        title,
        mode: launch === "expert" ? mode : "질문",
        autopilot: automatic,
        localOnly: launch === "local" || launch === "chat",
        allowCodex: automatic && launch === "auto" && allowCodex,
        callLimit,
        modelsPinned: studio.staff.some(
          (s, i) => i !== 5 && directModels[i] !== s[2],
        ),
        forkProject: Boolean(automatic && project && forkProject),
        thinking: automatic && thinking,
        project,
        models: directModels,
        disabledSkills,
        projectMemory,
        codexModel,
        effort,
        ...(launch === "expert" ? options : fresh),
        parent: room || options.parent,
        engine: launch !== "expert" ? "local" : engine,
        leader: launch !== "expert" || local ? leader : "",
        meeting: launch === "expert" && contact < 0 && meeting,
        revisions: launch === "expert" && mode === "수정안" ? revisions : 0,
        direct: contact,
        rag,
        semantic,
        helpers: launch !== "expert" || contact >= 0 ? [] : options.helpers,
        selected,
        memory,
        skills,
        profiles: activeProfiles,
        due:
          launch === "expert" && options.due
            ? new Date(options.due).getTime() / 1000
            : 0,
        newFile:
          launch === "expert" && mode === "수정안"
            ? options.newFile.trim()
            : "",
        check: launch === "expert" && mode === "수정안" ? options.check : "",
        auto: launch === "expert" && mode === "수정안" && !manual && auto,
      });
      configure(fresh);
      pick([]);
      setJobs((prev) => [j, ...prev.filter((x) => x.id !== j.id)]);
      type("");
      toggle(false);
      rememberRoom(j.id);
      select(j.id);
      setJob(null);
      setPanel("status");
    } catch (e) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  async function change(action) {
    wait(true);
    fail("");
    try {
      const updated = await api(
        action === "cancel" ? "/cancel/" + key : "/jobs/" + key + "/" + action,
        {},
      );
      setJob((prev) => (prev?.id === key ? updated : prev));
      refresh();
      setJobs(await api("/jobs"));
    } catch (e) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  const list = (rows, filtered = false) => (
    <div className="list">
      {rows.length ? (
        rows.map((j) => (
          <button key={j.id} onClick={() => open(j.id)}>
            <SquareTerminal />
            <span className="grow">
              <span>{j.title}</span>
              <small>
                {j.project || "일반"} · {j.mode} ·{" "}
                {new Date(j.time * 1000).toLocaleString("ko-KR")}
              </small>
            </span>
            <em
              data-state={j.state}
              className={j.state === "오류" ? "red" : ""}
            >
              {outcome(j)}
            </em>
            <ChevronRight />
          </button>
        ))
      ) : (
        <div className="empty">
          <Clock3 />
          {filtered
            ? "해당 상태의 작업이 없습니다."
            : "첫 요청을 보내면 작업 과정과 결과가 여기에 기록됩니다."}
        </div>
      )}
    </div>
  );
  const staff = (i) => {
    const s = studio.staff[i];
    return (
      s && (
        <div className="person" key={i}>
          <i style={{ background: palette[i] }} />
          <div className="grow">
            <b>
              {s[0]} · {s[1]}
            </b>
            <small>{s[3]}</small>
          </div>
          {i !== 5 && (
            <button
              className="solo"
              onClick={() => {
                setEngine("local");
                chat(i);
                type("");
                setMode("질문");
                setLaunch("chat");
                meet(false);
                configure(fresh);
                newJob();
              }}
            >
              1:1 대화
            </button>
          )}
          {i === 5 ? (
            <em>
              자동 · {studio.chatModel || studio.qwen4} / 전문가 ·{" "}
              {local ? leader : "Codex"}
            </em>
          ) : (
            <select
              aria-label={s[1] + " 모델"}
              value={models[i] || ""}
              onChange={(e) => {
                const next = [...models];
                next[i] = e.target.value;
                localStorage.setItem("studio.q4.staff." + i, next[i]);
                setModels(next);
              }}
            >
              {[...new Set([models[i], ...studio.models])].map((m) => (
                <option key={m} value={m}>
                  {m === studio.qwen4 ? "Qwen4 35B-A3B · GPU" : m}
                  {studio.models.includes(m) ? "" : " (연결 확인)"}
                </option>
              ))}
            </select>
          )}
        </div>
      )
    );
  };
  const [justEnded, showEnding] = useState(null);
  const previousLive = useRef(null);
  useEffect(() => {
    if (!key || job?.id !== key) {
      previousLive.current = null;
      showEnding(null);
      return;
    }
    if (job.state === "진행 중") {
      previousLive.current = key;
      return;
    }
    if (previousLive.current !== key || activeJob) return;
    previousLive.current = null;
    showEnding(key);
    const t = setTimeout(() => showEnding(null), 4500);
    return () => clearTimeout(t);
  }, [key, job?.id, job?.state]);
  const officeProps = {
    staff: studio.staff,
    night,
    profiles: activeProfiles,
    profile: staff,
  };
  const online = automatic
    ? studio.models.includes(leader)
    : chatLocal
      ? studio.models.includes(contact >= 0 ? directModels[contact] : leader)
      : studio.codex;
  const picker4 = (
    <Routing
      local={local}
      engine={setEngine}
      {...{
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
      }}
    />
  );
  function reuse(j) {
    setEngine(j.engine || "hybrid");
    chat(j.direct ?? -1);
    meet(!!j.meeting);
    index(j.rag !== false);

    revise(j.revisions ?? 1);
    if (j.leader) setLeader(j.leader);
  }

  return (
    <>
      {menu && (
        <button
          className="shade"
          aria-label="메뉴 닫기"
          onClick={() => show(false)}
        />
      )}
      <aside className={menu ? "show" : ""}>
        <div className="brand">
          <span>
            <Boxes size={25} />
          </span>
          Mingyu <strong>Studio</strong>
        </div>
        <button
          className="new"
          onClick={() => {
            type("");
            configure(fresh);
            chat(-1);
            meet(false);
            setMode("질문");
            pick([]);
            setFocusMission("");
            newOrder((n) => n + 1);
            go(9);
          }}
        >
          <Plus />새 지시
        </button>
        <label>워크스페이스</label>
        {[9, 1, 5, 3, 4]
          .map((i) => [...nav[i], i])
          .map(([name, Icon, i]) => (
            <button
              key={name}
              className={page === i ? "selected" : ""}
              onClick={() => go(i)}
            >
              <Icon />
              {name}
              {i === 2 && jobs.length > 0 && <small>{jobs.length}</small>}
            </button>
          ))}
        <hr />
        <div className="recentHead">
          <label>{shelf ? "보관함" : "최근 지시"}</label>
          {!shelf && threads.length > 0 && (
            <button
              title="끝난 지시를 모두 보관함으로 옮깁니다. 진행 중이거나 승인을 기다리는 지시는 남습니다."
              onClick={() => tidy("/office/archive-finished")}
            >
              정리
            </button>
          )}
          {(shelved > 0 || shelf) && (
            <button onClick={() => openShelf(!shelf)}>
              {shelf ? "돌아가기" : `보관함 ${shelved}`}
            </button>
          )}
        </div>
        <div className="recents">
          {threads.map((m) => (
            <div className="recentRow" key={m.id}>
              <button
                onClick={() => {
                  setFocusMission(m.id);
                  go(9);
                }}
                className={page === 9 && focusMission === m.id ? "selected" : ""}
              >
                <MessagesSquare />
                <span className="cut">
                  {m.text}
                  <small data-state={m.state}>
                    {m.project || m.artifact || (m.quick ? "질문" : "새 프로젝트")}, {m.state}
                    {m.local ? ", 로컬" : ""}
                  </small>
                </span>
              </button>
              {!["계획 대기", "계획 중", "진행", "보고 중"].includes(m.state) && (
                <button
                  className="shelve"
                  aria-label={shelf ? "보관함에서 꺼내기" : "보관하기"}
                  title={shelf ? "보관함에서 꺼내기" : "보관하기. 기록은 지우지 않습니다"}
                  onClick={() => tidy(`/office/missions/${m.id}/${shelf ? "unarchive" : "archive"}`)}
                >
                  {shelf ? <Undo2 /> : <Archive />}
                </button>
              )}
            </div>
          ))}
          {!threads.length && (
            <small>{shelf ? "보관한 지시가 없습니다." : "팀 오피스에서 첫 일을 맡겨 보세요."}</small>
          )}
        </div>
        <div className="bottom">
          <Monitor />
          <div>
            로컬 워크스페이스<small>Studio 10.0</small>
          </div>
        </div>
      </aside>
      <main>
        <header>
          <button aria-label="메뉴" onClick={() => show(true)}>
            <Menu />
          </button>
          <span>워크스페이스</span>
          <ChevronRight />
          {nav[page][0]}
          <div className="spacer" />
          {page === 0 && (
            <button title="실행 모드" onClick={() => input.current?.focus()}>
              {launch === "auto"
                ? allowCodex
                  ? "⚡ 자동 + Codex"
                  : "⚡ 자동"
                : launch === "local"
                  ? "로컬 전용"
                  : launch === "chat"
                    ? "대화"
                    : "전문가"}
            </button>
          )}
          <button
            className="theme"
            aria-label={night ? "라이트 모드" : "다크 모드"}
            title={night ? "라이트 모드" : "다크 모드"}
            onClick={() => setTheme(night ? "light" : "dark")}
          >
            {night ? <Sun /> : <Moon />}
          </button>
          {page === 9 ? (
            <button
              onClick={() => setLocalOnly(!localOnly)}
              aria-pressed={localOnly}
              title={localOnly ? "Gemma4와 Qwen4만 일합니다. 외부로 아무것도 보내지 않습니다." : "Codex도 함께 일합니다."}
            >
              <i className={localOnly ? "offline" : "dot"} />
              {localOnly ? "로컬 전용" : "Codex 사용"}
            </button>
          ) : (
          <button onClick={() => go(4)}>
            <i className={online ? "dot" : "offline"} />
            {(page === 0 ? launch !== "expert" || local : local)
              ? online
                ? launch === "auto" && allowCodex
                  ? "로컬 + Codex"
                  : "로컬 전용"
                : "모델 확인"
              : online
                ? "Codex 총괄"
                : "로그인 확인"}
          </button>
          )}
          <button aria-label="설정" onClick={() => go(4)}>
            <SlidersHorizontal />
          </button>
        </header>
        <article className={page === 0 ? "workspace5" : page === 9 ? "officePage" : ""}>
          {[5, 6, 2, 7, 8, 4].includes(page) && (
            <div className="tabs">
              {([4, 7, 8].includes(page) ? [4, 7, 8] : [5, 2, 6]).map((i) => (
                <button
                  key={i}
                  className={page === i ? "on" : ""}
                  onClick={() => go(i)}
                >
                  {nav[i][0]}
                </button>
              ))}
            </div>
          )}
          {toast && (
            <div className="bar toast" role="status">
              <button
                onClick={() => {
                  enter(toast);
                  notify(null);
                }}
              >
                {outcome(toast)} · {toast.title.slice(0, 30)}
                <ChevronRight />
              </button>
              <button onClick={() => notify(null)} aria-label="알림 닫기">
                <X />
              </button>
            </div>
          )}
          {error && (
            <div className="error">
              {error}
              <button onClick={() => fail("")}>
                <X />
              </button>
            </div>
          )}
          {page !== 0 && page !== 9 && !key && (
            <div className="heading">
              <h1>{nav[page][0]}</h1>
            </div>
          )}
          {page === 0 && (
            <>
              <OfficeWorkspace
                {...{
                  api,
                  officeProps,
                  project,
                  change,
                  busy,
                  go,
                  open,
                  panel,
                  setPanel,
                  talk,
                  enter,
                  jobs,
                  contact,
                  launch,
                  projectMemory,
                  enableMemory,
                  semantic,
                  dense,
                }}
                job={job?.id === key ? job : null}
                loading={!!key && !job}
                room={room}
              >
                <div className="composer ws">
                  <div className="tabs">
                    {[
                      ["auto", "자동"],
                      ["chat", "대화"],
                      ["local", "로컬 전용"],
                      ["expert", "전문가"],
                    ].map(([id, label]) => (
                      <button
                        key={id}
                        aria-pressed={launch === id}
                        className={launch === id ? "on" : ""}
                        onClick={() => {
                          setLaunch(id);
                          chat(-1);
                          configure(fresh);
                          toggle(false);
                        }}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                  {project && studio.agentGuides?.includes(project) && !steering && (
                    <small>AGENTS.md · 요청 시 프로젝트 지침 자동 참조</small>
                  )}
                  {automatic && project && !steering && (
                    <label><input type="checkbox" checked={forkProject} onChange={e=>setForkProject(e.target.checked)} />
                      새 폴더에서 확장 · 소스와 패키지 설정 복사
                    </label>
                  )}
                  {launch === "auto" && !steering && (
                    <details className="auto7">
                      <summary>
                        {allowCodex
                          ? "Codex 허용 · 최대 " + callLimit + "회"
                          : "로컬 우선 · Codex 꺼짐"}
                      </summary>
                      <label>
                        <input
                          type="checkbox"
                          checked={allowCodex}
                          onChange={(e) => allow(e.target.checked)}
                        />
                        이 프로젝트에서 자동 작업에 Codex 사용 허용
                      </label>
                      <small>
                        허용하면 요청, 대화·기억, 관련 코드와 검사 결과가 외부로
                        전송될 수 있습니다. 모드 또는 프로젝트를 바꾸면
                        해제됩니다.
                      </small>
                      {allowCodex && (
                        <>
                          <label>
                            작업당 최대 호출{" "}
                            <select
                              value={callLimit}
                              onChange={(e) => limit(+e.target.value)}
                            >
                              {[1, 3, 5, 10, 20, 30].map((n) => (
                                <option key={n}>{n}</option>
                              ))}
                            </select>
                          </label>
                          {codexPicker}
                          <small>
                            추론 기본값은 난이도에 따라 자동 선택합니다. 한도
                            도달 또는 연결 실패 시 로컬로 계속합니다.
                          </small>
                        </>
                      )}
                    </details>
                  )}
                  {launch === "expert" && (
                    <div className="tabs">
                      {modes.map((m) => (
                        <button
                          key={m}
                          className={m === mode ? "on" : ""}
                          onClick={() => {
                            setMode(m);
                            toggle(false);
                          }}
                        >
                          {m}
                        </button>
                      ))}
                    </div>
                  )}
                  {contact >= 0 && (
                    <button onClick={() => chat(-1)}>
                      {" "}
                      {studio.staff[contact]?.[0]}와 1:1 대화 ×
                    </button>
                  )}
                  <textarea
                    disabled={busy}
                    ref={input}
                    maxLength={steering ? 1000 : 3000}
                    value={title}
                    placeholder={
                      steering
                        ? "추가 지시를 보내면 다음 단계에서 계획을 갱신합니다."
                        : automatic
                          ? "예시 · 할 일 관리 웹앱을 만들어줘"
                          : mode === "수정안"
                            ? "어느 부분을 어떻게 수정할까요?"
                            : "팀에 어떤 작업을 맡길까요?"
                    }
                    onChange={(e) => type(e.target.value)}
                    onKeyDown={(e) => {
                      if (
                        e.key === "Enter" &&
                        !e.shiftKey &&
                        !e.nativeEvent.isComposing
                      ) {
                        e.preventDefault();
                        submit();
                      }
                    }}
                  />
                  <div className="controls">
                    <Attachments
                      {...{ api, project, selected, pick, type, fail }}
                    />
                    <div className="pick">
                      <FolderOpen />
                      <select
                        aria-label="프로젝트 선택"
                        value={project}
                        onChange={(e) => {
                          switchProject(e.target.value);
                          toggle(false);
                        }}
                      >
                        <option value="">일반 · 새 프로젝트</option>
                        {Object.keys(studio.projects).map((p) => (
                          <option key={p}>{p}</option>
                        ))}
                      </select>
                      <ChevronDown />
                    </div>
                    {launch === "expert" && mode === "수정안" && (
                      <label
                        title={manual ? "반복·예약 시 자동 저장 불가" : ""}
                      >
                        <input
                          type="checkbox"
                          checked={auto && !manual}
                          disabled={manual}
                          onChange={(e) => toggle(e.target.checked)}
                        />
                        이번만 자동 저장
                      </label>
                    )}
                    <button
                      className="send"
                      disabled={
                        steering
                          ? busy || !title.trim() || title.length > 1000
                          : (launch === "expert" && !!invalid) ||
                            (!!room && (!job || activeJob)) ||
                            !title.trim() ||
                            busy ||
                            !online ||
                            (!automatic &&
                              launch === "expert" &&
                              mode === "수정안" &&
                              !project)
                      }
                      onClick={submit}
                      aria-label={steering ? "추가 지시" : "작업 시작"}
                      title={
                        steering
                          ? "추가 지시"
                          : running
                            ? "대기열에 추가"
                            : "작업 시작"
                      }
                    >
                      {steering
                        ? "추가 지시"
                        : activeJob
                          ? "진행 중"
                          : busy
                            ? "접수 중"
                            : running
                              ? "대기열에 추가"
                              : options.due
                                ? "예약 등록"
                                : "작업 시작"}
                      <ArrowUp />
                    </button>
                  </div>
                  {launch === "expert" && (
                    <div className="configRows">
                      {" "}
                      {picker4}
                      {!local && (
                        <details className="settingsBox" open={!!invalid}>
                          <summary>
                            Codex 모델 및 추론 강도
                            <span>
                              {codexModel || "기본 모델"} · {effort || "기본값"}
                            </span>
                          </summary>
                          {codexPicker}
                        </details>
                      )}
                      <Options
                        {...{
                          options,
                          mode,
                          project,
                          selected,
                          go,
                          auto,
                          skills,
                        }}
                        profiles={activeProfiles}
                        update={(v) => configure({ ...options, ...v })}
                      />
                    </div>
                  )}
                </div>
                {!online && (
                  <small className="red">
                    {launch === "expert" && !local
                      ? "Codex 로그인을 확인하세요."
                      : "로컬 모델 연결을 확인하세요."}
                  </small>
                )}
                {launch === "expert" && !local && (
                  <small>
                    요청과 대화, 참조 코드 및 지침을 Codex로 전송합니다.{" "}
                    {auto && !manual && "검토 통과 시 원본에 자동 저장합니다."}
                  </small>
                )}
              </OfficeWorkspace>
            </>
          )}
          {page === 1 && (
            <Explorer
              key={project}
              {...{ api, studio, project, selected, pick, memory }}
              choose={switchProject}
              start={() => newJob()}
              remember={(v) => memo({ ...memories, [project]: v })}
            />
          )}
          {(page === 5 || page === 6) && (
            <Board jobs={jobs} open={open} results={page === 6} />
          )}
          {page === 7 && (
            <>
              <SkillList
                {...{ studio, disabledSkills, disable, thinking, setThinking }}
              />
              <TeamEditor api={api} skill items={allSkills} set={saveSkills} />
            </>
          )}
          {page === 8 && <MonitorPage {...{ api, jobs, studio }} />}
          {page === 9 && (
            <React.Suspense fallback={<p>팀 오피스를 여는 중…</p>}>
              <TeamOffice
                api={api}
                projects={studio.projects}
                office={office}
                setOffice={setOffice}
                reload={reloadOffice}
                offline={officeError}
                focus={focusMission}
                setFocus={setFocusMission}
                orderTick={orderTick}
                local={localOnly}
                setLocal={setLocalOnly}
              />
            </React.Suspense>
          )}
          {page === 2 && !key && (
            <>
              <Filters jobs={jobs} filter={filter} choose={filterBy} />
              {list(
                jobs.filter((j) => matches(j, filter)),
                !!filter,
              )}
            </>
          )}
          {page === 2 && key && (
            <>
              {job && (
                <button className="solid" onClick={() => enter(job)}>
                  오피스에서 대화 이어가기
                </button>
              )}
              <button className="back" onClick={() => go(2)}>
                <ArrowLeft />
                작업 기록
              </button>
              {job?.id !== key && <p role="status">작업 기록을 불러오는 중…</p>}
              {job?.id === key && (
                <>
                  {job.title.length > 160 ? (
                    <details className="longRequest">
                      <summary>
                        {job.title.slice(0, 100)}… · 요청 전체 보기
                      </summary>
                      <p>{job.title}</p>
                    </details>
                  ) : (
                    <h2 className="requestTitle">{job.title}</h2>
                  )}
                  <Result
                    j={job}
                    staff={studio.staff}
                    api={api}
                    edit={editAgain}
                    changes={() => showView("changes")}
                  />
                  <div className="viewTabs">
                    {[
                      ["main", activeJob ? "실시간 진행" : "작업 결과"],
                      ["changes", "변경 파일 " + (job.diffs?.length || 0)],
                      ["team", "직원별 기록 " + job.answers.length],
                      ["logs", "실행 기록·연동"],
                      ...(!activeJob ? [["pixel", "픽셀 리플레이"]] : []),
                    ].map(([id, label]) => (
                      <button
                        key={id}
                        aria-pressed={view === id}
                        onClick={() => showView(id)}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                  {((view === "main" && (activeJob || justEnded === job.id)) ||
                    view === "pixel") && (
                    <PixelOffice
                      key={"pixel-" + job.id}
                      {...officeProps}
                      job={job}
                    />
                  )}
                  {view === "main" && job.plan?.length > 0 && (
                    <details className="card autopilotPlan" open={activeJob}>
                      <summary>
                        파일 작업 목록 ·{" "}
                        {
                          job.plan.filter((item) => item.state === "초안 완료")
                            .length
                        }
                        /{job.plan.length} 초안 완료
                      </summary>
                      {job.plan.map((item) => (
                        <div key={item.path}>
                          <strong>{item.owner || '준'} · {item.path}</strong>
                          <span>{item.state}</span>
                          <small>{item.goal}</small>
                        </div>
                      ))}
                    </details>
                  )}
                  {view === "main" && !activeJob && (
                    <>
                      <VerifiedDraft job={job} />
                      {job.final && (
                        <section className="verdict">
                          <b>
                            {job.direct >= 0
                              ? (job.answers.at(-1)?.name || "담당자") +
                                " · 답변"
                              : job.autopilot
                                ? "자동 작업 결과"
                                : job.engine === "local"
                                  ? "민규 · 로컬 최종 답변"
                                  : "민규 · Codex 최종 답변"}
                          </b>
                          <Answer text={job.final} />
                        </section>
                      )}

                      {!job.final && (
                        <div className="card">
                          {job.error || job.notice || outcome(job)}
                          {job.errorDetail && (
                            <details>
                              <summary>오류 원문</summary>
                              {job.errorDetail}
                            </details>
                          )}
                          {job.canResume && (
                            <button
                              className="solid"
                              disabled={busy}
                              onClick={() => change("resume")}
                            >
                              {job.canRevise ? "의견 반영해 다시 수정" : "이어서 실행"}
                            </button>
                          )}
                        </div>
                      )}
                      {job.diffs?.length > 0 && (
                        <button
                          className="fileJump"
                          onClick={() => showView("changes")}
                        >
                          변경 파일 {job.diffs.length}개 ·{" "}
                          {job.diffs.map((d) => d.file).join(", ")}
                          <ChevronRight />
                        </button>
                      )}
                      <button className="back" onClick={editAgain}>
                        요청 편집 및 다시 시도
                        <ChevronRight />
                      </button>
                    </>
                  )}
                  {view === "team" && (
                    <>
                      {" "}
                      <p>
                        {job.engine === "local"
                          ? "로컬 전용 · " +
                            (job.direct >= 0
                              ? job.models[job.direct]
                              : job.leader)
                          : "Codex · " +
                            (job.codexModel || "CLI 기본값") +
                            " · 추론 강도 " +
                            (job.effort || "기본값")}{" "}
                        {job.meeting && " · 팀 회의"}{" "}
                        {job.round > 1 && " · " + job.round + "차"}
                      </p>
                      {job.retrieval && (
                        <details className="refs4">
                          <summary>
                            RAG 근거 · {job.retrieval.files}개 파일 중{" "}
                            {job.retrieval.sources.length}개 검색{" "}
                            {job.retrieval.fallback ||
                              (job.retrieval.embedded != null
                                ? " · Qwen3 의미 검색"
                                : "")}
                          </summary>
                          {job.retrieval.sources.map((r) => (
                            <p key={r.file}>
                              {r.file} · {r.line}행부터 · {r.symbols.join(", ")}
                            </p>
                          ))}
                        </details>
                      )}
                      {job.answers.length > 1 && (
                        <h2>{job.meeting ? "회의실" : "처리 과정"}</h2>
                      )}
                      <div className="dialog4">
                        {job.route.map((r, i) =>
                          job.final && i === job.route.length - 1 ? null : (
                            <div key={i} className="step">
                              <b>
                                {job.answers[i]?.label && (
                                  <span>{job.answers[i].label} · </span>
                                )}
                                {job.answers[i]?.name || studio.staff[r]?.[0]} ·{" "}
                                {studio.staff[r]?.[1]}
                              </b>
                              <small>
                                {job.models[r]} ·{" "}
                                {job.answers[i]
                                  ? "완료"
                                  : job.state === "진행 중" &&
                                      job.role === r &&
                                      i === job.answers.length
                                    ? "작업 중"
                                    : job.state === "진행 중"
                                      ? "대기"
                                      : "중단"}
                              </small>
                              {job.answers[i] &&
                                (r === 2 && job.mode === "수정안" ? (
                                  <details>
                                    <summary>수정안 원문</summary>
                                    <pre>{job.answers[i].text}</pre>
                                  </details>
                                ) : (
                                  <Answer text={job.answers[i].text} />
                                ))}
                            </div>
                          ),
                        )}
                      </div>
                      {!job.route.length && (
                        <p>작업이 시작되면 직원별 기록이 표시됩니다.</p>
                      )}
                    </>
                  )}
                  {view === "changes" &&
                    job.autopilot &&
                    job.diffs?.length > 0 && (
                      <Artifact key={job.id} job={job} api={api} />
                    )}
                  {view === "changes" && (
                    <>
                      {" "}
                      {!job.artifact &&
                        job.project &&
                        job.diffs?.length > 0 && (
                          <div className="ws">
                            <Preview
                              key={job.id + job.state}
                              api={api}
                              project={job.project}
                              job={job}
                            />
                          </div>
                        )}
                      <div className="card">
                        {job.files.length > 0 && (
                          <p>참조 파일 · {job.files.join(", ")}</p>
                        )}
                        {job.retry && <p>수정안 재시도 · {job.retry}</p>}
                        {job.checks?.map((check) => (
                          <p key={check}>{check}</p>
                        ))}
                        {job.notice && <p>{job.notice}</p>}
                        {job.warnings?.map((w,i)=><p key={i} role="alert">{w}</p>)}
                        {job.error && <p className="red">{job.error}</p>}
                        {job.diffs?.map((d) => (
                          <details open key={d.file}>
                            <summary>{d.file}</summary>
                            <pre>
                              {d.lines.map((line, i) => (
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
                        {job.state === "검토 대기" && !job.approved && (
                          <p>
                            이전 버전의 수정안입니다. 다시 요청해 총괄 검토를
                            받으세요.
                          </p>
                        )}
                        {job.state === "검토 대기" && job.approved && (
                          <button
                            className="solid"
                            disabled={busy}
                            onClick={() => change("apply")}
                          >
                            <Check />
                            전체 승인 및 저장
                          </button>
                        )}
                        {job.state === "적용 완료" && (
                          <button
                            className="solid"
                            disabled={busy}
                            onClick={() => change("undo")}
                          >
                            <RotateCcw />
                            변경 되돌리기
                          </button>
                        )}
                      </div>
                      {!job.diffs?.length && (
                        <p>이 작업에 생성된 파일 변경안이 없습니다.</p>
                      )}
                    </>
                  )}
                  <JobTools
                    view={view}
                    key={"tools-" + job.id}
                    j={job}
                    jobs={jobs}
                    api={api}
                    onCancel={async () => {
                      try {
                        setJob(await api("/cancel/" + job.id, {}));
                        setJobs(await api("/jobs"));
                      } catch (e) {
                        fail(e.message);
                      }
                    }}
                    resume={() => {
                      type("");
                      setMode("질문");
                      setLaunch(
                        job.autopilot
                          ? job.localOnly
                            ? "local"
                            : "auto"
                          : "chat",
                      );
                      reuse(job);
                      newJob(job.project);
                      pick([]);
                      configure({ ...fresh, parent: job.id });
                    }}
                  />
                  {view === "main" && !activeJob && (
                    <Follow
                      key={"follow-" + job.id}
                      j={job}
                      api={api}
                      open={open}
                      local={local}
                    />
                  )}
                </>
              )}
            </>
          )}
          {page === 3 && (
            <>
              <p>
                민규·하루·루미·테오는 Gemma, 소라·준은 Qwen4를 기본으로
                사용합니다. 직원별 변경은 다음 업무부터 적용됩니다.
              </p>
              {picker4}
              {!local && codexPicker}
              <div className="card">{studio.staff.map((s, i) => staff(i))}</div>
              <SkillList
                {...{ studio, disabledSkills, disable, thinking, setThinking }}
              />
              <TeamEditor api={api} items={profiles} set={saveProfiles} />
            </>
          )}
          {page === 4 && (
            <div className="card">
              <button
                onClick={async () =>
                  alert(
                    window.Notification
                      ? await Notification.requestPermission()
                      : "브라우저 알림 미지원",
                  )
                }
              >
                작업 완료 브라우저 알림 켜기
              </button>
              <Usage jobs={jobs} studio={studio} />
              <h2>화면 테마</h2>
              <div className="tabs themes">
                {[
                  ["system", "시스템 설정"],
                  ["light", "라이트"],
                  ["dark", "다크"],
                ].map(([value, label]) => (
                  <button
                    key={value}
                    aria-pressed={theme === value}
                    className={theme === value ? "on" : ""}
                    onClick={() => setTheme(value)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <hr />
              <h2>총괄 민규 · 다음 작업</h2>
              {picker4}
              {!local && codexPicker}
              <hr />
              <h2>로컬 대화 모델</h2>
              <p>
                일반 대화와 자동 모드의 질문 답변 ·{" "}
                {studio.chatModel || "기본 로컬 모델 사용"}
              </p>
              <details>
                <summary>RTX A6000에서 측정한 한국어 추론과 응답 시간</summary>
                <div style={{ overflowX: "auto" }}>
                  <table
                    style={{
                      width: "100%",
                      textAlign: "left",
                      whiteSpace: "nowrap",
                      borderSpacing: "10px",
                    }}
                  >
                    <thead>
                      <tr>
                        <th>모델</th>
                        <th>정답 먼저</th>
                        <th>검증 먼저</th>
                        <th>후속 대화</th>
                        <th>첫 응답</th>
                        <th>64토큰</th>
                      </tr>
                    </thead>
                    <tbody>
                      {measured.map((r) => (
                        <tr key={r.model}>
                          <td>{r.model}</td>
                          <td>{r.direct}/12</td>
                          <td>
                            {r.checked}/12{" "}
                            {r.cutoff > 0 && (
                              <small>길이 초과 {r.cutoff}건</small>
                            )}
                          </td>
                          <td>{r.followup}/4</td>
                          <td>{r.first.toFixed(2)}초</td>
                          <td>{r.elapsed.toFixed(2)}초</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <small>
                  후속 대화는 별도 4문제에서 답의 의미를 평가했습니다. 추론은
                  자체 문제 12개 · 지정된 줄의 정답 형식과 응답 완료 여부를
                  채점했습니다. 시간은 모델 준비 후 같은 요청을 3회 측정한
                  중앙값입니다. 실제 대기 시간은 작업량에 따라 달라집니다.
                </small>
              </details>
              <hr />
              <h2>모델 연결</h2>
              <p>
                Codex ·{" "}
                {local
                  ? "로컬 모드에서 확인 생략"
                  : studio.codex
                    ? "로그인됨"
                    : "터미널에서 codex login 필요"}{" "}
                · 업무 배정 및 최종 검토
              </p>
              <p>
                Qwen4 35B-A3B · 127.0.0.1:11442 ·{" "}
                {studio.qwenReady ? "연결됨" : "준비 중 또는 연결 끊김"}
              </p>
              <p>Ollama · 127.0.0.1:11434</p>
              {studio.models
                .filter((m) => m !== studio.qwen4)
                .map((m) => (
                  <p key={m}>✓ {m}</p>
                ))}
              <button className="solid" onClick={refresh}>
                연결 다시 확인
              </button>
              <hr />
              <h2>저장 및 개인정보</h2>
              <p>
                작업 기록과 백업은 이 PC의 mingyu-ai-studio/database에
                보관됩니다. 하이브리드 작업에서는 요청, 코드 발췌와 직원 답변을
                Codex에 전송합니다. 로컬 전용 요청은 이 PC의 모델에서
                처리합니다. 모델 선택은 브라우저에 저장됩니다. 수정안은
                기본적으로 승인 후 적용합니다.
              </p>
              <button
                className="back"
                onClick={() => {
                  studio.staff.forEach((_, i) =>
                    localStorage.removeItem("studio.q4.staff." + i),
                  );
                  setModels(studio.staff.map((s) => s[2]));
                }}
              >
                직원 모델 기본값 복원
              </button>
            </div>
          )}
        </article>
      </main>
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
