import { download, request } from './api.js';
import { $, fill, h } from './dom.js';
import {
  CHAIN_TEXT, FIELDS, MONEY, amountsText, chainState, editRow, emptyRow, fileName, fixText, headline, nextIssue, otherAmounts, toPayload, won,
} from './format.js';

const id = new URLSearchParams(location.search).get('id') ?? '';
const base = `/api/ledgers/${encodeURIComponent(id)}`;
const SAVE_DELAY = 500;
const POLL_DELAY = 1500;

const state = { ledger: null, rows: [], edits: 0, saved: 0, saving: null, conflict: false, current: -1 };
const views = new Map();
let saveTimer;
let pollTimer;
let showing = 0;

function say(text, isError = false) {
  $('#save-state').textContent = text;
  $('#save-state').classList.toggle('error', isError);
}

/* 저장: 한 번에 하나만 보내고, 보내는 동안 고친 내용은 이어서 보낸다. */
const isDirty = () => state.edits !== state.saved;

function changed() {
  state.edits += 1;
  clearTimeout(saveTimer);
  // 고친 뒤에는 이전 검산의 제안이 맞지 않을 수 있어, 새 검산이 올 때까지 누르지 못하게 한다.
  document.querySelectorAll('.notes button').forEach((button) => { button.disabled = true; });
  if (state.conflict) return;
  say('저장 전');
  saveTimer = setTimeout(() => save().catch(() => {}), SAVE_DELAY);
}

async function sendChanges() {
  while (isDirty()) {
    const sent = state.edits;
    say('저장 중');
    const { title, year, openingBalance, version } = state.ledger;
    const saved = await request(base, {
      method: 'PUT', body: { version, title, year, openingBalance, rows: state.rows.map(toPayload) },
    });
    state.saved = sent;
    state.ledger.version = saved.version;
    if (sent === state.edits) accept(saved);
  }
  say('저장됨');
}

function save() {
  clearTimeout(saveTimer);
  if (state.conflict) return Promise.reject(new Error('다른 창에서 먼저 고친 장부입니다.'));
  if (!$('#year').value || !$('#year').validity.valid) {
    say('연도를 2000에서 2100 사이로 입력해야 저장돼요.', true);
    return Promise.reject(new Error('연도를 확인해 주세요.'));
  }
  state.saving ??= sendChanges().catch((error) => {
    state.conflict = error.status === 409;
    if (state.conflict) showConflict();
    else say(`저장하지 못했어요. ${error.message}`, true);
    throw error;
  }).finally(() => { state.saving = null; });
  return state.saving;
}

function showConflict() {
  say('', true);
  fill($('#save-state'), '다른 창에서 이 장부를 먼저 고쳤어요. ',
    h('button', { class: 'plain', type: 'button', onclick: overwrite }, '이 창 내용으로 저장'),
    h('button', { class: 'plain', type: 'button', onclick: () => { state.saved = state.edits; location.reload(); } }, '다른 창 내용 불러오기'));
}

async function overwrite() {
  try {
    state.ledger.version = (await request(base)).version;
    state.conflict = false;
    await save();
  } catch (error) {
    if (!state.conflict) say(`저장하지 못했어요. ${error.message}`, true);
  }
}

/** 서버의 검산 결과를 받는다. 입력 칸은 그대로 두고 표시만 바꾼다. */
function accept(saved) {
  state.ledger = saved;
  saved.rows.forEach((row, index) => { state.rows[index] = { ...row, key: state.rows[index].key }; });
  state.rows.forEach(annotate);
  showSummary();
}

/* 표 */
let nextKey = 0;
const withKey = (row) => ({ ...row, key: ++nextKey });
const indexOf = (key) => state.rows.findIndex((row) => row.key === key);

function change(key, field, value) {
  const index = indexOf(key);
  state.rows[index] = { ...editRow(state.rows[index], field, value) };
  changed();
}

function focusRow(index, field) {
  const view = views.get(state.rows[index]?.key);
  if (!view) return;
  view.inputs[field].focus();
  view.line.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
}

function insertAfter(key) {
  const index = key === null ? state.rows.length : indexOf(key) + 1;
  const row = withKey({ ...emptyRow(), issues: [], verified: false });
  state.rows.splice(index, 0, row);
  const view = rowView(row);
  const before = views.get(state.rows[index + 1]?.key)?.line ?? null;
  $('#rows').insertBefore(view.line, before);
  $('#rows').insertBefore(view.notes, before);
  annotate(row);
  changed();
  focusRow(index, 'date');
}

