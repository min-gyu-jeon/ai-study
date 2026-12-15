import React, { useEffect, useState } from "react";
import {
  Activity,
  CalendarClock,
  FileCheck2,
  AlertCircle,
  CheckCircle2,
  ChevronRight,
  ClipboardList,
} from "lucide-react";

const filters = [
  ["전체", ClipboardList, []],
  ["진행 중", Activity, ["진행 중", "취소 중"]],
  ["대기·예약", CalendarClock, ["대기"]],
  ["승인 대기", FileCheck2, ["검토 대기"]],
  ["조치 필요", AlertCircle, ["보류", "오류", "중단","일시정지"]],
  ["저장 완료", CheckCircle2, ["적용 완료"]],
];
export function matches(j, i) {
  return !i || filters[i][2].includes(j.state);
}
export function Filters({ jobs, filter, choose }) {
  return (
    <div className="statusFilters" aria-label="작업 상태별 보기">
      {filters.map(([label, Icon], i) => {
        const n = jobs.filter((j) => matches(j, i)).length;
        return (
          <button
            key={i}
            data-flag={
              i === 4 && n > 0 ? "alert" : i === 3 && n > 0 ? "review" : ""
            }
            aria-pressed={filter === i}
            onClick={() => choose(i)}
          >
            <Icon />
            {label}
            <b>{n}</b>
          </button>
        );
      })}
    </div>
  );
}
export function homeTarget(jobs) {
  return (
    jobs.find((j) => matches(j, 1)) ||
    jobs.find((j) => matches(j, 3)) ||
    jobs[0]
  );
}
function compact(value) {
  return (
    (value || "")
      .split("\n")
      .map((line) => line.replace(/[*_`]/g, "").trim())
      .find((s) => s && !s.startsWith("#") && !/^\[(보류|승인)\]$/.test(s)) ||
    ""
  );
}
export function useLatestJob(j, api) {
  const live = j?.state === "진행 중";
  const [detail, set] = useState(null);
  const id = j?.id,
    state = j?.state;
  useEffect(() => {
    if (!id) return;
    let dead = false,
      t;
    async function poll() {
      try {
        const info = await api("/jobs/" + id);
        if (!dead) set(info);
      } catch {
        if (!dead) set(null);
      }
      if (!dead && live) t = setTimeout(poll, 1500);
    }
    poll();
    return () => {
      dead = true;
      clearTimeout(t);
    };
  }, [id, state, live, api]);
  return j && detail?.id === id && detail.state === state ? detail : j;
}
export function Result({ j, staff, open, edit, changes }) {
  const data = j,
    live = j.state === "진행 중";
  const [now, tick] = useState(Date.now);
  useEffect(() => {
    if (!live) return;
    const t = setInterval(() => tick(Date.now()), 1000);
    return () => clearInterval(t);
  }, [live]);
  const n = data.diffs?.length || 0;
  const current = data.answers?.length || 0;
  const stage = data.route || [];
  const person = data.activeName || staff[data.role]?.[0] || "담당자";
  const phase =
    data.role === 5
      ? current
        ? "최종 검토"
        : "요청 분석"
      : staff[data.role]?.[1];
  const seconds = Math.max(0, Math.floor(now / 1000 - (j.started || j.time)));
  const elapsed =
    seconds > 59
      ? Math.floor(seconds / 60) + "분 " + (seconds % 60) + "초"
      : seconds + "초";
  const review = j.state === "검토 대기";
  const failed = matches(j, 4) || (review && data.approved === false);
  const label =
    {
      보류: "보류 · 저장 안 됨",
      오류: "작업 실패",
      중단: "작업 중단",
      "검토 대기": "승인 대기 · 미저장",
      "적용 완료": "파일 저장 완료",
      완료: j.mode === "질문" ? "답변 완료" : j.mode + " 완료",
      취소: "취소됨",
      "복원 완료": "원본 복원 완료",
    }[j.state] || j.state;
  const tone = failed
    ? "warn"
    : live || j.state === "대기" || j.state === "취소 중"
      ? "live"
      : review
        ? "review"
        : "done";
  const Icon = failed
    ? AlertCircle
    : live
      ? Activity
      : review
        ? FileCheck2
        : j.state === "대기"
          ? CalendarClock
          : CheckCircle2;
  const reason = {
    보류:
      compact(data.final) ||
      data.notice ||
      "승인되지 않아 원본을 유지했습니다.",
    오류: data.error || "오류 기록을 확인한 후 다시 요청하세요.",
    중단: "작업이 중단됐습니다. 요청을 확인하고 다시 시도하세요.",
    "검토 대기":
      data.approved === false
        ? "이전 버전의 수정안입니다. 다시 요청하세요."
        : (n ? n + "개 파일의 " : "") +
          "변경 내용을 확인한 뒤 승인하면 저장됩니다.",
    "적용 완료":
      (n ? n + "개 파일 저장 · " : "") +
      (data.diffs?.map((d) => d.file).join(", ") ||
        "저장된 파일을 확인하세요."),
    "복원 완료": "저장 전 상태로 되돌렸습니다.",
    완료: open ? compact(data.final) || "파일 변경 없음" : "파일 변경 없음",
    "진행 중": data.events?.at(-1)?.message || "요청을 처리하고 있습니다.",
    대기: "시작 예정 · " + new Date(j.due * 1000).toLocaleString("ko-KR"),
    "취소 중": "실행 중인 작업을 중지하고 있습니다.",
    취소: "요청을 취소했습니다.",
  }[j.state];
  const action = open ? () => open(j.id) : failed ? edit : n ? changes : null;
  return (
    <div className="resultStrip" data-tone={tone}>
      <div className="resultCopy">
        <div className="statusMeta">
          <strong role="status">
            <Icon />
            {label}
          </strong>
          <span>
            {j.project || "일반"} · {j.mode}
          </span>
          <span>
            {live
              ? elapsed + " 경과"
              : new Date(j.time * 1000).toLocaleString("ko-KR", {
                  month: "numeric",
                  day: "numeric",
                  hour: "2-digit",
                  minute: "2-digit",
                })}
          </span>
        </div>
        {open && <h2 title={j.title}>{j.title}</h2>}
        {live && (
          <h3>
            {person} · {phase || "처리"}{" "}
            {current < stage.length && stage.length > 1
              ? "(" + (current + 1) + " / " + stage.length + "단계)"
              : ""}
          </h3>
        )}
        <p>{reason}</p>
        {live && (
          <div className="stepTrack">
            {stage.map((r, i) => (
              <span
                key={i}
                data-progress={
                  i < current ? "done" : i === current ? "active" : "waiting"
                }
              >
                {i < current ? "✓ " : ""}
                {r === 5
                  ? i
                    ? "최종 검토"
                    : "요청 분석"
                  : staff[r]?.[1] || "담당자"}
              </span>
            ))}
          </div>
        )}
      </div>
      {action && (
        <button className="resultAction" onClick={action}>
          {open
            ? failed
              ? "사유 및 결과 보기"
              : live
                ? "진행 상황 보기"
                : review
                  ? "수정안 검토"
                  : "결과 보기"
            : failed
              ? "요청 수정·재시도"
              : review
                ? "변경 검토·승인"
                : "변경 파일 보기"}
          <ChevronRight />
        </button>
      )}
    </div>
  );
}
