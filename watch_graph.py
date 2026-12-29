"""학습 그래프를 브라우저에서 실시간으로 본다. results.csv를 읽기만 하므로 학습에 영향이 없다.

python3 watch_graph.py [실행 이름] [비교할 실행 이름]   # http://localhost:8008
"""
import csv
import json
import math
import sys
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RUNS = Path(__file__).resolve().parent / "runs"
PORT = 8008
PAGE = """<!doctype html><html lang="ko"><meta charset="utf-8"><title>학습 그래프</title>
<meta name="viewport" content="width=device-width"><style>
body{font:15px system-ui,sans-serif;margin:24px;background:#fff;color:#1c2430}
h1{font-size:20px;margin:0 0 4px}#state{color:#566;margin-bottom:16px}
#charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:20px}
h2{font-size:15px;margin:0 0 4px}svg{width:100%;height:auto}text{font-size:11px;fill:#566}
.now{color:#0b62c4;font-weight:600}.old{color:#8a5a00}</style>
<h1>학습 그래프</h1><div id="state">불러오는 중</div><div id="charts"></div><script>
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
 for(const e of [1,Math.round(total/2),total])s+=`<text x="${X(e)}" y="${H-6}" text-anchor="middle">${e}</text>`;
 let value="";
 runs.slice().reverse().forEach(r=>{const now=r===runs[0],p=r.rows.filter(x=>Number.isFinite(x[key]));if(!p.length)return;
  s+=`<polyline fill="none" stroke="${now?"#0b62c4":"#d9a441"}" stroke-width="${now?2.5:1.5}" ${now?"":'stroke-dasharray="5 3"'} points="${p.map(x=>X(x.epoch)+","+Y(x[key])).join(" ")}"/>`;
  if(now){const z=p.at(-1);value=z[key].toFixed(3);s+=`<circle cx="${X(z.epoch)}" cy="${Y(z[key])}" r="4" fill="#0b62c4"/>`}});
 return `<div><h2>${title} <span class="now">${value}</span></h2><svg viewBox="0 0 ${W} ${H}">${s}</svg></div>`}
async function tick(){
 try{const d=await (await fetch("data",{cache:"no-store"})).json(),r=d.runs[0],n=r.rows.length?r.rows.at(-1).epoch:0;
  document.getElementById("state").innerHTML=`<span class="now">파란 선: ${r.name}</span> · ${n}/${d.total} 에폭`+(d.runs[1]?` · <span class="old">노란 점선: ${d.runs[1].name}</span>`:"")+` · 갱신 ${new Date().toLocaleTimeString("ko")}`;
  document.getElementById("charts").innerHTML=charts.map(c=>chart(c,d.runs,d.total)).join("")
 }catch(e){document.getElementById("state").textContent="연결이 끊겼습니다. watch_graph.py가 켜져 있는지 확인하세요."}}
tick();setInterval(tick,5000)</script></html>"""


def number(text):
    value = float(text)
    return value if math.isfinite(value) else None


def read_run(name):
    path = RUNS / name / "results.csv"
    rows = []
    if path.is_file():
        for row in csv.DictReader(path.read_text().splitlines()):
            try:
                rows.append({k.strip(): number(v) for k, v in row.items()})
            except (TypeError, ValueError):
                continue  # 쓰는 중인 줄은 다음 갱신 때 읽는다.
    return {"name": name, "rows": rows}


class Handler(BaseHTTPRequestHandler):
    def __init__(self, names, *args):
        self.names = names
        super().__init__(*args)

    def do_GET(self):
        if self.path == "/data":
            body = json.dumps({"total": 50, "runs": [read_run(n) for n in self.names]}).encode()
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
    names = sys.argv[1:3] or ["boat-merged-ships-s", "boat-merged-s"]
    print(f"http://localhost:{PORT} 에서 {', '.join(names)} 그래프를 볼 수 있습니다. 끄려면 Ctrl+C", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), partial(Handler, names)).serve_forever()
