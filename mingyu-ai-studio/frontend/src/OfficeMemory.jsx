import React, {useEffect, useState} from "react";

export default function OfficeMemory({api, project, local, parent, used, remember, toggle}) {
  const [open, show] = useState(false);
  const [notes, update] = useState(null);
  const [error, fail] = useState("");
  const [busy, wait] = useState(false);
  const [filter, search] = useState("");
  const query = new URLSearchParams({project, local, parent}).toString();
  useEffect(()=>{
    if (!open) return;
    let closed = false;
    update(null);
    fail("");
    api("/office/memory?"+query)
      .then(rows=>{ if (!closed) update(rows); })
      .catch(e=>{ if (!closed) fail(e.message); });
    return ()=>{ closed = true; };
  },[api, query, open]);
  async function forget(id) {
    wait(true);
    fail("");
    try {
      await api("/office/memory/"+encodeURIComponent(id)+"/forget", {});
      update(rows=>rows?.filter(n=>n.id!==id));
    } catch(e) { fail(e.message); }
    finally { wait(false); }
  }
  const visible = notes?.filter(n=>n.text.toLowerCase().includes(filter.trim().toLowerCase()));
  return <div className="memory10">
    <div className="to10">
      <label><input type="checkbox" checked={remember} onChange={e=>toggle(e.target.checked)}/> 장기 기억 사용</label>
      <button aria-expanded={open} onClick={()=>show(!open)}>{open?"기억 닫기":"기억 관리"}</button>
      {used.length>0 && <small>현재 답변에 선택한 기억 {used.length}건</small>}
    </div>
    {open && <div className="notes10">
      <b>{project || "현재 대화"} · {local?"로컬 전용":"일반 모드"}</b>
      <p>켜면 다음 요청에 관련 요약을 최대 4개 참고하고 완료 후 요약을 저장합니다. 꺼도 최근 대화 4회는 이어집니다.
        {!local && " 일반 모드에서는 Codex에도 요약이 전달될 수 있습니다."}</p>
      <p>기억 삭제는 요약만 지웁니다. 원래 대화와 업무 기록은 남습니다.</p>
      {error && <p role="alert">{error}</p>}
      {notes && <input type="search" aria-label="기억 검색" placeholder="기억 검색" value={filter} onChange={e=>search(e.target.value)}/>}
      {!notes && !error && <p>기억을 불러오는 중…</p>}
      {visible?.length===0 && <p>{filter?"검색 결과가 없습니다.":"저장된 기억이 없습니다."}</p>}
      <div className="memoryRows10">{visible?.map(n=><article key={n.id}>
        <small>{new Date(n.time*1000).toLocaleString("ko-KR")}{used.includes(n.id)?" · 현재 답변에 선택됨":""}</small>
        <p>{n.text}</p>
        <button disabled={busy} onClick={()=>forget(n.id)}>기억 삭제</button>
      </article>)}</div>
    </div>}
  </div>;
}
