import React, {useEffect, useState} from "react";

export default function LiveMetrics({api,members}) {
  const [data, update] = useState();
  useEffect(()=>{
    let closed=false, timer;
    async function refresh(){
      if (!document.hidden) {
        try {
          const snapshot=await api("/office/metrics");
          if(!closed) update(snapshot);
        } catch { if(!closed) update(null); }
      }
      if(!closed) timer=setTimeout(refresh,1800);
    }
    refresh();
    return ()=>{closed=true; clearTimeout(timer)};
  },[api]);
  if(!data) return <p role="status">{data===null?"측정 서버에 연결할 수 없습니다. 다시 시도 중…":"GPU 상태를 확인하고 있습니다…"}</p>;
  return <>
    {data.gpus.length===0 && <p>GPU 측정 불가 · NVIDIA 드라이버를 확인하세요.</p>}
    {data.gpus.map((gpu,i)=><section key={i} className="device12">
      <b>{gpu.name}</b>
      <label>GPU 사용률 {gpu.load}%<progress max={100} value={gpu.load}/></label>
      <label>VRAM {(gpu.used/1024).toFixed(1)} / {(gpu.total/1024).toFixed(1)} GiB<progress max={gpu.total} value={gpu.used}/></label>
    </section>)}
    <h3>로컬 토큰 · 직원별 최근 호출</h3>
    <div className="staffGrid">{members.filter(m=>m.kind==="local").map(m=>{
      const sum=data.totals?.[m.id];
      const row=data.calls[m.id];
      if(!row) return <div key={m.id}>{m.name} · 서버 시작 이후 호출 없음</div>;
      const total=(row.prompt??0)+(row.tokens??0);
      return <div key={m.id}>
        <b>{m.name} · {row.state}</b>
        <p>{row.model} · {new Date(row.started*1000).toLocaleTimeString("ko-KR")}</p>
        <p>{row.phase} · 입력 {row.prompt??"—"} / 출력 {row.tokens??"—"} 토큰</p>
        {sum && <p>서버 시작 후 누적 · {sum.tokens.toLocaleString()} 토큰 · {sum.seconds.toFixed(1)}초
          <br/>호출 {sum.calls}회 · 출력 한도 재시도 {sum.retries}회</p>}
        {row.context && <label>컨텍스트 {total.toLocaleString()} / {row.context.toLocaleString()}
          <progress value={total} max={row.context}/></label>}
        <small>{row.limit!=null && "출력 예산 "+row.limit+" 토큰 "} {row.rate>0 && "· 초당 "+row.rate.toFixed(1)+" 토큰"}</small>
      </div>
    })}</div>
    <h3>직원별 배정 현황</h3>
  </>;
}
