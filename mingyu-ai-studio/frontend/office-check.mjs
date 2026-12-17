import { readFileSync } from "node:fs";
import { chromium } from "playwright-core";
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";

const [spec, ...args] = process.argv.slice(2);
const { projects, xlsx, ocr, role } = JSON.parse(spec);
const child = spawn(args[0], args.slice(1), { stdio: ["pipe", "pipe", "inherit"] });
const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
async function receive() {
  const line = await lines.next();
  if (line.done) throw Error("격리 서버 연결 종료");
  const data = JSON.parse(line.value);
  if (data.error) throw Error(data.error);
  return data;
}
let queue = Promise.resolve();
function request(path, method = "GET", body = Buffer.alloc(0), type = "") {
  const result = queue.then(async () => {
    child.stdin.write(JSON.stringify({path, method, body: body.toString("base64"), type})+"\n");
    const res = await receive();
    return {...res, body: Buffer.from(res.body, "base64")};
  });
  queue = result.catch(()=>{});
  return result;
}
let browser;
function fail(msg) {
  process.exitCode = 1;
  console.log("실패 · " + String(msg).slice(0,300));
}
try {
  await receive();
  console.log("서버 기동 성공");
  const home = await request("/");
  if (projects || xlsx || ocr) {
    for (const [path, payload, type] of [
      projects && ["/api/projects"],
      xlsx && ["/api/export",Buffer.from(JSON.stringify({rows:[{item:"검사",amount:100}]})),"application/json"],
      // Printed digits 120. A blank image can bypass the recognition engine.
      ocr && ["/api/recognize",Buffer.concat([Buffer.from('--qa\r\nContent-Disposition: form-data; name="image"; filename="sample.png"\r\nContent-Type: image/png\r\n\r\n'), readFileSync(new URL("./ocr120.png", import.meta.url)), Buffer.from("\r\n--qa--\r\n")]),"multipart/form-data; boundary=qa"]
    ].filter(Boolean)) {
      try {
        const r = await request(role && path.endsWith("recognize") ? path+"?role=income" : path,payload?"POST":"GET",payload,type);
        const valid = r.status===200 && (path.endsWith("export")
          ? r.body.subarray(0,2).toString()==="PK" && r.body.includes("xl/workbook.xml")
          : r.type.includes("json") && Array.isArray(path.endsWith("projects") ? JSON.parse(r.body) : JSON.parse(r.body).rows));
        if (valid && path.endsWith("recognize") && !JSON.parse(r.body).rows.some(row =>
            row && typeof row==="object" && (role ? Number(row.income) === 120 : Object.values(row).some(v => String(v)==="120"))))
          fail(path+" 숫자 120 인식 결과 없음");
        else if (!valid) fail(path+" HTTP "+r.status+" 응답 형식 또는 기능 확인 필요");
        else console.log(path+" HTTP 200 "+(path.endsWith("recognize") ? "인쇄 숫자 120 확인" : "응답 형식 확인"));
      } catch(e) { fail(path+" "+e.message); }
    }
  }
  if (home.type.includes("html") && home.status===200) {
    browser = await chromium.launch({executablePath:"/usr/bin/google-chrome", chromiumSandbox:true});
    for (const width of [1280,390]) {
      const ctx = await browser.newContext({offline:true,serviceWorkers:"block",viewport:{width,height:800},acceptDownloads:false});
      const page = await ctx.newPage();
      page.on("pageerror",e=>fail(e.message));
      await ctx.route("**/*",async route=>{
        const req = route.request(), url = new URL(req.url());
        if (url.origin!=="https://studio.invalid") return route.abort();
        try {
          const r = await request(url.pathname+url.search, req.method(), req.postDataBuffer()||undefined, req.headers()["content-type"]);
          if(r.status>=400) fail(url.pathname+" HTTP "+r.status);
          if(url.pathname.startsWith("/api/") && r.type.includes("json")) JSON.parse(r.body);
          await route.fulfill({status:r.status,contentType:r.type,body:r.body});
        } catch(e) { fail(e.message); await route.abort().catch(()=>{}); }
      });
      await page.goto("https://studio.invalid/",{timeout:8000});
      await page.waitForTimeout(350);
      if(!await page.evaluate(()=>document.body.innerText.trim() || document.querySelector("input,canvas,img")!==null)) fail("빈 화면");
      if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2)) fail(width+"px 가로 넘침");
      console.log("Playwright "+width+"px 화면 검사");
      await ctx.close();
    }
  } else if (!projects && !xlsx && !ocr) {
    if(home.status!==200 || !home.type.includes("json")) fail("/ HTTP "+home.status+" HTML/JSON 응답 확인 필요");
    else { JSON.parse(home.body); console.log("GET / JSON 확인"); }
  } else console.log("HTML 화면 미검증 · / HTTP "+home.status);
} catch(e) { fail(e.message); }
finally { await browser?.close(); child.stdin.end(); }
