import assert from 'node:assert/strict';
import test from 'node:test';
import { date, linkMessage, settlement, statusText, stripSlots, won } from '../../main/resources/static/js/format.js';

const item = (seq, status, amount = 0, extra = {}) => ({ seq, status, amount, excluded: false, ...extra });

test('띠에는 유효하고 횟수에 드는 요청만 나온다', () => {
  const slots = stripSlots(3, [item(1, 'FREE'), item(2, 'FREE', 0, { excluded: true }), item(3, 'CANCELLED'), item(4, 'DECLINED', 5), item(5, 'PENDING', 5)]);
  assert.deepEqual(slots.free.map((r) => r.seq), [1]);
  assert.deepEqual(slots.paid.map((r) => r.seq), [5]);
  assert.equal(slots.empty, 2);
});
test('남은 무료 횟수가 많으면 나머지를 숫자로 줄인다', () => {
  const slots = stripSlots(100, []);
  assert.equal(slots.empty + slots.hidden, 100);
  assert.equal(slots.empty, 8);
});
test('정산은 승인된 금액만 더하고 부가세는 원 미만을 버린다', () => {
  const revisions = [item(1, 'APPROVED', 50005), item(2, 'PENDING', 70000), item(3, 'DECLINED', 90000)];
  assert.deepEqual([settlement({ vatIncluded: false, revisions }).tax, settlement({ vatIncluded: false, revisions }).total], [5000, 55005]);
  assert.equal(settlement({ vatIncluded: true, revisions }).total, 50005);
});
test('만료된 링크는 새 링크가 필요하다고 알린다', () => {
  const revision = item(1, 'PENDING', 1, { linkCreatedAt: '2026-01-01T00:00:00Z', linkExpiresAt: '2026-01-15T00:00:00Z' });
  assert.match(statusText(revision, Date.parse('2026-01-15T00:00:00Z')), /새 링크/);
  assert.match(statusText(revision, Date.parse('2026-01-14T00:00:00Z')), /아직 열지 않음/);
});
test('날짜는 보는 사람의 시간대와 관계없이 한국 날짜다', () => {
  assert.equal(date('2026-12-24'), '12월 24일');
  assert.equal(date('2026-12-23T15:30:00Z'), '12월 24일');
});
test('안내 문구에 금액과 링크가 들어간다', () => {
  const text = linkMessage({ studio: '가', name: '나', freeCount: 0, vatIncluded: true }, item(1, 'PENDING', 50000), 'https://x/#t');
  assert.ok(text.includes(won(50000)) && text.endsWith('https://x/#t') && !text.includes('무료'));
});
