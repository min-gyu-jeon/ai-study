const number = new Intl.NumberFormat('ko-KR');
const day = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit' });

export const FIELDS = [
  ['date', '날짜'], ['item', '항목'], ['income', '수입'], ['expense', '지출'], ['balance', '잔액'], ['memo', '메모'],
];
export const MONEY = new Set(['income', 'expense', 'balance']);
export const fieldName = (key) => FIELDS.find(([name]) => name === key)?.[1] ?? key;

export const won = (amount) => (amount === null || amount === undefined ? '알 수 없음' : `${number.format(amount)}원`);
export const dateTime = (iso) => day.format(new Date(iso));

/** 검산 줄의 모양. 문제 있음, 검산 맞음, 직접 확인, 검산할 수 없음 중 하나다. */
export function chainState(row) {
  if (row.issues?.length) return 'broken';
  if (row.verified) return 'linked';
  return row.checked ? 'checked' : 'open';
}
export const CHAIN_TEXT = { broken: '확인 필요', linked: '검산 맞음', checked: '직접 확인함', open: '검산할 수 없음' };

/** 제안을 적용하는 버튼의 글. 검산 제안은 금액이고, 다른 모델의 제안은 읽은 글자다. */
export const fixText = (issue) => (issue.code === 'READERS_DIFFER'
  ? `‘${issue.suggestion}’로 바꾸기`
  : `${fieldName(issue.field)}을 ${issue.suggestion}원으로 고치기`);

/** 서버에 보낼 칸만 고른다. 서버가 계산한 값은 보내지 않는다. */
export const toPayload = (row) => ({
  date: row.date, item: row.item, income: row.income, expense: row.expense, balance: row.balance, memo: row.memo,
  doubts: [...row.doubts], checked: row.checked, alternatives: { ...row.alternatives },
});
export const emptyRow = () => ({ date: '', item: '', income: '', expense: '', balance: '', memo: '', doubts: [], checked: false, alternatives: {} });

/** 칸을 고치면 그 칸에 대한 모델들의 의심은 풀고, 줄 전체의 확인은 다시 받는다. */
export function editRow(row, field, value) {
  const { [field]: _, ...alternatives } = row.alternatives;
  return { ...row, [field]: value, checked: false, doubts: row.doubts.filter((name) => name !== field), alternatives };
}

/** 현재 줄 다음에 있는 확인할 줄. 끝까지 없으면 처음부터 찾는다. 없으면 -1. */
export function nextIssue(rows, current) {
  for (let step = 1; step <= rows.length; step += 1) {
    const index = (current + step + rows.length) % rows.length;
    if (rows[index].issues?.length) return index;
  }
  return -1;
}

export function summaryText(ledger) {
  if (ledger.status === 'READING') return '읽는 중';
  if (ledger.status === 'FAILED') return '읽지 못함';
  const { rows, needsReview } = ledger.summary;
  return needsReview ? `${rows}줄 중 ${needsReview}줄 확인 필요` : `${rows}줄, 확인할 곳 없음`;
}

/** 운영체제에서 쓸 수 없는 글자를 뺀 파일 이름. */
export const fileName = (title) => `${title.replace(/[\\/:*?"<>|\u0000-\u001f]/g, ' ').trim() || '장부'}.xlsx`;
