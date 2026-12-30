import assert from 'node:assert/strict';
import test from 'node:test';
import { amountsText, chainState, editRow, emptyRow, fileName, fixText, headline, nextIssue, onePhoto, otherAmounts, summaryText, toPayload } from '../../main/resources/static/js/format.js';

const row = (issues = 0, extra = {}) => ({ ...emptyRow(), issues: Array(issues).fill({ code: 'DOUBT' }), verified: false, ...extra });

test('문제가 있으면 검산이 맞아도 선이 끊긴다', () => {
  assert.equal(chainState(row(1, { verified: true })), 'broken');
  assert.equal(chainState(row(0, { verified: true })), 'linked');
  assert.equal(chainState(row(0, { checked: true })), 'checked');
  assert.equal(chainState(row()), 'open');
});
test('칸을 고치면 그 칸의 표시만 풀고 줄 확인은 취소한다', () => {
  const edited = editRow(row(0, { doubts: ['date', 'income'], checked: true, alternatives: { income: '6', item: '빵' } }), 'income', '5');
  assert.deepEqual([edited.income, edited.doubts, edited.checked, edited.alternatives], ['5', ['date'], false, { item: '빵' }]);
});
test('다음 확인할 줄은 끝에서 처음으로 돌아가고 없으면 -1이다', () => {
  const rows = [row(1), row(), row(1)];
  assert.deepEqual([nextIssue(rows, -1), nextIssue(rows, 0), nextIssue(rows, 2)], [0, 2, 0]);
  assert.equal(nextIssue([row()], 0), -1);
  assert.equal(nextIssue([], -1), -1);
});
test('서버가 계산한 값은 다시 보내지 않는다', () => {
  assert.deepEqual(Object.keys(toPayload(row(1, { key: 3 }))), ['date', 'item', 'income', 'expense', 'balance', 'memo', 'doubts', 'checked', 'alternatives']);
});
test('검산 제안과 다른 모델의 제안을 구분해 적는다', () => {
  assert.equal(fixText({ code: 'BALANCE_MISMATCH', field: 'expense', suggestion: '91,450' }), '지출을 91,450원으로 고치기');
  assert.equal(fixText({ code: 'READERS_DIFFER', field: 'item', suggestion: '버터' }), '‘버터’로 바꾸기');
});
test('검산하지 못한 줄이 있으면 확인할 곳이 없다고 하지 않는다', () => {
  assert.equal(headline({ rows: 5, needsReview: 2, unverified: 3 }), '2줄을 확인해 주세요');
  assert.equal(headline({ rows: 5, needsReview: 0, unverified: 3 }), '3줄은 검산하지 못했어요');
  assert.equal(headline({ rows: 5, needsReview: 0, unverified: 0 }), '확인할 곳이 없어요');
  assert.equal(headline({ rows: 0, needsReview: 0, unverified: 0 }), '줄이 없어요');
});
test('수입과 지출을 둘 다 다르게 읽었으면 두 칸을 함께 바꾼다', () => {
  const differ = { code: 'READERS_DIFFER', field: 'expense' };
  const swapped = row(0, { issues: [differ], alternatives: { income: '', expense: '10,000' } });
  assert.deepEqual(otherAmounts(swapped), { income: '', expense: '10,000' });
  assert.equal(amountsText(otherAmounts(swapped)), '‘지출 10,000’이 맞아요');
  assert.equal(otherAmounts(row(0, { issues: [differ], alternatives: { expense: '10,000' } })), null);
  assert.equal(otherAmounts(row(0, { issues: [differ], alternatives: { income: '', expense: '' } })), null);
  assert.equal(otherAmounts(row(0, { alternatives: { income: '', expense: '10,000' } })), null);
});
test('사진을 여러 장 놓으면 첫 장만 쓰지 않고 알린다', () => {
  assert.equal(onePhoto(['a']), 'a');
  assert.throws(() => onePhoto(['a', 'b', 'c']), /3장 중 한 장만/);
});
test('목록 문구와 파일 이름', () => {
  assert.equal(summaryText({ status: 'READY', summary: { rows: 12, needsReview: 2 } }), '12줄 중 2줄 확인 필요');
  assert.equal(summaryText({ status: 'READY', summary: { rows: 12, needsReview: 0, unverified: 3 } }), '12줄 중 3줄 검산 못 함');
  assert.equal(summaryText({ status: 'READY', summary: { rows: 12, needsReview: 0, unverified: 0 } }), '12줄, 확인할 곳 없음');
  assert.equal(fileName('12월/장부: "본점"'), '12월 장부   본점.xlsx');
  assert.equal(fileName('??'), '장부.xlsx');
});
