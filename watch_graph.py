"""학습 그래프를 브라우저에서 실시간으로 본다. results.csv와 학습 로그를 읽는다.

python3 watch_graph.py [실행 이름] [비교할 실행 이름] [--port 8008]
"""
import argparse
import csv
import json
import math
import re
import time
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RUNS = Path(__file__).resolve().parent / "runs"
PORT = 8008
PAGE = """<!doctype html><html lang="ko"><meta charset="utf-8"><title>학습 그래프</title>
<meta name="viewport" content="width=device-width"><style>
body{font:15px system-ui,sans-serif;margin:24px;background:#fff;color:#1c2430}
h1{font-size:20px;margin:0 0 4px}#state{color:#566;margin-bottom:16px}
#charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(340px,100%),1fr));gap:20px}
#metrics{overflow:auto;margin-bottom:24px}table{width:100%;border-collapse:collapse;white-space:nowrap;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:8px 12px;border-bottom:1px solid #e4e8ee}th:first-child{text-align:left}
thead{background:#f1f5f9}tbody tr:first-child{color:#0b62c4;font-weight:600}
h2{font-size:15px;margin:0 0 4px}svg{width:100%;height:auto}text{font-size:11px;fill:#566}
.now{color:#0b62c4;font-weight:600}.old{color:#8a5a00}</style>
<h1>학습 그래프</h1><div id="state">불러오는 중</div><p id="progress"></p><div id="metrics"></div><div id="charts"></div><script>
const charts=[["mAP50 (높을수록 좋음)","metrics/mAP50(B)"],["mAP50-95 (높을수록 좋음)","metrics/mAP50-95(B)"],
["정밀도 (높을수록 좋음)","metrics/precision(B)"],["재현율 (높을수록 좋음)","metrics/recall(B)"],
["학습 박스 손실 (낮을수록 좋음)","train/box_loss"],["검증 박스 손실 (낮을수록 좋음)","val/box_loss"],
["학습 분류 손실 (낮을수록 좋음)","train/cls_loss"],["검증 분류 손실 (낮을수록 좋음)","val/cls_loss"]];
const W=400,H=220,L=44,B=24,T=8;
function chart([title,key],runs,total){
 const all=runs.flatMap(r=>r.rows.map(x=>x[key])).filter(Number.isFinite);
 if(!all.length)return "";
 let lo=Math.min(...all),hi=Math.max(...all);const pad=(hi-lo)*.08||.01;lo-=pad;hi+=pad;
 const X=e=>L+(e-1)/Math.max(total-1,1)*(W-L-8),Y=v=>T+(hi-v)/(hi-lo)*(H-T-B);
 let s="";
 for(let i=0;i<5;i++){const v=lo+(hi-lo)*i/4;s+=`<line x1="${L}" x2="${W-8}" y1="${Y(v)}" y2="${Y(v)}" stroke="#e4e8ee"/><text x="${L-6}" y="${Y(v)+4}" text-anchor="end">${v.toFixed(2)}</text>`}
 for(const e of new Set([1,Math.round(total/2),total]))s+=`<text x="${X(e)}" y="${H-6}" text-anchor="middle">${e}</text>`;
 let value="";
 runs.slice().reverse().forEach(r=>{const now=r===runs[0],p=r.rows.filter(x=>Number.isFinite(x[key]));if(!p.length)return;
  s+=`<polyline fill="none" stroke="${now?"#0b62c4":"#d9a441"}" stroke-width="${now?2.5:1.5}" ${now?"":'stroke-dasharray="5 3"'} points="${p.map(x=>X(x.epoch)+","+Y(x[key])).join(" ")}"/>`;
  if(now){const z=p.at(-1);value=z[key].toFixed(3);s+=`<circle cx="${X(z.epoch)}" cy="${Y(z[key])}" r="4" fill="#0b62c4"/>`}});
 return `<div><h2>${title} <span class="now">${value}</span></h2><svg viewBox="0 0 ${W} ${H}">${s}</svg></div>`}
function summary(rows){
 if(!rows.length)return "첫 에폭의 검증 결과를 기다리는 중입니다.";
 const keys=charts.slice(0,4).map(c=>c[1]);
 const best=rows.reduce((a,b)=>b[keys[1]]>a[keys[1]]?b:a);
 const line=(label,row)=>`<tr><th>${label} · ${row.epoch} 에폭</th>${keys.map(k=>`<td>${(row[k]*100).toFixed(2)}%</td>`).join("")}</tr>`;
 return `<table><thead><tr><th>검증 결과</th><th>mAP50</th><th>mAP50–95</th><th>정밀도</th><th>재현율</th></tr></thead>
 <tbody>${line("최근",rows.at(-1))}${line("최고 mAP50–95",best)}</tbody></table>`;
}
async function tick(){
 try{const d=await (await fetch("data",{cache:"no-store"})).json(),r=d.runs[0],n=r.rows.length?r.rows.at(-1).epoch:0;
  document.getElementById("state").innerHTML=`<span class="now">파란 선: ${r.name}</span> · ${n}/${d.total} 에폭`+(d.runs[1]?` · <span class="old">노란 점선: ${d.runs[1].name}</span>`:"")+` · 갱신 ${new Date().toLocaleTimeString("ko")}`;
  const p=r.progress;
  document.getElementById("progress").textContent=p && p.epoch>n
    ? `현재 ${p.epoch}에폭 · ${p.done}/${p.batches} 배치 (${Math.round(100*p.done/p.batches)}%) · GPU 메모리 ${p.memory} · 로그 ${p.updated}`
    : "";
  document.getElementById("metrics").innerHTML=summary(r.rows);
  const last=Math.max(1,...d.runs.map(run=>run.rows.at(-1)?.epoch||0));
  document.getElementById("charts").innerHTML=charts.map(c=>chart(c,d.runs,last)).join("")
 }catch(e){document.getElementById("state").textContent="연결이 끊겼습니다. watch_graph.py가 켜져 있는지 확인하세요."}}
tick();setInterval(tick,5000)</script></html>"""


