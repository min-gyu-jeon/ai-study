import React, {useEffect, useLayoutEffect, useRef, useState} from "react";
import {Answer} from "./Workspace";

function Exchange({message, members, state, draft}) {
  const stamp = new Date(message.time*1000);
  const name = members.find(m => m.id === message.reporter)?.name || "팀원";
  return <article className="exchange10">
    <div className="question10">
      <small>나 · <time dateTime={stamp.toISOString()}>{stamp.toLocaleString("ko-KR", {
        month:"short", day:"numeric", hour:"2-digit", minute:"2-digit"
      })}</time></small>
      <div>{message.question}</div>
    </div>
    <div className="answer10">
      <small>{name}</small>
      {message.answer ? <Answer text={message.answer}/> :
        draft ? <div className="draft10" aria-live="off">{draft}</div> :
        <p role="status">{["오류","취소"].includes(state) ? "답변이 중단되었습니다." : "답변 작성 중…"}</p>}
    </div>
  </article>;
}

export default function OfficeConversation({mission, members, api}) {
  const [live, setLive] = useState(null);
  const pending = !mission.report && ["진행","보고 중"].includes(mission.state);
  const streaming = pending && (mission.cards[0]?.owner || mission.cards[0]?.who) !== "codex";
  useEffect(() => {
    if (!streaming || window.__studioPreview) return;
    const source = api.stream("/office/missions/"+mission.id+"/stream");
    source.onmessage = ({data}) => {
      const next = JSON.parse(data);
      setLive(next);
      if (next.done) source.close();
    };
    return () => { source.onmessage = null; source.close(); };
  }, [api, mission.id, streaming]);
  const draft = streaming ? live?.text : "";
  const [history, setHistory] = useState({messages:[], older:false});
  const [cursor, setCursor] = useState(mission.parent ? mission.id : "");
  const [failed, setFailed] = useState(false);
  const viewport = useRef(null);
  const latest = useRef(null);
  const anchor = useRef(null);
  const follow = useRef(true);

  useEffect(() => {
    if (!cursor || failed) return;
    let closed = false;
    api("/office/missions/"+cursor+"/conversation").then(page => {
      if (closed) return;
      const first = viewport.current.querySelector("article");
      if (cursor !== mission.id && first) {
        anchor.current = {first, top:first.getBoundingClientRect().top};
      }
      setHistory(old => ({older:page.older, messages:[...page.messages,...old.messages]}));
      setCursor("");
    }).catch(() => { if (!closed) setFailed(true); });
    return () => { closed = true; };
  }, [api, cursor, failed, mission.id]);

  useLayoutEffect(() => {
    const box = viewport.current;
    if (anchor.current) {
      const {first, top} = anchor.current;
      box.scrollTop += first.getBoundingClientRect().top - top;
      anchor.current = null;
    } else if (follow.current) {
      box.scrollTop = draft || mission.report ? box.scrollHeight : latest.current.offsetTop;
    }
  }, [history, mission.report, draft]);

  const current = {question:mission.text, answer:mission.report, time:mission.time,
    reporter:mission.reporter || (streaming && live?.member) || mission.cards[0]?.owner || mission.cards[0]?.who};
  return <div className="thread10" aria-label="대화 내역" role="region" tabIndex={0} ref={viewport}
    onScroll={e => {
      const node = e.currentTarget;
      follow.current = node.scrollTop + node.clientHeight >= node.scrollHeight - 48;
    }}>
    {failed ? <button onClick={()=>setFailed(false)}>이전 대화 다시 불러오기</button> :
      cursor ? <small role="status">이전 대화 불러오는 중…</small> :
      history.older && <button onClick={() => setCursor(history.messages[0].id)}>이전 대화 더 보기</button>}
    {history.messages.map(m => <Exchange key={m.id} message={m} members={members}/>)}
    <div ref={latest}><Exchange message={current} members={members} state={mission.state} draft={draft}/></div>
  </div>;
}
