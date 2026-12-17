"use strict";

function ledgerValues({ free_count, revisions, summary }) {
  return [
    Math.max(0, free_count - revisions.length),
    won(summary.pending),
    won(summary.approved)
  ];
}

function won(amount) {
  return amount.toLocaleString("ko-KR") + "원";
}

function startLedger() {
  const byId = id => document.getElementById(id);
  const select = byId("projectSelect");
  const content = byId("reqContent");
  const submit = document.querySelector(".btn-submit");
  const cost = document.createElement("output");
  byId("reqCost").replaceWith(cost);
  select.setAttribute("aria-label", "프로젝트 선택");
  content.setAttribute("aria-label", "수정 요청 내용");
  byId("estAmount").previousElementSibling.textContent = "승인 대기액";
  const status = document.createElement("div");
  status.setAttribute("role", "status");
  const create = document.createElement("details");
  create.innerHTML = `
    <summary>새 프로젝트 등록</summary>
    <form id="contract">
      <label>고객명<input name="client" required></label>
      <label>프로젝트명<input name="name" required></label>
      <label>무료 수정 횟수<input name="free_count" type="number" min="0" value="2" required></label>
      <label>초과 1회당 비용(원)<input name="fee" type="number" min="0" required></label>
      <button class="btn-submit">프로젝트 등록</button>
    </form>`;
  select.after(create, status);
  const style = document.createElement("style");
  style.textContent = `
    details, [role=status] { margin-top: 12px }
    summary, button { cursor:pointer }
    #contract { display:flex; flex-wrap:wrap; gap:12px; align-items:end; margin-top:12px }
    #contract label { flex:1 1 145px }
    #contract input { display:block; width:100%; box-sizing:border-box; padding:9px;
      margin-top:5px; border:1px solid var(--border); border-radius:6px; font:inherit }
    .input-group { flex-wrap:wrap; align-items:center }
    #reqContent { min-width:0; flex:1 1 220px }
    .history-section { overflow-x:auto }
    #historyBody td { overflow-wrap:anywhere; min-width:3em }
    #historyBody button { margin:3px; padding:6px; color:var(--primary);
      background:white; border:1px solid var(--border); border-radius:5px }
    .container :focus-visible { outline:2px solid var(--primary); outline-offset:2px }
    #overLimitAlert { color:#991b1b }
    @media(max-width:540px) {
      .dashboard { grid-template-columns:1fr; gap:6px }
      .stat-card { display:flex; justify-content:space-between; align-items:center }
      .stat-label { margin:0 }
    }`;
  document.head.append(style);

  let project;
  let editing;
  let busy = false;
  const root = "/api/projects";
  const path = () => root + "/" + encodeURIComponent(project.id);
  const revisions = () => path() + "/revisions";
  const key = "ledger.project";
  const form = byId("contract");

  async function api(url, method = "GET", data) {
    const response = await fetch(url, {
      method, headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data)
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "요청을 처리하지 못했습니다.");
    return result;
  }

  async function run(action) {
    if (busy) return;
    busy = true;
    status.textContent = "";
    const controls = document.querySelectorAll("input, select, button");
    controls.forEach(el => el.disabled = true);
    try {
      await action();
    } catch (error) {
      select.value = project?.id || "";
      status.textContent = error.message + " 입력값과 서버 연결을 확인하세요.";
    } finally {
      controls.forEach(el => el.disabled = false);
      busy = false;
    }
  }

  function button(label, action) {
    const el = document.createElement("button");
    el.type = "button";
    el.textContent = label;
    el.onclick = action;
    return el;
  }

  const cancel = button("편집 취소", () => edit(null));
  submit.after(cancel);
  function edit(item) {
    editing = item;
    content.value = item?.description || "";
    submit.textContent = item ? "변경 저장" : "등록";
    cancel.hidden = !item;
    if (!project) return;
    const next = project.revisions.length + 1;
    const amount = item?.amount ?? (next > project.free_count ? project.fee : 0);
    cost.textContent = (item?.id ?? next) + "회차 " + won(amount);
    if (item) content.focus();
  }

  function rowFor(item) {
    const row = byId("historyBody").insertRow();
    row.insertCell().textContent = item.id + "회";
    const description = row.insertCell();
    const date = document.createElement("small");
    date.textContent = item.request_date;
    description.append(date, document.createElement("br"), item.description);
    row.insertCell().textContent = won(item.amount);
    const state = row.insertCell();
    state.textContent = item.is_free ? "무료" : item.approved ? "승인 완료" : "승인 대기";
    state.append(document.createElement("br"));
    const url = revisions() + "/" + item.id;
    if (!item.is_free) {
      state.append(button(item.approved ? "승인 취소" : "승인", () => {
        change(url, "PATCH", { approved: !item.approved });
      }));
    }
    state.append(button("편집", () => edit(item)), button("삭제", () => {
      if (confirm(item.id + "회차를 삭제할까요? 이후 회차와 비용이 다시 계산됩니다.")) {
        change(url, "DELETE");
      }
    }));
  }

  function show(next) {
    project = next;
    select.value = next?.id || "";
    try { localStorage.setItem(key, select.value); } catch {}
    byId("mainContent").style.display = next ? "block" : "none";
    byId("selectPrompt").style.display = next ? "none" : "block";
    byId("historyBody").replaceChildren();
    edit(null);
    if (!next) return;
    const [free, pending, approved] = ledgerValues(next);
    byId("freeCount").textContent = free + "회";
    byId("estAmount").textContent = pending;
    byId("appAmount").textContent = approved;
    const alert = byId("overLimitAlert");
    alert.style.display = next.summary.pending ? "block" : "none";
    alert.textContent = "추가 수정비 " + pending + "이 승인 대기 중입니다. 작업 전에 고객에게 안내하세요.";
    byId("emptyState").style.display = next.revisions.length ? "none" : "block";
    next.revisions.forEach(rowFor);
  }

  function change(url, method, data) {
    run(async () => {
      const result = await api(url, method, data);
      try {
        show(method === "DELETE" ? result : await api(path()));
      } catch {
        show(null);
        status.textContent = "저장됐습니다. 최신 내역을 불러오려면 프로젝트를 다시 선택하세요.";
        return;
      }
      if (method === "POST") {
        status.textContent = result.id + "회차 등록 완료 · " +
          (result.is_free ? "무료" : "추가 비용 " + won(result.amount));
      }
    });
  }

  submit.onclick = () => {
    const description = content.value.trim();
    if (!description) {
      status.textContent = "수정 요청 내용을 입력하세요.";
      content.focus();
      return;
    }
    if (editing?.approved && description !== editing.description &&
        !confirm("내용을 변경하면 기존 승인이 해제됩니다. 저장할까요?")) return;
    if (editing) change(revisions() + "/" + editing.id, "PATCH", { description });
    else change(revisions(), "POST", { description });
  };
  content.onkeydown = event => {
    if (event.key === "Enter" && !event.isComposing) submit.click();
  };

  function addOption(p) {
    select.add(new Option(p.client + " / " + p.name, p.id));
  }

  form.onsubmit = event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    for (const field of ["free_count", "fee"]) {
      data[field] = Number(data[field]);
      if (!Number.isSafeInteger(data[field])) {
        status.textContent = "횟수와 비용은 정확히 표시할 수 있는 정수로 입력하세요.";
        return;
      }
    }
    run(async () => {
      const created = await api(root, "POST", data);
      addOption(created);
      show(created);
      form.reset();
      create.open = false;
    });
  };

  select.addEventListener("change", event => {
    event.stopImmediatePropagation();
    const id = select.value;
    run(async () => show(id ? await api(root + "/" + encodeURIComponent(id)) : null));
  }, true);

  select.replaceChildren(new Option("프로젝트를 선택해 주세요", ""));
  run(async () => {
    const projects = await api(root);
    projects.forEach(addOption);
    let last;
    try { last = localStorage.getItem(key); } catch {}
    show(projects.find(p => p.id === last) || projects[0]);
    create.open = !projects.length;
  });
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", startLedger);
  else startLedger();
}
