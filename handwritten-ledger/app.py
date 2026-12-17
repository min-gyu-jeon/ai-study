"""사진과 대조하며 수정하는 로컬 장부."""
import json as codec
from io import BytesIO
from email import policy
from email.parser import BytesParser
from http import HTTPStatus
from types import SimpleNamespace
from wsgiref.simple_server import make_server
from ledger.export import build_excel
from ledger.recognition import MAX_IMAGE_BYTES, ImageError, ImageTooLarge, RecognitionError, recognize_image
from ledger.validation import normalize_amount, normalize_date
def response(data, mime, status=200, **headers):
    headers.update({"Content-Type": mime, "Content-Length": str(len(data))})
    return SimpleNamespace(data=data, mimetype=mime, headers=headers, status_code=status, get_json=lambda: codec.loads(data))
def result(status=200, **body):
    return response(codec.dumps(body).encode(), "application/json", status)
def too_large():
    return result(413, error="사진 용량이 제한을 초과했습니다. 크기를 줄여 주세요.")
class BlankPhoto(RecognitionError): pass
def blank_png(data):
    """Pillow가 없을 때 단순한 8비트 PNG만 제한적으로 확인한다."""
    import struct, zlib
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[8:16] != b"\0\0\0\rIHDR":
        return False
    if data[37:41] != b"IDAT" or data[-12:] != b"\0\0\0\0IEND\xaeB\x60\x82":
        return False
    for chunk in (data[8:33], data[33:-12]):
        if len(chunk) < 12 or int.from_bytes(chunk[:4], "big") != len(chunk)-12:
            return False
        if zlib.crc32(chunk[4:-4]) != int.from_bytes(chunk[-4:], "big"):
            return False
    w, h, depth, kind, flags = struct.unpack(">IIBB3s", data[16:29])
    channels = {0:1, 2:3, 4:2, 6:4}.get(kind)
    if not channels or depth != 8 or flags != bytes(3) or not 0 < w*h <= 1000000:
        return False
    size = (1+w*channels)*h
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(data[41:-16], size+1)
    except zlib.error:
        return False
    if not decoder.eof or decoder.unused_data or len(raw) != size:
        return False
    pixel = raw[1:1+channels]
    return (raw == (b"\0"+pixel*w)*h or raw == (b"\1"+pixel+bytes((w-1)*channels))*h)
def read_ledger(image, role=""):
    from PIL import Image
    with Image.open(BytesIO(image)) as photo:
        if all(low == high for low, high in photo.getextrema()):
            raise BlankPhoto
    try:
        import easyocr
        reader = easyocr.Reader(["ko", "en"], gpu=False, download_enabled=True)
    except ImportError as exc:
        raise RecognitionError("EasyOCR 의존성을 불러올 수 없습니다. 서버 환경에서 python -m pip install -r requirements.txt 실행 후 재시작하세요.") from exc
    except OSError as exc:
        raise RecognitionError("EasyOCR 모델 파일과 최초 다운로드 연결을 확인하세요.") from exc
    words, lines, rows, right = [], [], [], {}
    for box, text, confidence in reader.readtext(image):
        xs, ys = zip(*box)
        word = (sum(ys)/4, sum(xs)/4, max(ys)-min(ys), text.strip(), confidence)
        words.append(word)
        right[word] = max(xs)
    for word in sorted(words):
        if not lines or word[0] - lines[-1][0][0] > word[2] * .55:
            lines.append([])
        lines[-1].append(word)
    headers = dict(날짜="date", 항목="item", 수입="income", 지출="expense", 잔액="balance", 메모="memo", 비고="memo")
    amounts = ("income", "expense", "balance")
    first = lines[0] if lines else []
    labels = {headers[t]: x for _, x, _, t, _ in first if t in headers}
    columns = labels if len(labels) >= 2 and not any(normalize_date(w[3]) or normalize_amount(w[3]) is not None for w in first) else {}
    weak = {headers[t] for _, _, _, t, score in first if columns and t in headers and score < .9}
    money = {k: x for k, x in columns.items() if k in amounts}
    candidates = columns.copy()
    if "item" not in columns and "date" in columns and money and columns["date"] < min(money.values()):
        gap = [x for _, x, h, t, _ in words if columns["date"] + h*1.5 < x < min(money.values()) - h*1.5 and not normalize_date(t)]
        if gap: candidates["item"] = min(gap)
    data = lines[1:] if columns else lines
    # A column can contain at most one amount per row. Use the densest row
    # first, then match sparse rows by right edge or centre.
    groups = []
    assigned = {}
    numeric = [[w for w in line if normalize_amount(w[3]) is not None] for line in data]
    for numbers in sorted(numeric, key=len, reverse=True):
        used = set()
        for word in sorted(numbers, key=lambda w: w[1]):
            _, x, h, _, _ = word
            if columns and (len(money) == len(amounts) or any(abs(x-a) <= h*1.5 for a in candidates.values())):
                continue
            distance, index = min(((min(abs(right[word]-edge), abs(x-center)), i)
                                   for i, (center, edge) in enumerate(groups) if i not in used),
                                  default=(float('inf'), -1))
            if distance > h*1.5:
                index = len(groups)
                groups.append((x,right[word]))
            used.add(index)
            assigned[word] = index
    roles = role.split(",")
    if groups and (len(roles) != len(groups) or len(set(roles)) != len(roles) or not set(roles) <= set(amounts) - money.keys()):
        raise RecognitionError(f"제목 없는 금액 열 {len(groups)}개의 용도를 왼쪽부터 중복 없이 선택하고 다시 인식하세요.")
    by_column = dict(zip(sorted(range(len(groups)), key=lambda i: groups[i][1]), roles))
    for line in data:
        row, flags = {}, set()
        for word in sorted(line, key=lambda w: w[1]):
            _, x, height, text, score = word
            if normalize_date(text):
                field = "date"
            elif word in assigned:
                field = by_column[assigned[word]]
            else:
                field = min(candidates, key=lambda k: abs(candidates[k]-x), default="item")
                if field in amounts and normalize_amount(text) is None:
                    field = "memo" if x > max(candidates.values()) else "item"
            if field in weak or score < .9 or field in row or field not in columns:
                flags.add(field)
            row[field] = (row.get(field, "") + " " + text).strip()
        for key in ("date", *amounts):
            normalize = normalize_date if key == "date" else normalize_amount
            if row.get(key) and normalize(row[key]) in (None, ""):
                flags.update((key, "memo"))
                row["memo"] = (row.get("memo", "") + " " + row.pop(key)).strip()
        rows.append(dict(row, uncertain=sorted(flags)))
    return rows
