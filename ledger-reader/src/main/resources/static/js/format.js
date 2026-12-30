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

/** 두 모델이 수입과 지출을 모두 다르게 읽었으면 함께 바꿀 값. 한 칸씩 바꾸면 양쪽에 다 적히므로 묶어서 바꾼다. */
export function otherAmounts(row) {
  const { income, expense } = row.alternatives;
  const both = income !== undefined && expense !== undefined && (income || expense);
  return both && row.issues.some((issue) => issue.code === 'READERS_DIFFER' && MONEY.has(issue.field)) ? { income, expense } : null;
}
export const amountsText = ({ income, expense }) =>
  `‘${[income && `수입 ${income}`, expense && `지출 ${expense}`].filter(Boolean).join(', ')}’이 맞아요`;

/** 한 장부에는 사진 한 장만 넣는다. 여러 장이면 첫 장만 몰래 쓰지 않고 알린다. */
export function onePhoto(files) {
  if (files.length > 1) throw new Error(`사진은 한 장씩 올릴 수 있어요. ${files.length}장 중 한 장만 골라 주세요.`);
  return files[0];
}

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
  const { rows, needsReview, unverified } = ledger.summary;
  if (needsReview) return `${rows}줄 중 ${needsReview}줄 확인 필요`;
  return unverified ? `${rows}줄 중 ${unverified}줄 검산 못 함` : `${rows}줄, 확인할 곳 없음`;
}

/** 검토 화면의 제목. 검산하지 못한 줄은 맞다는 근거가 없으므로 확인할 곳이 없다고 하지 않는다. */
export function headline({ rows, needsReview, unverified }) {
  if (needsReview) return `${needsReview}줄을 확인해 주세요`;
  if (unverified) return `${unverified}줄은 검산하지 못했어요`;
  return rows ? '확인할 곳이 없어요' : '줄이 없어요';
}

/** 운영체제에서 쓸 수 없는 글자를 뺀 파일 이름. */
export const fileName = (title) => `${title.replace(/[\\/:*?"<>|\u0000-\u001f]/g, ' ').trim() || '장부'}.xlsx`;