function remove(key) {
  const index = indexOf(key);
  const [row] = state.rows.splice(index, 1);
  const view = views.get(key);
  view.line.remove();
  view.notes.remove();
  views.delete(key);
  changed();
  fill($('#undo'), `${row.item || '빈 줄'} 줄을 지웠어요. `, h('button', {
    class: 'plain', type: 'button', onclick: () => {
      state.rows.splice(Math.min(index, state.rows.length), 0, row);
      renderRows();
      changed();
      fill($('#undo'));
      focusRow(indexOf(row.key), 'item');
    },
  }, '되돌리기'));
  (state.rows[index] ?? state.rows[index - 1]) && focusRow(Math.min(index, state.rows.length - 1), 'item');
}

/** 사진과 비교해 맞다고 확인한다. 다시 고치면 확인은 풀린다. */
function confirmRow(key, field) {
  const index = indexOf(key);
  state.rows[index] = { ...state.rows[index], checked: true };
  views.get(key).inputs[field].focus();
  changed();
  save().catch(() => {});
}

function rowView(row) {
  const inputs = {};
  const { key } = row;
  const cells = FIELDS.map(([field, name]) => {
    const input = h('input', {
      name: field, 'aria-label': name, autocomplete: 'off', maxlength: field === 'memo' ? 500 : field === 'item' ? 200 : 40,
      inputmode: MONEY.has(field) ? 'numeric' : null,
      oninput: (event) => change(key, field, event.target.value),
      onfocus: () => select(key),
      onkeydown: (event) => {
        if (event.key !== 'Enter' || event.isComposing) return;
        event.preventDefault();
        const next = indexOf(key) + (event.shiftKey ? -1 : 1);
        if (state.rows[next]) focusRow(next, field);
      },
    });
    input.value = row[field];
    inputs[field] = input;
    return h('td', { class: `${field}${MONEY.has(field) ? ' money' : ''}`, 'data-name': name }, input);
  });
  const chain = h('td', { class: 'chain' }, h('span', { class: 'sr' }));
  const confirmButton = h('button', { class: 'plain confirm', type: 'button', hidden: true, 'aria-label': '사진과 같다고 확인', title: '사진과 같다고 확인', onclick: () => confirmRow(key, 'item') }, '✓');
  const line = h('tr', {}, chain, cells, h('td', { class: 'tools' },
    confirmButton,
    h('button', { class: 'plain', type: 'button', 'aria-label': '아래에 줄 넣기', title: '아래에 줄 넣기', onclick: () => insertAfter(key) }, '+'),
    h('button', { class: 'plain', type: 'button', 'aria-label': '이 줄 지우기', title: '이 줄 지우기', onclick: () => remove(key) }, '×')));
  const notes = h('tr', { class: 'notes', hidden: true }, h('td', { colspan: 8 }));
  const view = { line, notes, inputs, chain, confirmButton };
  views.set(key, view);
  return view;
}

function annotate(row) {
  const view = views.get(row.key);
  const kind = chainState(row);
  view.line.dataset.state = kind;
  view.chain.firstChild.textContent = CHAIN_TEXT[kind];
  view.chain.title = CHAIN_TEXT[kind];
  const flagged = new Set(row.issues.map((issue) => issue.field));
  for (const [field] of FIELDS) {
    const input = view.inputs[field];
    input.classList.toggle('flag', flagged.has(field));
    if (flagged.has(field)) {
      input.setAttribute('aria-invalid', 'true');
      input.setAttribute('aria-describedby', `note-${row.key}`);
    } else {
      input.removeAttribute('aria-invalid');
      input.removeAttribute('aria-describedby');
    }
  }
  view.confirmButton.hidden = !row.unverified;
  const isTotal = row.issues.some((issue) => issue.code === 'TOTAL_ROW');
  const amounts = otherAmounts(row);
  const canConfirm = row.issues.length > 0 && !row.issues.some((issue) => issue.code.startsWith('INVALID_'));
  const cell = view.notes.firstChild;
  const hadFocus = cell.contains(document.activeElement);
  cell.id = `note-${row.key}`;
  view.notes.hidden = !row.issues.length;
  fill(cell,
    row.issues.map((issue) => h('p', {}, issue.message)),
    h('div', { class: 'actions' },
      isTotal && h('button', { class: 'fix', type: 'button', onclick: () => { remove(row.key); save().catch(() => {}); } }, '이 줄 지우기'),
      amounts && h('button', {
        class: 'fix', type: 'button', onclick: () => {
          for (const [field, value] of Object.entries(amounts)) {
            view.inputs[field].value = value;
            change(row.key, field, value);
          }
          view.inputs[amounts.income ? 'income' : 'expense'].focus();
          save().catch(() => {});
        },
      }, amountsText(amounts)),
      row.issues.filter((issue) => issue.suggestion
        && !(amounts && issue.code === 'READERS_DIFFER' && issue.field in amounts)).map((issue) => h('button', {
        class: 'fix', type: 'button', onclick: () => {
          view.inputs[issue.field].value = issue.suggestion;
          view.inputs[issue.field].focus();
          change(row.key, issue.field, issue.suggestion);
          save().catch(() => {});
        },
      }, fixText(issue))),
      canConfirm && h('button', {
        class: 'plain', type: 'button', onclick: () => confirmRow(row.key, row.issues[0].field),
      }, isTotal ? '합계가 아니라 거래예요' : '사진과 같아요')));
  if (hadFocus && !row.issues.length) view.inputs.item.focus();
}

