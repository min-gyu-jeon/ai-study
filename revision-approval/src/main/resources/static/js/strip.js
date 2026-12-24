import { h } from './dom.js';
import { stripSlots, won } from './format.js';

const clip = (kind, text, label) => h('li', { class: `clip ${kind}`, 'aria-label': label }, h('span', { 'aria-hidden': 'true' }, text));

/** 무료로 쓴 수정, 남은 무료, 유료 수정을 편집 타임라인처럼 이어 보여 준다. */
export function revisionStrip(freeCount, revisions, current) {
  const { free, empty, hidden, paid } = stripSlots(freeCount, revisions);
  const kind = (revision, base) => base + (revision.seq === current ? ' current' : '');
  const freeTrack = h('ol', { class: 'track', 'aria-label': `무료 수정 ${freeCount}회 중 ${free.length}회 사용` },
    free.map((revision) => clip(kind(revision, 'free'), `${revision.seq}번째`, `${revision.seq}번째 수정, 무료`)),
    Array.from({ length: empty }, () => clip('empty', '남음', '남은 무료 수정')),
    hidden > 0 && clip('empty', `+${hidden}`, `남은 무료 수정 ${hidden}회 더`));
  const paidTrack = h('ol', { class: 'track', 'aria-label': `추가 수정 ${paid.length}건` },
    paid.map((revision) => clip(
      kind(revision, revision.status === 'APPROVED' ? 'paid approved' : 'paid'),
      `${revision.seq}번째`,
      `${revision.seq}번째 수정, 추가 비용 ${won(revision.amount)}, ${revision.status === 'APPROVED' ? '승인됨' : '승인 전'}`,
    )));
  return h('div', { class: 'strip' },
    freeCount > 0 && h('div', { class: 'span' }, h('p', {}, `무료 ${freeCount}회 중 ${free.length}회 사용`), freeTrack),
    paid.length > 0 && h('div', { class: 'span extra' }, h('p', {}, '여기부터 추가 비용'), paidTrack));
}