def number(text):
    value = float(text)
    return value if math.isfinite(value) else None


def training_progress(name):
    path = RUNS.parent / f"{Path(name).name}-training.log"
    if not path.is_file():
        return None
    with path.open("rb") as log:
        log.seek(max(0, path.stat().st_size - 65536))
        tail = log.read().decode(errors="replace")
    for line in reversed(tail.splitlines()):
        match = re.search(r"(\d+)/\d+\s+([\d.]+G).*?\d+%.*?\s(\d+)/(\d+)(?:\s|$)", line)
        if match:
            epoch, memory, done, batches = match.groups()
            return {"epoch": int(epoch), "memory": memory, "done": int(done), "batches": int(batches),
                    "updated": time.strftime("%H:%M:%S", time.localtime(path.stat().st_mtime))}
    return None


def read_run(name):
    path = RUNS / name / "results.csv"
    rows = []
    if path.is_file():
        for row in csv.DictReader(path.read_text().splitlines()):
            try:
                rows.append({k.strip(): number(v) for k, v in row.items()})
            except (TypeError, ValueError):
                continue  # 쓰는 중인 줄은 다음 갱신 때 읽는다.
    return {"name": name, "rows": rows, "progress": training_progress(name)}


def total_epochs(name):
    path = RUNS / name / "args.yaml"
    lines = path.read_text().splitlines() if path.is_file() else []
    return next((int(x.split(":")[1]) for x in lines if x.startswith("epochs:")), 50)


class Handler(BaseHTTPRequestHandler):
    def __init__(self, names, *args):
        self.names = names
        super().__init__(*args)

    def do_GET(self):
        if self.path == "/data":
            body = json.dumps({"total": max(map(total_epochs, self.names)), "runs": [read_run(n) for n in self.names]}).encode()
            kind = "application/json"
        elif self.path == "/":
            body, kind = PAGE.encode(), "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="*")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    names = args.runs[:2] or ["boat-merged-ships-s", "boat-merged-s"]
    server = ThreadingHTTPServer(("127.0.0.1", args.port), partial(Handler, names))
    print(f"http://localhost:{args.port} 에서 {', '.join(names)} 그래프를 볼 수 있습니다. 끄려면 Ctrl+C", flush=True)
    server.serve_forever()
