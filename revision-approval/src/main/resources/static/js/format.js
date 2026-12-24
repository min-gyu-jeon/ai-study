const zone = 'Asia/Seoul';
const number = new Intl.NumberFormat('ko-KR');
const day = new Intl.DateTimeFormat('ko-KR', { timeZone: zone, month: 'long', day: 'numeric' });
const fullDay = new Intl.DateTimeFormat('ko-KR', { timeZone: zone, year: 'numeric', month: 'long', day: 'numeric' });
const moment = new Intl.DateTimeFormat('ko-KR', { timeZone: zone, month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit' });

export const won = (amount) => `${number.format(amount)}원`;
export const vat = (included) => (included ? '부가세 포함' : '부가세 별도');
export const dateTime = (iso) => moment.format(new Date(iso));
/** 'YYYY-MM-DD'는 시간대가 없는 날짜이므로 한국 시간 자정으로 읽는다. */
const parse = (value) => new Date(value.length === 10 ? `${value}T00:00:00+09:00` : value);
export const date = (value) => day.format(parse(value));
/** 보관하는 문서에는 연도까지 적는다. */
export const fullDate = (value) => fullDay.format(parse(value));

const FINISHED = new Set(['DECLINED', 'CANCELLED']);
export const isActive = (revision) => !FINISHED.has(revision.status);

/** 수정 횟수 띠에 그릴 칸을 만든다. 횟수에서 뺀 요청과 무효가 된 요청은 넣지 않는다. */
export function stripSlots(freeCount, revisions, maxEmpty = 8) {
  const counted = revisions.filter((revision) => isActive(revision) && !revision.excluded);
  const free = counted.filter((revision) => revision.status === 'FREE');
  const left = Math.max(0, freeCount - free.length);
  return {
    free,
    empty: Math.min(left, maxEmpty),
    hidden: Math.max(0, left - maxEmpty),
    paid: counted.filter((revision) => revision.status !== 'FREE'),
  };
}

/** 요청의 현재 상황을 한 문장으로 설명한다. */
export function statusText(revision, now = Date.now()) {
  switch (revision.status) {
    case 'FREE': return revision.excluded ? '횟수에서 뺀 수정' : '무료 수정';
    case 'APPROVED': return `${revision.decidedBy} 님이 ${dateTime(revision.decidedAt)}에 승인`;
    case 'DECLINED': return `${revision.decidedBy} 님이 ${dateTime(revision.decidedAt)}에 승인하지 않음`;
    case 'CANCELLED': return '취소한 요청';
    default:
      if (!revision.linkCreatedAt) return '아직 고객에게 보내지 않음';
      if (new Date(revision.linkExpiresAt) <= now) return '링크 기간이 끝남. 새 링크가 필요해요';
      if (revision.viewedAt) return `고객이 ${dateTime(revision.viewedAt)}에 확인함. 답변 대기 중`;
      return '링크를 만들었고 고객이 아직 열지 않음';
  }
}

/** 메신저에 그대로 붙여 넣을 안내 문구. */
export function linkMessage(project, revision, url) {
  const reason = project.freeCount > 0 ? `계약에 포함된 무료 수정 ${project.freeCount}회를 넘어 ` : '';
  return `안녕하세요, ${project.studio}입니다.\n`
    + `'${project.name}' ${revision.seq}번째 수정 요청 잘 받았습니다. `
    + `${reason}추가 비용 ${won(revision.amount)}(${vat(project.vatIncluded)})이 발생하는 작업이에요.\n`
    + `아래 링크에서 내용을 확인하고 승인해 주시면 바로 시작하겠습니다.\n${url}`;
}

/** 승인된 금액만 합산한다. 부가세 별도면 10%를 더하고 1원 미만은 버린다. */
export function settlement(project) {
  const approved = project.revisions.filter((revision) => revision.status === 'APPROVED');
  const supply = approved.reduce((sum, revision) => sum + revision.amount, 0);
  const tax = project.vatIncluded ? 0 : Math.floor(supply / 10);
  return { approved, supply, tax, total: supply + tax };
}
