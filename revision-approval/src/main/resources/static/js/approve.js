import { request } from './api.js';
import { $, h, submitting } from './dom.js';
import { date, dateTime, vat, won } from './format.js';
import { revisionStrip } from './strip.js';

const root = $('main');
const token = location.hash.slice(1);
const headers = { 'X-Approval-Token': token };

function notice(title, text) {
  document.title = title;
  root.replaceChildren(h('section', { class: 'notice' }, h('h1', { tabindex: '-1' }, title), h('p', {}, text)));
}

function fail(error) {
  if (error.status === 404) notice('열 수 없는 링크예요', '제작사가 새 링크를 보냈거나 요청을 취소했을 수 있어요. 가장 최근에 받은 링크를 열거나 제작사에 문의해 주세요.');
  else if (error.status === 410) notice('확인 기간이 끝난 링크예요', '제작사에 새 링크를 보내 달라고 요청해 주세요.');
  else notice('내용을 불러오지 못했어요', error.message);
}

function history(approval) {
  if (!approval.history.length) return null;
  return h('details', { class: 'history' },
    h('summary', {}, `이전 수정 ${approval.history.length}건 보기`),
    h('ol', {}, approval.history.map((item) => h('li', {},
      h('span', { class: 'when' }, `${item.seq}번째, ${date(item.requestedOn)}`),
      h('span', { class: 'what' }, item.description),
      h('span', { class: 'cost' }, item.excluded ? '횟수 제외' : item.amount ? won(item.amount) : '무료')))));
}

function decisionForm(approval) {
  const send = (decision) => submitting(form, async () => {
    if (!form.elements.name.value.trim()) {
      form.elements.name.focus();
      throw new Error('확인하는 분의 이름을 적어 주세요.');
    }
    try {
      show(await request('/api/public/approval/decision', {
        method: 'POST', headers,
        body: { decision, name: form.elements.name.value, note: form.elements.note.value, amount: approval.amount },
      }), true);
    } catch (error) {
      if (error.status === 404 || error.status === 410) fail(error);
      else if (error.code === 'ALREADY_DECIDED') await load();
      else throw error;
    }
  });
  const form = h('form', { class: 'decision', novalidate: true, onsubmit: (event) => { event.preventDefault(); send('APPROVE'); } },
    h('label', {}, '확인하는 분', h('input', { name: 'name', maxlength: 40, autocomplete: 'name', required: true })),
    h('label', {}, '전할 말 (선택)', h('textarea', { name: 'note', maxlength: 300, rows: 2 })),
    h('p', { class: 'error', role: 'alert' }),
    h('button', { class: 'primary', type: 'submit' }, `${won(approval.amount)} 승인하기`),
    h('button', { class: 'plain', type: 'button', onclick: () => send('DECLINE') }, '승인하지 않기'),
    h('p', { class: 'hint' }, `지금 결제되지 않아요. 승인 내용은 제작사의 정산 내역에 남습니다. ${date(approval.expiresAt)}까지 답할 수 있어요.`));
  return form;
}

function result(approval) {
  const approved = approval.status === 'APPROVED';
  return h('section', { class: `result ${approved ? 'yes' : 'no'}` },
    h('h2', { tabindex: '-1' }, approved ? `${won(approval.amount)}을 승인했어요` : '승인하지 않았어요'),
    h('p', {}, `${approval.decidedBy} 님, ${dateTime(approval.decidedAt)}`),
    approval.note && h('p', { class: 'note' }, approval.note),
    h('p', { class: 'hint' }, approved ? `${approval.studio}에서 이 내용을 확인하고 작업을 진행합니다.` : `추가 비용은 발생하지 않아요. 이 수정은 ${approval.studio}와 다시 상의해 주세요.`));
}

function show(approval, moveFocus = false) {
  document.title = `${approval.project} ${approval.seq}번째 수정 확인`;
  const usedUp = approval.freeCount > 0
    && approval.history.filter((item) => item.status === 'FREE' && !item.excluded).length >= approval.freeCount;
  root.replaceChildren(
    h('header', { class: 'request' },
      h('p', { class: 'from' }, `${approval.studio}에서 ${approval.client}에 보낸 확인 요청`),
      h('h1', {}, `${approval.project} ${approval.seq}번째 수정`),
      h('blockquote', {}, approval.description),
      h('p', { class: 'price' }, h('strong', {}, won(approval.amount)), h('span', {}, `추가 비용, ${vat(approval.vatIncluded)}`))),
    h('section', { class: 'why' },
      h('h2', {}, usedUp ? `계약에 포함된 무료 수정 ${approval.freeCount}회를 모두 사용했어요` : '추가 비용이 있는 수정이에요'),
      revisionStrip(approval.freeCount, [...approval.history, approval], approval.seq),
      history(approval)),
    approval.status === 'PENDING' ? decisionForm(approval) : result(approval));
  if (moveFocus) root.querySelector('.result h2')?.focus();
}

async function load() {
  if (!token) {
    notice('링크가 완전하지 않아요', '제작사에서 받은 링크를 끝까지 복사해 다시 열어 주세요.');
    return;
  }
  try {
    show(await request('/api/public/approval', { headers }));
  } catch (error) {
    fail(error);
  }
}

window.addEventListener('hashchange', () => location.reload());
load();
