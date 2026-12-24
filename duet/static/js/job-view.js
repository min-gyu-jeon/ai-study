// 작업 하나를 화면에 그린다. 서버를 부르거나 앱 상태를 바꾸지 않는다.
import {countLines, diffLines, hunks, lineText} from './diff.js'
import {$, createPainter, el, setupTabs} from './dom.js'
import {FINAL, STATES, clock, dateTime, duration, voice} from './format.js'
import {renderScore} from './score.js'

const KIND_TAB = {plan: 'steps', work: 'changes', repair: 'changes', test: 'checks', review: 'reviews', approval: 'events'}
const painter = createPainter()
const openTab = setupTabs($('tabs'))
let selectedFile = ''

// 다른 작업으로 바꿀 때 이전 화면의 선택과 캐시를 버린다.
export function resetView() {
  selectedFile = ''
  painter.clear()
  $('planNote').value = ''
  $('taskMore').setAttribute('aria-expanded', 'false')
  openTab('changes')
}

// 완성된 새 프로젝트를 실행할 명령. 경로에 공백이나 따옴표가 있어도 그대로 붙여넣을 수 있다.
export function runCommand(job) {
  if (job.state !== 'done' || !job.run_command || job.rolled_back) return ''
  return `cd '${job.root.replaceAll("'", "'\\''")}'\n${job.run_command}`
}

export function renderJob(job) {
  const final = FINAL.includes(job.state)
  const changes = Object.entries(job.changes || {}).filter(([, c]) => c.before !== c.after)
  const spans = job.spans || []
  const steps = job.steps || []

  $('jobTask').textContent = job.task
  const open = $('taskMore').getAttribute('aria-expanded') === 'true'
  $('jobTask').classList.toggle('clamped', !open)
  $('taskMore').hidden = job.task.length < 140 && job.task.split('\n').length < 4
  $('taskMore').textContent = open ? '접기' : '전체 보기'
  $('jobState').textContent = STATES[job.state] || job.state
  $('jobState').className = 's-' + job.state
  const facts = [`${dateTime(job.created)} 시작`]
  const worked = spans.filter(s => s.kind !== 'approval').reduce((sum, s) => sum + ((s.end || Date.now() / 1000) - s.start), 0)
  if (worked) facts.push(`작업 시간 ${duration(worked)}`)
  if (job.repairs) facts.push(`수리 ${job.repairs}번`)
  if (job.rolled_back) facts.push('변경을 되돌림')
  $('jobMeta').textContent = facts.join(', ')

  $('cancelBtn').hidden = final
  for (const id of ['followBtn', 'retryBtn', 'deleteBtn']) $(id).hidden = !final
  if (job.state === 'done') $('retryBtn').hidden = true
  $('patchBtn').hidden = !changes.length
  $('rollbackBtn').hidden = !final || !changes.length || Boolean(job.rolled_back)
  $('jobError').hidden = !job.error
  $('jobError').textContent = (job.error || '') + (final && job.error && changes.length && !job.rolled_back ? ' 바뀐 파일은 프로젝트에 남아 있습니다.' : '')

  $('planTurn').hidden = job.state !== 'plan_approval'
  if (job.state === 'plan_approval') painter.paint('planSteps', steps, () => $('planSteps').replaceChildren(...steps.map(step => {
    const item = el('li')
    item.append(el('b', voice(job, step.agent), step.agent), el('span', '', step.title), el('small', 'mono', step.files.join(', ') || '바꾸는 파일 없음'))
    return item
  })))

  if (job.state === 'plan_approval') {
    $('planDesign').hidden = !job.design
    $('planDesign').lastElementChild.textContent = job.design || ''
    $('planCommand').textContent = job.test_command ? `검증 명령: ${job.test_command}` : '검증 명령이 없어 검토만 합니다.'
  }
  const command = runCommand(job)
  $('ready').hidden = !command
  $('readyCommand').textContent = command

  const approval = job.state === 'approval' && job.approval
  $('testTurn').hidden = !approval
  if (approval) painter.paint('approval', [approval, job.test_command], () => {
    $('approvalInfo').textContent = !approval.files.length ? '지난 승인 이후 바뀐 파일이 없습니다.' :
      approval.round ? `${approval.round}차 수리에서 바뀐 파일입니다.` : '이번 작업에서 바뀐 파일입니다.'
    $('approvalFiles').replaceChildren(...approval.files.map(name => {
      const item = el('li')
      const show = el('button', 'link mono', name)
      show.type = 'button'
      show.onclick = () => showFile(job, name)
      item.append(show)
      if (approval.risky.includes(name)) item.append(el('span', 'risk', '실행 설정 파일'))
      return item
    }))
    $('approvalRisky').hidden = !approval.risky.length
    $('approvalRisky').textContent = '실행 설정 파일은 검증할 때 바로 실행될 수 있습니다. 승인하기 전에 내용을 확인하세요.'
    $('approvalCommand').textContent = job.test_command
  })

  renderScore(job, painter, kind => openTab(KIND_TAB[kind] || 'events'))

  for (const [name, count] of [['changes', changes.length], ['steps', steps.length], ['checks', (job.checks || []).length], ['reviews', (job.reviews || []).length]]) {
    const label = {changes: '변경 파일', steps: '계획', checks: '검증', reviews: '검토'}[name]
    $('t-' + name).textContent = count ? `${label} ${count}` : label
  }
  painter.paint('changes', changes, () => renderChanges(job, changes))
  painter.paint('steps', [steps, final], () => renderSteps(job, steps, final))
  painter.paint('checks', [job.checks, job.test_command], () => renderChecks(job))
  painter.paint('reviews', job.reviews, () => renderReviews(job))
  painter.paint('events', job.events, () => $('events').replaceChildren(...(job.events || []).map(([ts, who, text]) => {
    const item = el('li')
    item.append(el('time', '', clock(ts)), el('b', voice(job, who), who), el('span', '', text))
    return item
  })))
}

