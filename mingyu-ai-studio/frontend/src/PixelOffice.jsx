import React, { useEffect, useState, useRef } from "react";
import { scene, palette } from "../../office/room";
import "./pixel.css";

const stages = ["기획", "조사", "백엔드", "UI/UX", "검토", "총괄","프론트엔드","QA","AI"];
const verbs = [
  "요구사항을 정리하고 있어요",
  "관련 자료를 분석하고 있어요",
  "수정안을 작성하고 있어요",
  "화면 구성을 설계하고 있어요",
  "결과를 검토하고 있어요",
  "요청을 분석하고 있어요","화면을 구현하고 있어요","테스트를 작성하고 있어요","추론 환경을 점검하고 있어요",
];
const finish = {
  일시정지: ["wait", "일시정지", "이어서 실행하면 완료된 파일을 유지합니다."],
  완료: ["done", "답변 완료", "답변이 준비됐어요. 파일 변경은 없어요."],
  "적용 완료": ["done", "저장 완료", "검토를 통과한 변경을 저장했어요."],
  "복원 완료": ["done", "복원 완료", "파일을 이전 상태로 되돌렸어요."],
  "검토 대기": [
    "wait",
    "승인 대기",
    "수정안이 준비됐어요. 확인하고 저장해 주세요.",
  ],
  보류: ["warn", "보류 · 미저장", "검토에서 보류됐어요. 원본을 유지했어요."],
  오류: ["warn", "작업 실패", "실행 기록에서 오류를 확인하세요."],
  중단: ["warn", "중단", "작업이 끝나기 전에 중단됐어요."],
  취소: ["warn", "취소", "작업을 취소했어요."],
  "취소 중": ["wait", "취소 중", "실행을 중지하고 있어요."],
  대기: ["wait", "대기", "대기열에 등록됐어요."],
};
function excerpt(a) {
  if (!a) return "";
  if (a.role === 2) {
    try {
      const edits = JSON.parse(a.text.replace(/^```(?:json)?|\s*```$/g, ""));
      if (Array.isArray(edits))
        return (
          "수정 제안 · " + [...new Set(edits.map((e) => e.file))].join(", ")
        );
    } catch {}
  }
  const lines = a.text
    .split("\n")
    .map((line) => line.trim())
    .filter(
      (line) =>
        line && !/^([#>]|---|\x60\x60\x60|\[승인\]$|\[보류\]$)/.test(line),
    );
  const phrase = lines.find((line) => !line.includes("|") && line.length > 10);
  const row = lines.find(
    (line) =>
      line.startsWith("|") &&
      !/^[\s|:-]+$/.test(line) &&
      !/(항목|구분|설명|내용)\s*\|/.test(line),
  );
  const value = phrase || row || lines[0] || a.text;
  return value
    .replace(/^[-+]\s+/, "")
    .replace(/[#*\x60]/g, "")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/^\||\|$/g, "")
    .replace(/\s*\|\s*/g, " · ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 170);
}

function Room({
  active,
  focus,
  inspect,
  night,
  finished,
  ending,
  paused,
  step,
  meeting,
  onObject,
}) {
  const ref = useRef(),
    previous = useRef(null);
  useEffect(() => {
    const from = previous.current;
    previous.current = active;
    return scene(ref.current, active, focus, night, {
      from,
      meeting,
      finished: finished.split(",").filter(Boolean).map(Number),
      ending,
      paused,
    });
  }, [active, focus, night, finished, ending, paused, step, meeting]);
  return (
    <canvas
      ref={ref}
      width="540"
      height="142"
      aria-label="AI 직원 아홉 명의 픽셀 사무실"
      onClick={(e) => {
        const box = e.currentTarget.getBoundingClientRect();
        const x = ((e.clientX - box.left) * 540) / box.width,
          y = ((e.clientY - box.top) * 142) / box.height;
        if (onObject && x >= 170 && x <= 202 && y >= 31 && y <= 61)
          return onObject("board");
        if (onObject && y > 87 && y < 108 && Math.abs((x % 60) - 30) < 20)
          return onObject("preview");
        if (onObject && y >= 108 && y < 122 && x % 60 > 44)
          return onObject("files");
        if (meeting)
          return inspect(Math.max(0, Math.min(8, Math.round((x - 90) / 45))));
        inspect(
          Math.max(
            0,
            Math.min(
              8,
              Math.round(
                (((e.clientX - box.left) * 540) / box.width - 30) / 60,
              ),
            ),
          ),
        );
      }}
    />
  );
}

export default function PixelOffice({
  job: j,
  staff,
  night,
  profile,
  open,
  profiles = [],
  compact = false,
  onTalk,
  onObject,
}) {
  const [cursor, seek] = useState(null),
    [playing, play] = useState(false),
    [focus, select] = useState(null);
  const [paused, pause] = useState(
    () => matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const answers = j?.answers || [];
  const route = j?.route || [];
  const live = j?.state === "진행 중";
  const available = answers.length;
  const replay = cursor != null && !live && cursor < available;
  const shown = replay ? cursor : available;
  const current = replay
    ? answers[cursor]?.role
    : live
      ? j.role
      : available === route.length
        ? answers.at(-1)?.role
        : (route[available] ?? answers.at(-1)?.role ?? 5);
  const [ending, label, note] = (!replay && finish[j?.state]) || [
    null,
    replay ? "기록 재생" : live ? "진행 중" : "대기 중",
    "새로운 작업을 기다리고 있어요.",
  ];
  const name = (i) =>
    profiles.find((p) => p.role === i)?.name || staff[i]?.[0] || stages[i];
  const who = replay
    ? answers[cursor]?.name || name(current)
    : live
      ? j.activeName || name(current)
      : null;
  const phase = (r, i) =>
    r === 5
      ? i
        ? "최종 검토"
        : route.length === 1 && !live
          ? "답변"
          : "요청 분석"
      : stages[r];
  const completion =
    j?.state === "적용 완료" && j.diffs?.length
      ? j.diffs.length + "개 파일을 저장했어요."
      : note;
  const details = replay
    ? excerpt(answers[cursor])
    : live
      ? j.events?.at(-1)?.message?.includes("검사")
        ? j.events.at(-1).message
        : current === 5 && available
          ? "팀의 의견을 모아 최종 검토하고 있어요"
          : current === 2 && j.retry
            ? "수정안을 다시 작성하고 있어요"
            : j.direct >= 0
              ? "질문에 답하고 있어요"
              : verbs[current] || "작업을 준비하고 있어요"
      : completion;
  const kicker = replay
    ? "기록 " + (cursor + 1) + " / " + available
    : live
      ? "진행 중"
      : label;
  const inspect = (i) => {
    select(focus === i ? null : i);
    onTalk?.(i);
  };
  const meeting = live && j.meeting && !j.meetingEnded;
  const nodes = useRef();
  useEffect(() => {
    if (!playing || !replay) return;
    const timer = setTimeout(() => {
      if (cursor + 1 >= available) {
        play(false);
        seek(null);
      } else seek(cursor + 1);
    }, 2600);
    return () => clearTimeout(timer);
  }, [playing, cursor, replay, available]);
  useEffect(() => {
    const wrap = nodes.current;
    const node = wrap?.children[Math.min(shown, route.length - 1)];
    if (node)
      wrap.scrollLeft =
        node.offsetLeft - wrap.clientWidth / 2 + node.offsetWidth / 2;
  }, [shown, route.length]);
  const toggle = () => {
    if (playing) {
      play(false);
      return;
    }
    if (!replay) seek(0);
    play(true);
  };
  const flag = replay ? "replay" : ending || "live";
  return (
    <section
      className={"pixelOffice" + (compact ? " mini" : "")}
      data-flag={flag}
    >
      <div className="gameBar">
        <strong>
          <i className="gameGem" />
          픽셀 오피스
        </strong>
        <span>{kicker}</span>
        {onObject && (
          <>
            <button onClick={() => onObject("board")}>게시판</button>
            <button onClick={() => onObject("files")}>서류함</button>
          </>
        )}
        <button
          className="motionKey"
          onClick={() => {
            pause(!paused);
            play(false);
          }}
          aria-pressed={paused}
          title="캐릭터 애니메이션"
        >
          {paused ? "움직임 켜기" : "움직임 끄기"}
        </button>
      </div>
      <div style={{ position: "relative" }}>
        {(live || ending) && current != null && (
          <span
            className={
              "bubble5 " +
              (ending === "warn" ? "warn7" : ending === "done" ? "ok7" : "")
            }
            style={{
              left:
                Math.min(
                  82,
                  Math.max(
                    18,
                    (meeting ? 90 + 45 * current : 30 + 60 * current) / 5.4,
                  ),
                ) + "%",
            }}
          >
            {ending
              ? (ending === "warn" ? "❗ " : ending === "done" ? "✓ " : "📄 ") +
                label
              : j.phase?.startsWith("작성")
                ? j.phase
                : j.events?.at(-1)?.message || details}
          </span>
        )}
        <Room
          {...{ night, inspect, focus, ending, paused, meeting, onObject }}
          active={current}
          finished={answers
            .slice(0, shown)
            .map((a) => a.role)
            .join(",")}
          step={shown}
        />
      </div>
      <div className="crew">
        {staff.map(([n, role], i) => (
          <button
            key={i}
            aria-pressed={focus === i}
            aria-label={name(i) + " " + role}
            className={current === i ? "atDesk" : ""}
            style={{ "--badge": palette[i] }}
            onClick={() => inspect(i)}
          >
            {name(i)}
          </button>
        ))}
      </div>
      {!onTalk && focus !== null && (
        <div className="deskInfo">{profile(focus)}</div>
      )}
      <div className="gameInfo">
        <div className="speech">
          <div
            className="pixelIcon"
            style={{ "--face": palette[current] || "#ffcd62" }}
            aria-hidden="true"
          />
          <div>
            <strong>
              {who
                ? who + " · " + phase(current, shown)
                : j?.project || "AI 팀"}
            </strong>
            <p aria-live="polite" title={details}>
              {details}
            </p>
          </div>
        </div>
        {route.length > 0 && (
          <>
            <div className="trackMeta">
              <b>
                {replay ? "재생 위치" : "응답 완료"}{" "}
                {replay ? cursor + 1 : available} / {route.length}
              </b>
              <div className="lifeBar" aria-hidden="true">
                {route.map((r, i) => (
                  <i
                    key={i}
                    className={
                      i < shown
                        ? "lit"
                        : i === shown && (live || replay)
                          ? "now"
                          : ""
                    }
                  />
                ))}
              </div>
            </div>
            <div className="gamePath" ref={nodes}>
              {route.map((r, i) => (
                <button
                  key={i}
                  disabled={live || i >= available}
                  aria-pressed={(live || replay) && shown === i}
                  className={i < shown ? "passed" : ""}
                  onClick={() => {
                    play(false);
                    seek(i);
                  }}
                >
                  <small>{String(i + 1).padStart(2, "0")}</small>
                  {answers[i]?.label?.split(" · ")[0] || phase(r, i)}
                </button>
              ))}
            </div>
          </>
        )}
        {j && (
          <div className="gameKeys">
            {!live && available > 0 && (
              <button className="playGame" onClick={toggle}>
                {playing
                  ? "Ⅱ 일시 정지"
                  : replay
                    ? "▶ 이어 재생"
                    : "▶ 기록 재생"}
              </button>
            )}
            {replay && (
              <button
                onClick={() => {
                  play(false);
                  seek(null);
                }}
              >
                재생 종료
              </button>
            )}
            {open && (
              <button onClick={() => open(j.id)}>
                {live ? "진행 상황" : "결과 보기"} ›
              </button>
            )}
            {!open && !replay && (
              <small>
                {j.diffs?.length ? j.diffs.length + "개 파일 · " : ""}
                {label}
              </small>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
