// 상태 이름과 표시 형식. DOM을 쓰지 않는다.
export const STATES = {planning: '계획 중', plan_approval: '계획 확인 필요', working: '구현 중', approval: '검증 승인 필요',
  testing: '검증 중', reviewing: '검토 중', repairing: '수리 중', done: '완료', failed: '실패', cancelled: '중단됨'}
export const FINAL = ['done', 'failed', 'cancelled']
export const MY_TURN = ['plan_approval', 'approval']
export const KINDS = {plan: '계획', work: '구현', repair: '수리', test: '검증', review: '검토', approval: '확인'}

export const clock = ts => new Date(ts * 1000).toLocaleTimeString('ko-KR', {hour12: false})
export const dateTime = ts => ts ? new Date(ts * 1000).toLocaleString('ko-KR', {month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false}) : ''
export function duration(seconds) {
  if (seconds < 10) return `${Math.max(0, seconds).toFixed(1)}초`
  if (seconds < 60) return `${Math.round(seconds)}초`
  const minutes = Math.floor(seconds / 60)
  return minutes < 60 ? `${minutes}분 ${Math.floor(seconds % 60)}초` : `${Math.floor(minutes / 60)}시간 ${minutes % 60}분`
}

export const short = (text, size) => text.length > size ? text.slice(0, size) + '…' : text

// 작업에 참여한 이름을 색 클래스로 바꾼다.
export function voice(job, name) {
  const member = job.team.find(agent => agent.name === name)
  return member ? 'v-' + member.provider : name === '사용자' ? 'v-user' : 'v-system'
}
