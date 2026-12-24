import { makerRequest } from './api.js';
import { $, h, submitting } from './dom.js';
import { date, linkMessage, statusText, vat, won } from './format.js';
import { revisionStrip } from './strip.js';

const REFRESH_MS = 4000;
const dialogs = { project: $('#project-dialog'), link: $('#link-dialog'), cancel: $('#cancel-dialog') };
const state = { projects: [], project: null, shown: '', cancelling: null };

const post = (path, body) => makerRequest(path, { method: 'POST', body });
const revisionPath = (projectId, seq, action) => `/api/projects/${projectId}/revisions/${seq}/${action}`;

let toastTimer;
function toast(text) {
  $('#toast').textContent = text;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('#toast').textContent = ''; }, 4000);
}

function openDialog(dialog) {
  dialog.querySelector('[role=alert]').textContent = '';
  dialog.showModal();
}

function renderList() {
  $('#projects').replaceChildren(h('ul', {}, state.projects.map((project) => h('li', {},
    h('a', { href: `#${project.id}`, 'aria-current': project.id === state.project?.id ? 'page' : null },
      h('strong', {}, project.name), h('span', {}, project.client),
      project.totals.pending > 0 && h('span', { class: 'waiting' }, `승인 전 ${won(project.totals.pending)}`))))));
}

function revisionRow(project, revision) {
  const pending = revision.status === 'PENDING';
  return h('li', { class: `revision ${revision.status.toLowerCase()}` },
    h('p', { class: 'when' }, h('strong', {}, `${revision.seq}번째`), h('span', {}, date(revision.requestedOn))),
    h('div', { class: 'body' },
      h('p', { class: 'what' }, revision.description),
      h('p', { class: 'state' }, statusText(revision)),
      revision.note && h('p', { class: 'note' }, `고객 메모: ${revision.note}`)),
    h('p', { class: 'cost' }, revision.amount ? won(revision.amount) : '0원'),
    h('div', { class: 'actions' },
      pending && h('button', { class: revision.linkCreatedAt ? 'secondary' : 'primary', type: 'button', 'data-key': `link-${revision.seq}`, onclick: (event) => createLink(event.currentTarget, project, revision) },
        revision.linkCreatedAt ? '새 링크 만들기' : '승인 링크 만들기'),
      (pending || revision.status === 'FREE') && h('button', { class: 'plain', type: 'button', 'data-key': `cancel-${revision.seq}`, 'aria-label': `${revision.seq}번째 요청 취소`, onclick: () => askCancel(project, revision) }, '취소')));
}

/** 바뀐 내용만 다시 그린다. 작성 중인 새 요청 칸은 건드리지 않는다. */
function renderProject() {
  const { project } = state;
  // 링크 만료는 서버 데이터가 그대로여도 시간이 지나면 문장이 바뀐다.
  const snapshot = JSON.stringify([project, project.revisions.map((revision) => statusText(revision))]);
  if (snapshot === state.shown) return;
  const focused = document.activeElement?.dataset?.key;
  $('#summary').replaceChildren(
    h('div', { class: 'heading' },
      h('div', {}, h('h1', {}, project.name),
        h('p', {}, `${project.client}. 무료 ${project.freeCount}회, 이후 1회 ${won(project.fee)} (${vat(project.vatIncluded)})`)),
      h('a', { class: 'secondary', href: `/settlement.html?project=${project.id}` }, '정산서 보기')),
    revisionStrip(project.freeCount, project.revisions),
    h('dl', { class: 'totals' },
      h('div', {}, h('dt', {}, '승인받은 금액'), h('dd', {}, won(project.totals.approved))),
      h('div', {}, h('dt', {}, '승인 전 금액'), h('dd', {}, won(project.totals.pending)))));
  $('#revisions').replaceChildren(project.revisions.length
    ? h('ol', {}, [...project.revisions].reverse().map((revision) => revisionRow(project, revision)))
    : h('p', { class: 'empty-text' }, '아직 수정 요청이 없어요. 고객에게 받은 첫 요청을 위에 적어 보세요.'));
  $('#next').textContent = project.freeUsed < project.freeCount
    ? `다음 요청은 무료예요. ${project.freeCount - project.freeUsed}회 남았어요.`
    : `다음 요청부터 ${won(project.fee)}이 붙어요.`;
  state.shown = snapshot;
  if (focused) document.querySelector(`[data-key="${focused}"]`)?.focus();
}

function mountProject() {
  const form = h('form', { class: 'new-revision', onsubmit: addRevision },
    h('label', {}, '새 수정 요청', h('textarea', { name: 'description', rows: 2, maxlength: 1000, required: true, placeholder: '고객이 요청한 내용을 그대로 적어 주세요' })),
    h('label', { class: 'check' }, h('input', { name: 'excluded', type: 'checkbox' }), '우리 실수를 고치는 수정이라 횟수에서 빼기'),
    h('p', { class: 'error', role: 'alert' }),
    h('div', { class: 'actions' }, h('button', { class: 'primary', type: 'submit' }, '요청 추가'), h('p', { id: 'next', class: 'hint' })));
  $('#project').replaceChildren(h('section', { id: 'summary' }), form, h('section', { id: 'revisions', 'aria-label': '수정 요청 목록' }));
  state.shown = '';
}

/** 늦게 도착한 이전 조회 결과가 새 내용을 덮어쓰지 않도록 조회와 변경마다 올린다. */
let generation = 0;