/* 변경 파일 */

function renderChanges(job, changes) {
  $('changesEmpty').hidden = changes.length > 0
  $('changesBox').hidden = !changes.length
  if (!changes.length) return
  if (!changes.some(([name]) => name === selectedFile)) selectedFile = changes[0][0]
  $('changeList').replaceChildren(...changes.map(([name, change]) => {
    const lines = diffLines(change.before, change.after)
    const item = el('li')
    const open = el('button', 'changeLink')
    open.type = 'button'
    open.dataset.file = name
    const meta = el('span', 'changeMeta')
    meta.append(change.before === null ? '새 파일 ' : change.after === null ? '삭제 ' : '',
      el('span', 'plusCount', `+${countLines(lines, '+')}`), ' ',
      el('span', 'minusCount', `−${countLines(lines, '-')}`))
    open.append(el('span', 'mono', name), meta)
    open.onclick = () => { selectedFile = name; drawDiff(job) }
    item.append(open)
    return item
  }))
  drawDiff(job)
}

function drawDiff(job) {
  for (const button of $('changeList').querySelectorAll('button')) {
    if (button.dataset.file === selectedFile) button.setAttribute('aria-current', 'true')
    else button.removeAttribute('aria-current')
  }
  const change = job.changes[selectedFile]
  if (!change) return
  const lines = diffLines(change.before, change.after)
  const body = el('div', 'diff')
  body.tabIndex = 0
  body.setAttribute('role', 'region')
  body.setAttribute('aria-label', `${selectedFile} 변경 내용`)
  const row = line => {
    const node = el('div', line[0] === '+' ? 'plus' : line[0] === '-' ? 'minus' : 'same')
    node.append(el('span', 'num', line[1] || ''), el('span', 'num', line[2] || ''), el('span', 'sign', line[0]), el('code', '', lineText(line[3])))
    return node
  }
  for (const group of hunks(lines)) {
    if (!group.folded) { body.append(...group.lines.map(row)); continue }
    const more = el('button', 'fold', `바뀌지 않은 ${group.lines.length}줄 펼치기`)
    more.type = 'button'
    more.onclick = () => more.replaceWith(...group.lines.map(row))
    body.append(more)
  }
  if (!lines.length) body.append(el('p', 'muted', '빈 파일입니다.'))
  $('diffBox').replaceChildren(body)
}

export function showFile(job, name) {
  if (job.changes[name]) selectedFile = name
  openTab('changes')
  if (!$('changesBox').hidden) drawDiff(job)
  $('tabs').scrollIntoView({block: 'start'})
  $('t-changes').focus({preventScroll: true})
}

/* 계획, 검증, 검토 */

function renderSteps(job, steps, final) {
  $('steps').replaceChildren(...(steps.length ? steps.map(step => {
    const item = el('li')
    const status = {pending: final ? '하지 않음' : '대기', done: '완료', failed: '실패'}[step.status] || step.status
    const head = el('p', 'stepHead')
    head.append(el('b', voice(job, step.agent), step.agent), ' ', el('strong', '', step.title), ' ', el('span', 'st-' + step.status, status))
    item.append(head, el('p', 'mono muted', step.files.join(', ') || '바꾸는 파일 없음'))
    if (step.summary) item.append(el('p', '', step.summary))
    return item
  }) : [el('li', 'muted', final ? '계획을 세우기 전에 끝났습니다.' : '계획을 세우고 있습니다.')]))
}

function renderChecks(job) {
  const checks = job.checks || []
  $('tab-checks').replaceChildren(...(checks.length ? checks.map((check, i) => {
    const box = el('details', 'result')
    box.open = i === checks.length - 1
    const head = el('summary')
    head.append(`${i + 1}차 검증 `, el('b', check.code === 0 ? 'ok' : 'bad', check.code === 0 ? '통과' : `실패, 종료 코드 ${check.code}`))
    const output = el('pre', '', `$ ${check.command}\n${check.output || '(출력 없음)'}`)
    output.tabIndex = 0
    box.append(head, output)
    return box
  }) : [el('p', 'muted', job.test_command ? '아직 검증하지 않았습니다.' : '검증 명령 없이 시작한 작업입니다.')]))
}

function renderReviews(job) {
  const reviews = job.reviews || []
  $('tab-reviews').replaceChildren(...(reviews.length ? reviews.map((review, i) => {
    const box = el('section', 'review')
    const head = el('h3')
    head.append(`${i + 1}차 검토, `, el('span', voice(job, review.agent), review.agent), ' ', el('b', review.ok ? 'ok' : 'bad', review.ok ? '통과' : '수정 요청'))
    box.append(head)
    const issues = review.issues || []
    if (issues.length) {
      const list = el('ul')
      list.append(...issues.map(issue => el('li', '', issue)))
      box.append(list)
    } else box.append(el('p', 'muted', '지적한 문제가 없습니다.'))
    return box
  }) : [el('p', 'muted', '아직 검토하지 않았습니다.')]))
}