function renderRows() {
  views.clear();
  fill($('#rows'), state.rows.map((row) => {
    const view = rowView(row);
    return [view.line, view.notes];
  }).flat());
  state.rows.forEach(annotate);
}

/* 사진: 확대했을 때 고치는 줄 근처가 보이게 따라간다. 줄 위치는 순서로 어림한 것이다. */
function select(key) {
  const index = indexOf(key);
  state.current = index;
  document.querySelector('tr.current')?.classList.remove('current');
  views.get(key).line.classList.add('current');
  const frame = $('#frame');
  if (!frame.classList.contains('zoomed')) return;
  const portion = (index + 1) / (state.rows.length + 1);
  frame.scrollTo({ top: portion * frame.scrollHeight - frame.clientHeight / 2, behavior: 'smooth' });
}

$('#zoom').addEventListener('click', () => {
  const zoomed = $('#frame').classList.toggle('zoomed');
  $('#zoom').textContent = zoomed ? '사진 전체 보기' : '사진 확대';
  if (zoomed && state.rows[state.current]) select(state.rows[state.current].key);
});

/* 화면 */
function showSummary() {
  const { summary } = state.ledger;
  const left = summary.needsReview;
  $('#headline').textContent = headline(summary);
  $('#verified').textContent = `${summary.rows}줄 중 ${summary.verified}줄은 잔액 계산이 맞아요.`;
  fill($('#sums'), [['수입 합계', summary.income], ['지출 합계', summary.expense], ['마지막 잔액', summary.lastBalance]]
    .map(([name, value]) => h('div', {}, h('dt', {}, name), h('dd', {}, won(value)))));
  $('#next').hidden = !left;
  $('#export').className = left ? 'secondary' : 'primary';
  $('#export-hint').textContent = summary.blocked
    ? `읽을 수 없는 칸이 있거나 합계로 보이는 줄이 ${summary.blocked}개 있어요. 고치거나 지운 뒤 저장할 수 있어요.`
    : [left && '확인하지 않은 칸은 엑셀에 노란색으로 표시돼요.',
      summary.unverified && `잔액이 없거나 앞 잔액을 몰라 검산하지 못한 줄이 ${summary.unverified}개 있어요. 사진과 같으면 그 줄의 ✓를 눌러 주세요. 누르지 않으면 엑셀에 ‘검산 못 함’으로 적혀요.`,
    ].filter(Boolean).join(' ');
}

/** 읽을 때 생긴 안내. 줄을 고쳐도 남고, 확인했다고 눌러야 사라진다. */
function showNotice() {
  $('#notice').hidden = !state.ledger.error;
  $('#notice p').textContent = state.ledger.error ?? '';
  $('#restore').hidden = state.ledger.status !== 'READY' || !state.ledger.restorable;
}

