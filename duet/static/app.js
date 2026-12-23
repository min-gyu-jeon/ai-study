'use strict'
const $ = id => document.getElementById(id)
if (location.hash.length > 1) {
  sessionStorage.duetToken = location.hash.slice(1)
  history.replaceState(null, '', '/')
}

const STATES = {planning: '계획', working: '구현', approval: '승인 대기', testing: '검증', reviewing: '검토', repairing: '수리',
  done: '완료', failed: '실패', cancelled: '중단'}
const FLOW = ['planning', 'working', 'testing', 'reviewing', 'done']
const FINAL = ['done', 'failed', 'cancelled']
let root = ''
let files = []
let jobId = localStorage.duetJob || ''
let timer = 0
let lastState = ''
let composing = !jobId

function setComposing(on) {
  composing = on
  $('taskForm').hidden = !on
  $('jobPanel').hidden = on || !jobId
  $('inspector').hidden = on || !jobId
  $('composeClose').hidden = !jobId
  $('newBtn').hidden = on
  if (on) $('task').focus()
}

function el(tag, cls, text) {
  const node = document.createElement(tag)
  if (cls) node.className = cls
  if (text !== undefined) node.textContent = text
  return node
}

function notice(message) {
  $('alert').textContent = message || ''
  $('alert').hidden = !message
}
$('alert').onclick = () => notice('')
window.addEventListener('unhandledrejection', e => notice(e.reason && e.reason.message))

async function api(action, params = {}) {
  let response
  try {
    response = await fetch('/api', {method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-Duet': sessionStorage.duetToken || ''},
      body: JSON.stringify({action, ...params})})
  } catch {
    setConn(false, '서버에 연결할 수 없습니다')
    throw Error('Duet 서버가 꺼져 있습니다. 터미널에서 python3 server.py 를 실행하세요.')
  }
  if (response.status === 403) {
    setConn(false, '세션 키 없음')
    throw Error('터미널에 출력된 주소를 # 뒤까지 전부 복사해서 여세요.')
  }
  const result = await response.json()
  setConn(true)
  if (result.error) throw Error(result.error)
  return result.value
}

function setConn(ok, text) {
  $('conn').textContent = ok ? '● 로컬 연결' : '● ' + text
  $('conn').classList.toggle('bad', !ok)
}

function when(ts) {
  return ts ? new Date(ts * 1000).toLocaleString('ko-KR', {hour12: false}) : ''
}

async function openRoot(path) {
  const value = (path || '').trim()
  if (!value) return
  const list = await api('files', {root: value})
  root = value
  files = list
  localStorage.duetRoot = root
  $('root').value = root
  renderFiles()
  await loadJobs()
}

function renderFiles() {
  const query = $('filter').value.trim().toLowerCase()
  const shown = files.filter(name => name.toLowerCase().includes(query))
  $('fileCount').textContent = files.length ? `${files.length}개` : ''
  $('files').replaceChildren(...shown.slice(0, 400).map(name => {
    const item = el('li', 'file', name)
    item.title = name
    item.onclick = () => viewFile(name)
    return item
  }))
}

async function viewFile(name) {
  const text = await api('read', {root, path: name})
  $('viewerName').textContent = name
  $('viewerBody').textContent = text ?? '(파일 없음)'
  $('viewer').showModal()
}
$('viewerClose').onclick = () => $('viewer').close()

async function loadJobs() {
  if (!root) return
  const jobs = await api('jobs', {root})
  $('jobs').replaceChildren(...jobs.map(job => {
    const item = el('li', 'job' + (job.id === jobId ? ' on' : ''))
    const open = el('button', 'jobLink')
    open.type = 'button'
    open.append(el('span', 'jobName', job.task), el('span', 'jobState s-' + job.state, STATES[job.state] || job.state))
    open.title = when(job.created)
    open.onclick = () => showJob(job.id)
    item.append(open)
    return item
  }))
  $('jobsEmpty').hidden = jobs.length > 0
  return jobs
}

function team() {
  const members = []
  if ($('useClaude').checked) members.push({name: 'Claude', provider: 'claude', model: $('claudeModel').value.trim()})
  if ($('useCodex').checked) members.push({name: 'Codex', provider: 'codex', model: $('codexModel').value.trim()})
  members.sort((a, b) => (b.provider === $('lead').value) - (a.provider === $('lead').value))
  return members
}

$('rootForm').onsubmit = e => { e.preventDefault(); openRoot($('root').value) }
$('filter').oninput = renderFiles
$('taskForm').onsubmit = async e => {
  e.preventDefault()
  if (!root) return notice('먼저 프로젝트 폴더를 여세요.')
  const members = team()
  if (!members.length) return notice('참여 에이전트를 한 명 이상 선택하세요.')
  $('startBtn').disabled = true
  try {
    const id = await api('start', {root, task: $('task').value, test_command: $('testCommand').value, team: members})
    localStorage.duetTestCommand = $('testCommand').value
    $('task').value = ''
    await showJob(id)
    await loadJobs()
  } finally {
    $('startBtn').disabled = false
  }
}

