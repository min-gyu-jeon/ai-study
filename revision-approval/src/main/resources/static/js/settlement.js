import { makerRequest } from './api.js';
import { $, fill, h } from './dom.js';
import { fullDate, settlement, vat, won } from './format.js';

const id = new URLSearchParams(location.search).get('project');
$('#print').addEventListener('click', () => window.print());
$('#back').href = id ? `/#${encodeURIComponent(id)}` : '/';

const table = (caption, rows, heading, last) => h('table', {}, h('caption', {}, caption),
  h('thead', {}, h('tr', {}, ['차례', '요청일', '수정 내용', heading, '금액'].map((text) => h('th', { scope: 'col' }, text)))),
  h('tbody', {}, rows.map((item) => h('tr', {},
    h('td', {}, `${item.seq}번째`), h('td', {}, fullDate(item.requestedOn)), h('td', { class: 'what' }, item.description),
    h('td', {}, last(item)), h('td', { class: 'cost' }, won(item.amount))))));

try {
  const project = await makerRequest(`/api/projects/${encodeURIComponent(id ?? '')}`);
  const { approved, supply, tax, total } = settlement(project);
  const free = project.revisions.filter((item) => item.status === 'FREE');
  const pending = project.revisions.filter((item) => item.status === 'PENDING');
  document.title = `${project.name} 추가 수정비 정산서`;
  fill($('#sheet'),
    h('h1', {}, '추가 수정비 정산서'),
    h('dl', { class: 'facts' }, [
      ['프로젝트', project.name], ['고객사', project.client], ['제작사', project.studio],
      ['계약 조건', `무료 수정 ${project.freeCount}회, 이후 1회 ${won(project.fee)} (${vat(project.vatIncluded)})`],
      ['작성일', fullDate(new Date().toISOString())],
    ].map(([name, value]) => h('div', {}, h('dt', {}, name), h('dd', {}, value)))),
    approved.length
      ? table('고객이 승인한 추가 수정', approved, '승인', (item) => `${item.decidedBy}, ${fullDate(item.decidedAt)}`)
      : h('p', {}, '아직 고객이 승인한 추가 수정이 없습니다.'),
    h('dl', { class: 'sum' }, [
      ...(project.vatIncluded ? [] : [['공급가액', won(supply)], ['부가세 10%', won(tax)]]),
      ['청구 합계', won(total)],
    ].map(([name, value]) => h('div', {}, h('dt', {}, name), h('dd', {}, value)))),
    pending.length > 0 && table('승인 전 요청 (합계에 넣지 않음)', pending, '상태', () => '승인 전'),
    free.length > 0 && table('무료로 진행한 수정', free, '구분', (item) => (item.excluded ? '횟수 제외' : '무료')));
} catch (error) {
  $('#sheet').replaceChildren(h('h1', {}, '정산서를 열지 못했어요'), h('p', {}, error.message));
}