function show(ledger) {
  clearTimeout(pollTimer);
  showing += 1;
  $('#review').inert = false;
  state.ledger = ledger;
  document.title = `${ledger.title} - 손글씨 장부 읽기`;
  $('#title').textContent = ledger.title;
  const reading = ledger.status === 'READING';
  $('#reading').hidden = !reading;
  $('#failed').hidden = ledger.status !== 'FAILED';
  $('#review').hidden = ledger.status !== 'READY';
  $('#reread').hidden = reading;
  showNotice();
  $('#photo').src ||= `${base}/photo`;
  if (reading) {
    const drafted = ledger.draft.length > 0;
    $('#reading-title').textContent = drafted ? '초안을 먼저 보여 드려요' : '사진을 읽고 있어요';
    $('#progress').textContent = ledger.progress ? `꼼꼼히 다시 읽는 중이에요. ${ledger.progress}줄 읽었어요.`
      : drafted ? '더 큰 모델이 꼼꼼히 다시 읽고, 두 결과가 다른 칸을 표시해요. 10초 안팎이 걸려요.' : '사진을 살펴보고 있어요.';
    $('#cancel').textContent = drafted ? '기다리지 않고 초안으로 시작' : '그만 읽기';
    $('#draft').hidden = !drafted;
    if (drafted && !$('#draft tbody').rows.length) {
      fill($('#draft tbody'), ledger.draft.map((row) => h('tr', {}, FIELDS.map(([field, name]) =>
        h('td', { class: MONEY.has(field) ? 'money' : null, 'data-name': name }, row[field])))));
    }
    pollTimer = setTimeout(poll, POLL_DELAY);
  } else if (ledger.status === 'FAILED') {
    $('#failed-text').textContent = ledger.error;
  } else {
    fill($('#draft tbody'));
    state.rows = ledger.rows.map(withKey);
    state.edits = 0;
    state.saved = 0;
    state.conflict = false;
    state.current = -1;
    fill($('#undo'));
    $('#year').value = ledger.year;
    $('#opening').value = ledger.openingBalance;
    renderRows();
    showSummary();
    say('저장됨');
  }
}

/** 응답을 기다리는 동안 취소 등으로 화면이 바뀌었으면 늦은 응답은 버린다. */
async function poll() {
  const turn = showing;
  try {
    const ledger = await request(base);
    if (turn === showing) show(ledger);
  } catch (error) {
    if (turn !== showing) return;
    $('#progress').textContent = error.message;
    if (error.status !== 404) pollTimer = setTimeout(poll, POLL_DELAY * 2);
  }
}

const act = (selector, action) => $(selector).addEventListener('click', async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await action();
  } catch (error) {
    if (!$('#save-state').classList.contains('error')) say(error.message, true);
  } finally {
    button.disabled = false;
  }
});

act('#cancel', async () => show(await request(`${base}/cancel`, { method: 'POST' })));
const reread = async () => show(await request(`${base}/read`, { method: 'POST' }));
act('#retry', reread);
act('#reread', async () => {
  if (!confirm('사진을 처음부터 다시 읽을까요? 다 읽으면 새로 읽은 표로 바뀝니다. 지금 표는 하나 보관되어 ‘이전 표로 바꾸기’로 되돌릴 수 있습니다.')) return;
  $('#review').inert = true;
  try {
    if (state.ledger.status === 'READY' && (isDirty() || state.saving)) await save();
    await reread();
  } finally {
    $('#review').inert = false;
  }
});
const settle = async () => { if (isDirty() || state.saving) await save(); };
act('#restore', async () => {
  $('#review').inert = true;
  try {
    await settle();
    show(await request(`${base}/restore`, { method: 'POST', body: { version: state.ledger.version } }));
  } finally {
    $('#review').inert = false;
  }
});
act('#dismiss', async () => {
  $('#review').inert = true;
  try {
    await settle();
    const { version, error } = await request(`${base}/notice?version=${state.ledger.version}`, { method: 'DELETE' });
    Object.assign(state.ledger, { version, error });
    showNotice();
  } finally {
    $('#review').inert = false;
  }
});
act('#delete', async () => {
  if (!confirm(`'${state.ledger.title}' 장부와 사진을 지울까요? 되돌릴 수 없습니다.`)) return;
  await request(base, { method: 'DELETE' });
  state.saved = state.edits;
  location.href = '/';
});
act('#export', async () => {
  await settle();
  const url = URL.createObjectURL(await download(`${base}/export?version=${state.ledger.version}`));
  h('a', { href: url, download: fileName(state.ledger.title) }).click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
});
$('#next').addEventListener('click', () => {
  const index = nextIssue(state.rows, state.current);
  if (index >= 0) focusRow(index, state.rows[index].issues[0].field);
});
$('#add').addEventListener('click', () => insertAfter(null));
$('#opening').addEventListener('input', (event) => { state.ledger.openingBalance = event.target.value; changed(); });
$('#year').addEventListener('input', (event) => {
  if (event.target.validity.valid && event.target.value) state.ledger.year = event.target.valueAsNumber;
  changed();
});
window.addEventListener('beforeunload', (event) => { if (isDirty()) event.preventDefault(); });

try {
  show(await request(base));
} catch (error) {
  $('#title').textContent = '장부를 열지 못했어요';
  $('#failed').hidden = false;
  $('#retry').hidden = true;
  $('#failed-text').textContent = error.message;
}