def recognize(data, role=""):
    if len(data) > MAX_IMAGE_BYTES:
        return too_large()
    if not data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        return result(415, error="PNG 또는 JPG 사진을 선택하세요.")
    try:
        return result(rows=recognize_image(data, model=lambda image: read_ledger(image, role)))
    except ImageTooLarge:
        return too_large()
    except ImageError as exc:
        return result(415, error=str(exc))
    except BlankPhoto: return result(rows=[], warning="단색 사진입니다. 글씨가 보이는 사진을 선택하세요.")
    except RecognitionError as exc:
        if isinstance(exc.__context__, ImportError):
            if blank_png(data): return result(rows=[], warning="단색 사진입니다. 글씨가 보이는 사진을 선택하세요.")
            if exc.__cause__ is None: return result(503, error="사진 인식에 필요한 Pillow 설치를 확인하세요.")
        return result(503, error=str(exc))
    except Exception:
        return result(502, error="사진 인식에 실패했습니다. 모델을 확인하고 다시 시도하세요.")
def export(payload):
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        return result(400, error="장부에 행을 추가하세요.")
    try:
        book = build_excel(rows)
    except ValueError as exc:
        return result(422, error=str(exc))
    return response(book, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    **{"Content-Disposition": "attachment; filename=ledger.xlsx"})
