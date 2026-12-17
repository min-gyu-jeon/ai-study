import React, {useState} from "react";
import {ChevronRight, Search} from "lucide-react";
import "./missions.css";

export default function MissionList({api, missions, results, open, history}) {
  const [all, setAll] = useState([]);
  const [error, setError] = useState(false);
  React.useEffect(() => {
    let closed = false;
    api("/office/history").then(rows => { if (!closed) setAll(rows); })
      .catch(() => { if (!closed) setError(true); });
    return () => { closed = true; };
  }, [api]);
  const recent = new Set(missions.map(m => m.id));
  const combined = [...missions, ...all.filter(m => !recent.has(m.id))].sort((a,b) => b.time-a.time);
  const [query, search] = useState("");
  const [state, filter] = useState("");
  const source = combined.filter(m => !results || (!m.quick && (["승인 대기","반영 완료","되돌림"].includes(m.state) || (m.state==="오류" && m.check))));
  const rows = source.filter(m => (!state || state===m.state) &&
    [m.text,m.project,m.artifact,m.summary,...m.cards.flatMap(c=>c.files||[])].join(" ").toLowerCase().includes(query.trim().toLowerCase()));
  return <section className="missionList">
    <div className="bar"><h2>{results?"결과물":"업무 관리"} · {rows.length}</h2>
      <div className="spacer"/><button onClick={history}>이전 버전 작업 기록 <ChevronRight/></button></div>
    <div className="bar"><label><Search/><input aria-label="업무 검색" placeholder="지시, 프로젝트, 파일 검색" value={query} onChange={e=>search(e.target.value)}/></label>
      <select aria-label="업무 상태" value={state} onChange={e=>filter(e.target.value)}>
        <option value="">모든 상태</option>{[...new Set(source.map(m=>m.state))].map(s=><option key={s}>{s}</option>)}
      </select></div>
    {error && <p role="alert">전체 이력을 불러오지 못해 최근 업무만 표시합니다.</p>}
    {rows.map(m=>{
      const done=m.cards.filter(c=>c.state==="완료").length;
      return <button className="missionRow" key={m.id} onClick={()=>open(m.id)}>
        <span><small>{m.archived?"보관함 · ":""}{m.project||m.artifact||(m.quick?"질문":"새 프로젝트")} · {new Date(m.time*1000).toLocaleDateString("ko-KR")}</small>
          <b>{m.text}</b></span>
        <span>{results ? (m.review?.verdict==="수정 필요" ? "수정 필요" : m.check ? (m.check.ok?"검사 통과":"검사 실패"):"검사 기록 없음") : m.cards.length>0 && <>
          <progress max={m.cards.length} value={done}/> {done}/{m.cards.length}</>}</span>
        <strong data-wait={m.state==="승인 대기"}>{m.state}</strong><ChevronRight/>
      </button>
    })}
    {!rows.length && <p>{source.length?"조건에 맞는 업무가 없습니다.":results?"승인을 기다리거나 반영한 결과가 여기에 표시됩니다.":"팀 오피스에서 첫 업무를 시작하세요."}</p>}
  </section>
}