async function showJob(id) {
  jobId = id
  localStorage.duetJob = id
  lastState = ''
  clearTimeout(timer)
  setComposing(false)
  await refresh()
}

async function refresh() {
  if (!jobId) return
  let job
  try {
    job = await api('status', {id: jobId})
  } catch (error) {
    if (/찾을 수 없/.test(error.message)) { jobId = ''; localStorage.removeItem('duetJob'); setComposing(true); return }
    timer = setTimeout(refresh, 3000)
    throw error
  }
  if (job.root !== root) {
    await openRoot(job.root)
  }
  renderJob(job)
  if (job.state !== lastState) {
    const entering = job.state
    lastState = entering
    loadJobs().catch(() => {})
    if (['approval', 'testing', 'reviewing'].includes(entering)) openRoot(root).catch(() => {})
  }
  if (!FINAL.includes(job.state)) {
    timer = setTimeout(refresh, 1000)
  } else {
    loadJobs()
    if (job.changes && Object.keys(job.changes).length) openRoot(root)
  }
}

function renderJob(job) {
  if (!composing) { $('jobPanel').hidden = false; $('inspector').hidden = false }
  $('jobTask').textContent = job.task
  const done = (job.steps || []).filter(s => s.status === 'done').length
  $('jobMeta').textContent = job.steps && job.steps.length ? `단계 ${done} / ${job.steps.length} 완료` : '계획을 세우는 중'
  $('jobState').textContent = STATES[job.state] || job.state
  $('jobState').className = 's-' + job.state
  $('factTeam').textContent = job.team.map((a, i) => a.name + (i === 0 ? ' (계획)' : '') + (a.model ? ' · ' + a.model : '')).join(', ')
  $('factTest').textContent = job.test_command || '없음'
  $('factChanged').textContent = Object.keys(job.changes || {}).length + '개'
  $('factRepairs').textContent = `${job.repairs} / 2`
  $('factStarted').textContent = when(job.created)
  const running = !FINAL.includes(job.state)
  $('cancelBtn').hidden = !running
  $('rollbackBtn').hidden = running || !Object.keys(job.changes || {}).length
  $('jobError').hidden = !job.error
  const approval = job.state === 'approval' && job.approval
  $('approvalBox').hidden = !approval
  if (approval) {
    $('approvalInfo').textContent = approval.round ? `${approval.round}차 수리 후 다시 바뀐 파일입니다.` : '이번 작업에서 바뀐 파일입니다.'
    $('approvalFiles').replaceChildren(...approval.files.map(name => {
      const item = el('li', approval.risky.includes(name) ? 'riskyFile' : '', name)
      if (approval.risky.includes(name)) item.append(el('span', 'tag', '실행 설정 파일'))
      return item
    }))
    $('approvalRisky').hidden = !approval.risky.length
    $('approvalRisky').textContent = approval.risky.length ?
      `주의: ${approval.risky.join(', ')} 은(는) 검증 명령이 직접 실행할 수 있는 파일입니다. 내용을 꼭 확인하세요.` : ''
    $('approvalCommand').textContent = '$ ' + job.test_command
  }
  $('jobError').textContent = job.error || ''

  let reached = FLOW.indexOf(job.state)
  if (job.state === 'repairing' || job.state === 'approval') reached = FLOW.indexOf('testing')
  if (job.state === 'failed' || job.state === 'cancelled') {
    reached = (job.reviews || []).length ? 3 : (job.checks || []).length ? 2 :
      (job.steps || []).some(s => s.status !== 'pending') ? 1 : 0
  }
  $('pipeline').replaceChildren(...FLOW.map((state, i) => {
    let cls = 'todo'
    if (job.state === 'done' || i < reached) cls = 'past'
    else if (i === reached) cls = job.state === 'approval' ? 'wait' : 'now'
    if (job.state === 'failed' || job.state === 'cancelled') cls = i < reached ? 'past' : i === reached ? 'stop' : 'todo'
    return el('li', cls, STATES[state])
  }))

  const atBottom = $('events').scrollHeight - $('events').scrollTop - $('events').clientHeight < 40
  $('events').replaceChildren(...(job.events || []).map(([ts, who, text]) => {
    const item = el('li', '')
    item.append(el('time', '', new Date(ts * 1000).toLocaleTimeString('en-GB', {hour12: false})),
      el('b', 'who-' + String(who).toLowerCase(), who), el('span', '', text))
    return item
  }))
  if (atBottom) $('events').scrollTop = $('events').scrollHeight

  $('steps').replaceChildren(...(job.steps || []).map(step => {
    const item = el('li', 'step st-' + step.status)
    item.append(el('div', 'stepHead', `${step.title}`),
      el('div', 'muted', `${step.agent} · ${step.files.join(', ') || '파일 없음'} · ${({pending: '대기', done: '완료', failed: '실패'})[step.status] || step.status}`))
    if (step.summary) item.append(el('p', '', step.summary))
    return item
  }))
  if (!job.steps || !job.steps.length) $('steps').replaceChildren(el('li', 'muted', '아직 계획이 없습니다.'))

  const changes = Object.entries(job.changes || {})
  $('changes').replaceChildren(...(changes.length ? changes.map(([name, c]) => {
    const box = el('details', 'change')
    const tag = c.before === null ? '새 파일' : c.after === null ? '삭제' : '수정'
    box.append(el('summary', '', `${name} · ${tag}`), renderDiff(c.before || '', c.after || ''))
    return box
  }) : [el('p', 'muted', '변경된 파일이 없습니다.')]))

  $('checks').replaceChildren(...((job.checks || []).length ? job.checks.map((check, i) => {
    const box = el('details', 'check ' + (check.code === 0 ? 'ok' : 'bad'))
    box.open = i === job.checks.length - 1
    box.append(el('summary', '', `${i + 1}차 · ${check.command} · 종료 코드 ${check.code}`), el('pre', '', check.output))
    return box
  }) : [el('p', 'muted', job.test_command ? '아직 검증 전입니다.' : '검증 명령이 없어 생략합니다.')]))

  $('reviews').replaceChildren(...((job.reviews || []).length ? job.reviews.map((review, i) => {
    const box = el('div', 'review ' + (review.ok ? 'ok' : 'bad'))
    box.append(el('strong', '', `${i + 1}차 · ${review.agent} · ${review.ok ? '통과' : '수정 필요'}`))
    const list = el('ul', '')
    list.append(...(review.issues || []).map(issue => el('li', '', issue)))
    box.append(list)
    return box
  }) : [el('p', 'muted', '아직 검토 전입니다.')]))
}

