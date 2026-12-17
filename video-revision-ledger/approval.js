"use strict";

(() => {
  function quote({ revisions, free_count, summary }) {
    const rows = revisions.filter(row => row.id > free_count && !row.is_free);
    let pending = 0, approved = 0;
    for (const row of rows) {
      if (!Number.isSafeInteger(row.amount) || row.amount < 0) {
        throw new Error("수정 금액을 확인해 주세요.");
      }
      if (row.approved) approved += row.amount;
      else pending += row.amount;
    }
    const total = pending + approved;
    if (!Number.isSafeInteger(total) || pending !== summary.pending ||
        approved !== summary.approved || total !== summary.total) {
      throw new Error("기록장과 금액이 다릅니다. 새로고침 후 다시 확인해 주세요.");
    }
    return { rows, pending, approved, total };
  }

  if (typeof module !== "undefined") module.exports = quote;
  if (typeof document === "undefined") return;

  const money = value => value.toLocaleString("ko-KR") + "원";
  function add(parent, tag, value) {
    const node = document.createElement(tag);
    if (value != null) node.textContent = value;
    parent.append(node);
    return node;
  }

  function preview(project) {
    const { rows, pending, approved, total } = quote(project);
    const sheet = document.createElement("section");
    sheet.id = "approvalSheet";
    sheet.lang = "ko";
    add(sheet, "style", `
      #approvalSheet { max-width: 760px; margin: 24px auto; padding: 24px;
        background: white; color: #142d38; font: 15px/1.65 sans-serif;
        overflow-wrap: anywhere; text-align: left }
      #approvalSheet table { width: 100%; border-collapse: collapse; table-layout: fixed }
      #approvalSheet :is(th,td) { padding: 9px 4px; border-bottom: 1px solid #abbcc3;
        text-align: left; white-space: pre-wrap; color: inherit }
      #approvalSheet tr > :nth-child(2) { width: 38% }
      #approvalSheet tr > :last-child { text-align: right }
      #approvalSheet tr, #approvalSheet footer { break-inside: avoid }
      #approvalSheet footer { border-top: 2px solid; margin-top: 20px; padding: 16px 0 }
      #approvalSheet button { margin: 8px; padding: 8px 14px; cursor: pointer }
      @media print {
        @page { margin: 16mm }
        body > :not(#approvalSheet) { display: none !important }
        body { display: block !important; margin: 0; padding: 0; background: white }
        #approvalSheet { margin: 0; padding: 0; max-width: none; font-size: 11pt }
        #approvalSheet nav { display: none }
      }
    `);
    const tools = add(sheet, "nav");
    const print = add(tools, "button", "인쇄 / PDF로 저장");
    print.onclick = () => window.print();
    add(tools, "button", "닫기").onclick = () => sheet.remove();
    add(sheet, "h1", "추가 견적 승인표");
    add(sheet, "h2", project.name);
    add(sheet, "p", "고객명  " + project.client);
    add(sheet, "p", "계약상 무료 수정  " + project.free_count + "회");
    const table = add(sheet, "table");
    const header = add(add(table, "thead"), "tr");
    for (const title of ["요청일", "수정 내용", "상태", "금액"]) add(header, "th", title);
    const body = add(table, "tbody");
    for (const item of rows) {
      const row = add(body, "tr");
      add(row, "td", item.request_date);
      add(row, "td", item.id + "회차 · " + item.description);
      add(row, "td", item.approved ? "승인 완료" : "승인 대기");
      add(row, "td", money(item.amount));
    }
    if (!rows.length) add(sheet, "p", "무료 횟수를 초과한 수정 요청이 없습니다.");
    const footer = add(sheet, "footer");
    add(footer, "h2", "추가 견적 합계  " + money(total));
    add(footer, "p", "승인 완료  " + money(approved) + "  /  승인 대기  " + money(pending));
    if (pending) add(footer, "p", "위 승인 대기 항목의 추가 비용 " + money(pending) + "을 승인합니다.");
    add(footer, "p", "고객 승인일  ______년 ____월 ____일");
    add(footer, "p", "승인자  ____________________  (서명)");
    document.body.append(sheet);
    print.focus();
    sheet.scrollIntoView();
  }

  function setup() {
    const select = document.getElementById("projectSelect");
    const content = document.getElementById("mainContent");
    if (!select || !content) return;
    const open = add(content, "button", "고객용 추가 견적 승인표");
    open.type = "button";
    const message = add(content, "p");
    message.setAttribute("role", "status");
    let version = 0;
    function invalidate() {
      version++;
      document.getElementById("approvalSheet")?.remove();
      message.textContent = "";
    }
    // app.js rewrites the history whenever it refreshes the selected project.
    new MutationObserver(invalidate).observe(document.getElementById("historyBody"), { childList: true });
    open.onclick = async () => {
      invalidate();
      const current = version;
      const id = select.value;
      if (!id) return;
      try {
        const response = await fetch("/api/projects/" + encodeURIComponent(id), { cache: "no-store" });
        if (!response.ok) throw new Error("프로젝트를 불러오지 못했습니다.");
        const project = await response.json();
        if (current !== version || select.value !== id) return;
        const matches = (key, amount) => document.getElementById(key).textContent === money(amount);
        if (project.id !== id || !matches("estAmount", project.summary.pending) ||
            !matches("appAmount", project.summary.approved)) {
          throw new Error("기록장을 새로고침한 뒤 다시 열어 주세요.");
        }
        preview(project);
      } catch (error) {
        if (current === version) message.textContent = error.message;
      }
    };
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setup);
  else setup();
})();