function accept(project) {
  generation += 1;
  if (project.id !== state.project?.id) return;
  state.project = project;
  renderProject();
}

async function addRevision(event) {
  event.preventDefault();
  const form = event.currentTarget;
  await submitting(form, async () => {
    accept(await post(`/api/projects/${state.project.id}/revisions`, {
      description: form.elements.description.value, excluded: form.elements.excluded.checked,
    }));
    form.reset();
    await reload();
  });
}

async function createLink(button, project, revision) {
  button.disabled = true;
  try {
    const link = await post(revisionPath(project.id, revision.seq, 'link'));
    const url = `${location.origin}/approve.html#${link.token}`;
    dialogs.link.querySelector('textarea').value = linkMessage(project, revision, url);
    $('#preview').href = url;
    $('#link-hint').textContent = `${date(link.expiresAt)}까지 열려요. 이 창을 닫으면 링크를 다시 볼 수 없고, 새로 만들면 이전 링크는 닫혀요.`;
    openDialog(dialogs.link);
    await reload();
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
  }
}

function askCancel(project, revision) {
  state.cancelling = { projectId: project.id, seq: revision.seq };
  $('#cancel-text').textContent = revision.linkCreatedAt
    ? `${revision.seq}번째 요청을 취소하면 고객에게 보낸 링크도 열리지 않아요. 되돌릴 수 없어요.`
    : `${revision.seq}번째 요청을 취소하면 수정 횟수에서 빠져요. 되돌릴 수 없어요.`;
  openDialog(dialogs.cancel);
}

async function refreshList() {
  state.projects = await makerRequest('/api/projects');
  renderList();
}

async function reload() {
  const turn = ++generation;
  const id = state.project?.id;
  const [projects, project] = await Promise.all([
    makerRequest('/api/projects'), id ? makerRequest(`/api/projects/${id}`) : null,
  ]);
  if (turn !== generation) return;
  state.projects = projects;
  if (project) accept(project);
  renderList();
}

let polling = false;
async function poll() {
  if (polling || document.hidden || !state.project) return;
  polling = true;
  try {
    await reload();
  } catch {
    // 잠깐 끊긴 연결은 다음 차례에 다시 시도한다.
  } finally {
    polling = false;
  }
}

let opening = 0;
async function openFromHash() {
  const turn = ++opening;
  const id = location.hash.slice(1) || state.projects[0]?.id;
  if (!id) {
    state.project = null;
    $('#project').replaceChildren(h('section', { class: 'notice' }, h('h1', {}, '첫 프로젝트를 만들어 보세요'),
      h('p', {}, '무료 수정 횟수와 추가 금액을 정해 두면, 횟수를 넘은 요청부터 승인 링크를 보낼 수 있어요.')));
    return;
  }
  try {
    const project = await makerRequest(`/api/projects/${encodeURIComponent(id)}`);
    if (turn !== opening) return;
    generation += 1;
    state.project = project;
    mountProject();
    renderProject();
  } catch (error) {
    if (turn !== opening) return;
    state.project = null;
    $('#project').replaceChildren(h('section', { class: 'notice' }, h('h1', {}, '프로젝트를 열지 못했어요'), h('p', {}, error.message)));
  }
  renderList();
}

$('#new-project').addEventListener('click', () => {
  const form = dialogs.project.querySelector('form');
  if (!form.elements.studio.value) form.elements.studio.value = state.projects[0]?.studio ?? '';
  openDialog(dialogs.project);
});
document.querySelectorAll('[data-close]').forEach((button) => button.addEventListener('click', () => button.closest('dialog').close()));

dialogs.project.querySelector('form').addEventListener('submit', (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  submitting(form, async () => {
    const { name, studio, client, freeCount, fee, vatIncluded } = form.elements;
    const project = await post('/api/projects', {
      name: name.value, studio: studio.value, client: client.value,
      freeCount: freeCount.valueAsNumber, fee: fee.valueAsNumber, vatIncluded: vatIncluded.checked,
    });
    form.reset();
    dialogs.project.close();
    await refreshList();
    location.hash = project.id;
  });
});

dialogs.cancel.querySelector('form').addEventListener('submit', (event) => {
  event.preventDefault();
  submitting(event.currentTarget, async () => {
    const { projectId, seq } = state.cancelling;
    accept(await post(revisionPath(projectId, seq, 'cancel')));
    dialogs.cancel.close();
    await reload();
  });
});

dialogs.link.addEventListener('close', () => {
  dialogs.link.querySelector('textarea').value = '';
  $('#preview').removeAttribute('href');
});

$('#copy').addEventListener('click', async () => {
  const text = dialogs.link.querySelector('textarea');
  try {
    await navigator.clipboard.writeText(text.value);
    $('#copy').textContent = '복사했어요';
    setTimeout(() => { $('#copy').textContent = '메시지 복사'; }, 2000);
  } catch {
    text.select();
    dialogs.link.querySelector('[role=alert]').textContent = '자동으로 복사하지 못했어요. 선택된 글을 직접 복사해 주세요.';
  }
});

$('#logout').addEventListener('click', async () => {
  try {
    await post('/api/logout');
    location.replace('/login.html');
  } catch (error) {
    toast(error.message);
  }
});

window.addEventListener('hashchange', openFromHash);
setInterval(poll, REFRESH_MS);

try {
  await makerRequest('/api/session');
  await refreshList();
  await openFromHash();
} catch (error) {
  $('#project').replaceChildren(h('p', { class: 'error' }, error.message));
}