class LedgerApp:
    config = {"MAX_CONTENT_LENGTH": MAX_IMAGE_BYTES + 65536}
    def handle(self, method, path, mime, length, stream):
        if method == "GET" and path == "/":
            return response(PAGE.encode(), "text/html; charset=utf-8")
        if method != "POST" or length < 0:
            return result(400, error="잘못된 요청입니다.")
        if length > self.config["MAX_CONTENT_LENGTH"]:
            return too_large()
        body = stream.read(length)
        if path == "/api/export" and mime.split(";")[0] == "application/json":
            try:
                return export(codec.loads(body))
            except (ValueError, RecursionError):
                return result(400, error="장부 형식을 확인하세요.")
        path, _, role = path.partition("?role=")
        if path == "/api/recognize" and mime.startswith("multipart/form-data;"):
            header = ("Content-Type: " + mime + "\r\n\r\n").encode()
            message = BytesParser(policy=policy.default).parsebytes(header + body)
            for part in message.iter_parts():
                if part.get_param("name", header="content-disposition") == "image":
                    return recognize(part.get_payload(decode=True) or b"", role)
        return result(400, error="장부 사진 또는 요청 형식을 확인하세요.")
    def __call__(self, env, start_response):
        try:
            length = int(env.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = -1
        path = env["PATH_INFO"] + ("?" + env["QUERY_STRING"] if env.get("QUERY_STRING") else "")
        reply = self.handle(env["REQUEST_METHOD"], path, env.get("CONTENT_TYPE", ""),
                            length, env["wsgi.input"])
        status = HTTPStatus(reply.status_code)
        start_response(f"{status.value} {status.phrase}", list(reply.headers.items()))
        return [reply.data]
    def test_client(self):
        def post(path, data=None, json=None):
            if json is not None:
                mime, body = "application/json", codec.dumps(json).encode()
            else:
                mime = "multipart/form-data; boundary=ledger"
                body = b""
                for name, (stream, filename, kind) in (data or {}).items():
                    body += (f'--ledger\r\nContent-Disposition: form-data; name="{name}"; '
                             f'filename="{filename}"\r\nContent-Type: {kind}\r\n\r\n').encode()
                    body += stream.read() + b"\r\n"
                body += b"--ledger--\r\n"
            return self.handle("POST", path, mime, len(body), BytesIO(body))
        return SimpleNamespace(post=post)
app = LedgerApp()
PAGE = """<!doctype html>
<html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>손글씨 장부</title>
<style>*{box-sizing:border-box}body{margin:0;background:#eff3f6;color:#173450;font:16px/1.55 system-ui,sans-serif}main{max-width:1600px;margin:auto;padding:3vw}h1,h2,p{margin:0} h1{font-size:2rem;letter-spacing:-.06em} h2{font-size:1.15rem}.bar{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:12px 0}h1,h2{margin-right:auto}button,input,select{font:inherit;color:inherit}button{background:white;border:1px solid #849cac;border-radius:5px;padding:8px 14px;cursor:pointer}.primary{background:#125798;border-color:#125798;color:white;font-weight:700}button:disabled{opacity:.5;cursor:default}:focus-visible{outline:3px solid #1674cf;outline-offset:-3px}section{min-width:0}article{display:grid;grid-template-columns:30% minmax(0,1fr);gap:2vw}#paper,.scroll{overflow:auto;background:white;border:1px solid #b4c5d1;max-height:65vh}#paper{height:60vh;background:repeating-linear-gradient(white 0 31px,#dae5ef 31px 32px)}#hint{margin:15% 8%;text-align:center}img{width:100%;display:block;cursor:zoom-in}img.large{width:220%;cursor:zoom-out}[hidden]{display:none}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th{background:#dce8f2;position:sticky;top:0;z-index:1;padding:9px}td{padding:0;border:1px solid #d4dfe6;text-align:center}td input{width:100%;min-width:100px;padding:11px 6px;border:0;background:transparent}td:first-child input{min-width:134px}.money{text-align:right}td button{border:0;color:#933033;white-space:nowrap}.review,mark{background:#ffebad;color:#663900}.review{position:relative}.review:before{content:"!";position:absolute;left:4px;top:9px;font-weight:bold}.review input{padding-left:16px}p{margin:10px 0;font-size:.93rem}#status{font-weight:600;overflow-wrap:anywhere}@media(max-width:960px){article{display:block}#paper{height:32vh}#hint{margin:5%}h1{width:100%}}@media(prefers-reduced-motion:reduce){progress{display:none}}</style>
<main>
<header class="bar"><h1>손글씨 장부</h1>
<input hidden type="file" id="file" accept="image/jpeg,image/png">
<button id="pick" class="primary">사진 선택</button>
<div id="roles">제목 없는 금액 열 (왼쪽부터)</div>
<script>for(const n of [1,2,3]) document.getElementById('roles').insertAdjacentHTML('beforeend',`<label> ${n}열 <select id="role${n===1?'':n}"><option value="">미지정</option><option value="income">수입</option><option value="expense">지출</option><option value="balance">잔액</option></select></label>`)</script>
<button id="read" disabled>사진 인식</button></header>
<progress hidden aria-label="처리 중"></progress>
<p id="status" role="status">JPG 또는 PNG 사진을 선택하세요. 최대 12MB까지 이 기기에서 처리합니다.</p>
<article>
<section><div class="bar"><h2>원본 사진</h2><button id="zoom" disabled>확대</button></div>
<div id="paper" tabindex="0"><p id="hint">날짜와 항목, 수입과 지출의 열 제목까지 보이게 촬영하세요.</p>
<img hidden alt="선택한 장부 원본"></div></section>
<section><div class="bar"><h2>장부 편집</h2><button id="add">행 추가</button>
<button id="save" class="primary" disabled>엑셀 다운로드</button></div>
<div class="scroll"><table aria-label="장부 편집"><thead><tr></tr></thead><tbody></tbody></table></div>
<p><mark>! 확인 필요</mark> 원본과 비교해 수정하거나 Enter로 확인하세요. 금액은 원 단위입니다.</p>
<p>열을 구분하기 어려운 줄은 항목에, 날짜나 금액으로 읽히지 않는 내용은 메모에 남깁니다.</p>
</section></article></main>
<script>
const $ = s => document.querySelector(s)
const file = $('#file'), photo = $('img'), body = $('tbody'), statusLine = $('#status')
const fields = {date:'날짜',item:'항목',income:'수입',expense:'지출',balance:'잔액',memo:'메모'}
for(const title of [...Object.values(fields),'관리']){
  $('thead tr').append(Object.assign(document.createElement('th'),{textContent:title}))
}
function refresh(){
  $('#save').disabled = !body.rows.length
  $('#read').disabled = $('#zoom').disabled = photo.hidden || !photo.naturalWidth
}
function addRow(row={}){
  const tr = body.insertRow()
  for(const [key,title] of Object.entries(fields)){
    const cell = tr.insertCell(), input = document.createElement('input')
    input.name = key
    input.value = row[key] ?? ''
    if(key==='date') input.placeholder='YYYY-MM-DD'
    if(['income','expense','balance'].includes(key)) input.className='money'
    const review = row.uncertain?.includes(key)
    input.setAttribute('aria-label',title+(review?' 확인 필요':''))
    if(review) cell.className='review'
    input.oninput = () => {
      cell.className=''
      input.setAttribute('aria-label',title)
    }
    input.onkeydown = e => {if(e.key==='Enter' && !e.isComposing) input.oninput()}
    cell.append(input)
  }
  const del = document.createElement('button')
  del.textContent='삭제'
  del.onclick=()=>{tr.remove();refresh()}
  tr.insertCell().append(del)
  refresh()
  return tr
}
$('#add').onclick=()=>addRow().querySelector('input').focus()
$('#pick').onclick=()=>file.click()
file.onchange=()=>{
  if(!file.files.length) return
  document.querySelectorAll('#roles select').forEach(el=>el.value='')
  if(photo.src) URL.revokeObjectURL(photo.src)
  photo.className=''; $('#zoom').textContent='확대'
  photo.hidden=true; $('#hint').hidden=false; refresh()
  photo.onload=()=>{photo.hidden=false; $('#hint').hidden=true; statusLine.textContent='사진 인식을 눌러 장부를 읽으세요.'; refresh()}
  photo.onerror=()=>{statusLine.textContent='사진을 열 수 없습니다. JPG 또는 PNG를 선택하세요.'}
  photo.src=URL.createObjectURL(file.files[0])
}
$('#zoom').onclick=photo.onclick=()=>{
  $('#zoom').textContent=photo.classList.toggle('large')?'축소':'확대'
}
async function processRequest(action,message,options,finish){
  statusLine.textContent=message
  $('progress').hidden=false
  $('header').inert=$('article').inert=true
  try{
    const response=await fetch('/api/'+action,{method:'POST',...options})
    if(!response.ok) throw Error((await response.json()).error)
    await finish(response)
  }catch(e){
    statusLine.textContent=e instanceof TypeError?'로컬 서버 연결을 확인하고 다시 시도하세요.':e.message
  }finally{
    $('progress').hidden=true
    $('header').inert=$('article').inert=false
    refresh()
  }
}
$('#read').onclick=()=>{
  if(body.rows.length && !confirm('인식이 성공하면 현재 표를 교체합니다. 계속할까요?')) return
  const data=new FormData()
  data.append('image',file.files[0])
  processRequest('recognize?role='+Array.from(document.querySelectorAll('#roles select'), el=>el.value).join(',').replace(/,+$/,''),'이 기기에서 손글씨를 읽고 있습니다…',{body:data},async response=>{
    const {rows,warning}=await response.json()
    if(!rows.length) throw Error(warning || '읽은 행이 없습니다. 사진을 다시 찍거나 행 추가로 직접 입력하세요.')
    body.replaceChildren()
    rows.forEach(addRow)
    statusLine.textContent=rows.length+'행을 읽었습니다. 원본과 대조해 주세요.'
  })
}
$('#save').onclick=()=>{
  const rows=Array.from(body.rows,tr=>Object.fromEntries(
    Array.from(tr.querySelectorAll('input'),i=>[i.name,i.value.trim()])))
  processRequest('export','엑셀 파일을 만들고 있습니다…',{
    headers:{'Content-Type':'application/json'},body:JSON.stringify({rows})
  },async response=>{
    const blob=await response.blob()
    const link=document.createElement('a')
    link.href=URL.createObjectURL(blob)
    link.download='ledger.xlsx'
    link.click()
    setTimeout(()=>URL.revokeObjectURL(link.href),30000)
    statusLine.textContent='수정한 장부의 다운로드를 시작했습니다.'
  })
}
</script></html>"""
if __name__ == "__main__":
    with make_server("127.0.0.1", 5000, app) as server:
        server.serve_forever()