function renderDiff(before, after) {
  const a = before.split('\n'), b = after.split('\n')
  const pre = el('pre', 'diff')
  if (a.length * b.length > 4_000_000) {
    pre.textContent = after
    return pre
  }
  const dp = Array.from({length: a.length + 1}, () => new Uint32Array(b.length + 1))
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1])
  let i = 0, j = 0
  const add = (cls, text) => pre.append(el('span', cls, text + '\n'))
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) { add('same', '  ' + a[i]); i++; j++ }
    else if (j < b.length && (i >= a.length || dp[i][j + 1] >= dp[i + 1][j])) { add('plus', '+ ' + b[j]); j++ }
    else { add('minus', '- ' + a[i]); i++ }
  }
  return pre
}

$('cancelBtn').onclick = async () => {
  await api('cancel', {id: jobId})
  refresh()
}
$('approveBtn').onclick = async () => {
  $('approveBtn').disabled = true
  try {
    await api('approve', {id: jobId})
  } finally {
    $('approveBtn').disabled = false
  }
  refresh()
}
$('rollbackBtn').onclick = async () => {
  if (!confirm('이 작업이 바꾼 파일을 작업 전 상태로 되돌릴까요? 새로 만든 파일은 삭제됩니다.')) return
  await api('rollback', {id: jobId})
  notice('되돌렸습니다.')
  await openRoot(root)
  refresh()
}
function openTab(tab) {
  for (const button of $('tabs').children) button.classList.toggle('on', button.dataset.tab === tab)
  for (const panel of document.querySelectorAll('.tab')) panel.hidden = panel.id !== 'tab-' + tab
}
$('tabs').onclick = e => {
  const tab = e.target.dataset && e.target.dataset.tab
  if (tab) openTab(tab)
}
$('toChanges').onclick = () => {
  openTab('changes')
  for (const box of document.querySelectorAll('#changes details')) box.open = true
  $('tabs').querySelector('[data-tab=changes]').focus()
}
$('newBtn').onclick = () => setComposing(true)
$('composeClose').onclick = () => { setComposing(false); $('newBtn').focus() }

async function boot() {
  $('testCommand').value = localStorage.duetTestCommand || ''
  const start = await api('startup')
  const initial = start.root || localStorage.duetRoot || ''
  if (initial) await openRoot(initial).catch(error => notice(error.message))
  if (!jobId && root) {
    // 새 브라우저로 열어도 진행 중인 작업부터 보여 준다.
    const jobs = await loadJobs().catch(() => [])
    const active = (jobs || []).find(job => !FINAL.includes(job.state))
    if (active) jobId = active.id
  }
  setComposing(!jobId)
  if (jobId) await showJob(jobId).catch(() => {})
}
boot()
