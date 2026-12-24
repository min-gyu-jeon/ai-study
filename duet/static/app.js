// 앱 상태, 서버 확인 주기, 버튼 동작을 맡는다. 그리기는 js/ 모듈에 있다.
import {api} from './js/api.js'
import {$, ask, busyWhile, createPainter, el, toast} from './js/dom.js'
import {FINAL, MY_TURN, STATES, dateTime, short} from './js/format.js'
import {renderJob, resetView, runCommand, showFile} from './js/job-view.js'

const jobsPainter = createPainter()
let root = ''
let files = []
let jobId = ''
let job = null
let composing = true
let parentId = ''
let running = null        // 진행 중인 작업 {id, state}. 다른 화면을 보고 있어도 추적한다.
let view = 0              // 화면을 옮길 때마다 늘어난다. 늦은 응답이 옮긴 뒤의 화면을 바꾸지 않게 한다.
let timer = 0
let rootTicket = 0        // 프로젝트를 연달아 열면 마지막 요청만 반영한다.
let ticket = 0            // 늦게 도착한 응답이 다른 작업 화면을 덮지 않게 한다.

$('toast').onclick = () => toast('')
// 버튼 동작에서 난 오류는 여기서 한 번에 알린다.
window.addEventListener('unhandledrejection', e => {
  e.preventDefault()
  toast((e.reason && e.reason.message) || '처리하지 못했습니다.', true)
})

/* 프로젝트 */

// switching: 사용자가 다른 프로젝트를 열었을 때. 보던 작업을 닫고 새 작업 화면으로 간다.
async function loadRoot(path, switching = false) {
  const mine = ++rootTicket
  const list = await api('files', {root: path})
  if (mine !== rootTicket) return
  const changed = path !== root
  root = path
  files = list
  localStorage.duetRoot = path
  $('root').value = path
  renderFiles()
  suggestCommand()
  if (switching && changed) { leaveJob(); compose({mode: 'edit'}) }
  await loadJobs()
}

async function reloadFiles() {
  const mine = rootTicket
  const list = await api('files', {root})
  if (mine !== rootTicket) return
  files = list
  renderFiles()
}

$('rootForm').onsubmit = async e => {
  e.preventDefault()
  const path = $('root').value.trim()
  if (!path) return toast('프로젝트 폴더의 절대 경로를 입력하세요.', true)
  await loadRoot(path, true)
}

function renderFiles() {
  const query = $('filter').value.trim().toLowerCase()
  const shown = files.filter(name => name.toLowerCase().includes(query))
  $('fileCount').textContent = files.length ? `${files.length}개` : ''
  $('files').replaceChildren(...shown.slice(0, 300).map(name => {
    const item = el('li')
    const open = el('button', 'file', name)
    open.type = 'button'
    open.title = name
    open.onclick = () => viewFile(name)
    item.append(open)
    return item
  }))
  $('filesMore').hidden = shown.length <= 300 && shown.length > 0
  $('filesMore').textContent = shown.length ? `${shown.length - 300}개가 더 있습니다. 이름으로 찾아보세요.` :
    root ? '맞는 파일이 없습니다.' : '프로젝트를 먼저 여세요.'
}
$('filter').oninput = renderFiles

async function viewFile(name) {
  const text = await api('read', {root, path: name})
  $('viewerName').textContent = name
  $('viewerBody').textContent = text ?? '파일이 없습니다. 다른 곳에서 지웠을 수 있습니다.'
  $('viewer').showModal()
}
$('viewerClose').onclick = () => $('viewer').close()

function suggestCommand() {
  const python = files.some(name => /(^|\/)test_[^/]*\.py$/.test(name))
  const nested = files.some(name => /^tests\/test_[^/]*\.py$/.test(name)) && files.includes('tests/__init__.py')
  const command = python ? (nested ? 'python3 -m unittest discover -s tests -t . -v' : 'python3 -m unittest -v') :
    files.includes('package.json') ? 'npm test' : files.includes('Cargo.toml') ? 'cargo test' : files.includes('go.mod') ? 'go test ./...' : ''
  $('suggest').dataset.command = command
  $('suggest').textContent = `${command} 넣기`
  $('suggest').hidden = mode === 'new' || !command || $('testCommand').value.trim() === command
}
$('suggest').onclick = () => { $('testCommand').value = $('suggest').dataset.command; suggestCommand(); $('testCommand').focus() }
$('testCommand').oninput = suggestCommand

async function loadJobs() {
  if (!root) return []
  const wanted = root
  const jobs = await api('jobs', {root})
  if (wanted !== root) return jobs
  const live = jobs.find(item => !FINAL.includes(item.state))
  // 목록은 추적할 작업을 찾는 데만 쓴다. 상태 전환과 알림은 status 응답으로 처리한다.
  if (live && (!running || running.id !== live.id)) {
    running = {id: live.id, state: live.state}
    schedule(1000)
  }
  jobsPainter.paint('jobs', [root, jobId, composing, jobs], () => $('jobs').replaceChildren(...jobs.map(item => {
    const line = el('li')
    const open = el('button', 'jobLink')
    open.type = 'button'
    if (item.id === jobId && !composing) open.setAttribute('aria-current', 'true')
    const facts = [dateTime(item.created)]
    if (item.changed) facts.push(`파일 ${item.changed}개`)
    if (item.rolled_back) facts.push('되돌림')
    const meta = el('span', 'jobFacts')
    meta.append(el('b', 's-' + item.state, STATES[item.state] || item.state), ' ' + facts.join(', '))
    open.append(el('span', 'jobName', item.task), meta)
    open.onclick = () => showJob(item.id)
    line.append(open)
    return line
  })))
  $('jobsEmpty').hidden = jobs.length > 0
  $('jobsEmpty').textContent = '이 프로젝트에는 아직 작업이 없습니다.'
  renderRunning()
  return jobs
}

/* 새 작업 */

// 작업 종류마다 다른 문구. 입력 항목의 표시는 setMode가 맡는다.
const MODES = {
  new: {title: '무엇을 만들까요?', label: '만들고 싶은 것',
    task: '예: 할 일을 추가하고 완료 표시할 수 있는 웹앱. 데이터는 파일에 저장하고, 화면은 깔끔하게.', test: '비우면 계획할 때 정합니다'},
  edit: {title: '무엇을 고칠까요?', label: '맡길 작업',
    task: '예: calc.py에 나눗셈 함수를 추가하고 test_calc.py에 테스트도 써 줘.', test: '비우면 검증을 건너뜁니다'},
}
let mode = 'new'

function setMode(next) {
  mode = next
  localStorage.duetMode = next
  $('modes').elements.mode.value = next
  $('composeTitle').textContent = parentId ? '이어서 무엇을 맡길까요?' : MODES[next].title
  $('taskLabel').textContent = MODES[next].label
  $('task').placeholder = MODES[next].task
  $('testCommand').placeholder = MODES[next].test
  $('modes').hidden = Boolean(parentId)
  $('newFields').hidden = next !== 'new'
  suggestCommand()
}
$('modes').onchange = e => { $('testCommand').value = ''; setMode(e.target.value) }

function compose(options = {}) {
  view++
  composing = true
  parentId = options.parent || ''
  if (options.from) {
    const from = options.from
    $('testCommand').value = from.test_command
    for (const provider of ['claude', 'codex']) {
      const member = from.team.find(agent => agent.provider === provider)
      const name = provider === 'claude' ? 'Claude' : 'Codex'
      $('use' + name).checked = Boolean(member)
      $(provider + 'Model').value = member ? member.model : ''
    }
    $('lead').value = from.team[0].provider
    $('confirmPlan').checked = Boolean(from.confirm_plan)
    $('task').value = parentId ? '' : from.task
    if (from.new_project && !parentId) {
      const cut = from.root.lastIndexOf('/')
      $('location').value = from.root.slice(0, cut) || '/'
      $('projectName').value = from.root.slice(cut + 1)
    }
    saveDraft()
  }
  $('parentNote').hidden = !parentId
  if (parentId) $('parentText').textContent = `이전 작업의 내용을 함께 전달합니다: ${short(options.from.task, 80)}`
  setMode(parentId ? 'edit' : options.mode || (options.from ? (options.from.new_project ? 'new' : 'edit') : mode))
  syncView()
  $('task').focus()
}
$('parentClear').onclick = () => compose()

function syncView() {
  $('taskForm').hidden = !composing
  $('jobPanel').hidden = composing || !job
  $('composeClose').hidden = !jobId
  $('newBtn').hidden = composing
  renderRunning()
  setTitle()
  loadJobs().catch(() => {})
}

function saveDraft() { localStorage.duetDraft = $('task').value }
$('task').oninput = saveDraft
$('task').onkeydown = e => {
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !e.isComposing) { e.preventDefault(); $('taskForm').requestSubmit() }
}

function team() {
  const members = []
  if ($('useClaude').checked) members.push({name: 'Claude', provider: 'claude', model: $('claudeModel').value.trim()})
  if ($('useCodex').checked) members.push({name: 'Codex', provider: 'codex', model: $('codexModel').value.trim()})
  return members.sort((a, b) => (b.provider === $('lead').value) - (a.provider === $('lead').value))
}

$('taskForm').onsubmit = async e => {
  e.preventDefault()
  if ($('startBtn').disabled) return
  const creating = mode === 'new'
  if (creating && !$('projectName').value.trim()) { toast('프로젝트 이름을 적으세요.', true); return $('projectName').focus() }
  if (!creating && !root) { toast('먼저 위에서 프로젝트 폴더를 여세요.', true); return $('root').focus() }
  if (!$('task').value.trim()) { toast('맡길 작업을 적으세요.', true); return $('task').focus() }
  const members = team()
  if (!members.length) return toast('참여 에이전트를 한 명 이상 고르세요.', true)
  await busyWhile($('startBtn'), async () => {
    const mine = view
    const place = creating ? {name: $('projectName').value.trim(), location: $('location').value.trim()} : {root}
    const request = {...place, task: $('task').value, test_command: $('testCommand').value, team: members,
      confirm_plan: $('confirmPlan').checked, parent: parentId}
    const id = await api(creating ? 'create' : 'start', request)
    if (creating) localStorage.duetLocation = request.location
    else localStorage.duetTestCommand = request.test_command
    localStorage.duetConfirmPlan = request.confirm_plan ? '1' : '0'
    running = {id, state: 'planning'}
    if (mine !== view) { renderRunning(); schedule(0); return toast('작업을 시작했습니다.') }
    if ($('task').value === request.task) { $('task').value = ''; $('projectName').value = ''; saveDraft() }
    parentId = ''
    if ('Notification' in window && Notification.permission === 'default') Notification.requestPermission().catch(() => {})
    await showJob(id)
  })
}

async function loadAgents() {
  const list = await api('agents')
  for (const agent of list) {
    const node = $(agent.provider + 'Status')
    if (!node) continue
    const bad = !agent.installed || agent.logged_in === false
    node.textContent = !agent.installed ? '설치되어 있지 않습니다' :
      agent.logged_in === false ? `로그인이 필요합니다. 터미널에서 ${agent.provider === 'codex' ? 'codex login' : 'claude'} 실행` :
      agent.logged_in ? '준비됨' : '로그인 상태를 확인하지 못했습니다'
    node.title = agent.version || ''
    node.classList.toggle('bad', bad)
  }
}

/* 작업 보기 */

function leaveJob() {
  clearTimeout(timer)
  ticket++
  jobId = ''
  job = null
  localStorage.removeItem('duetJob')
  if (running) schedule(1500)
}

async function showJob(id) {
  clearTimeout(timer)
  ticket++
  view++
  if (id !== jobId) {
    $('jobPanel').hidden = true  // 이전 작업의 버튼이 새 작업에 눌리지 않게 바로 감춘다.
    job = null
    resetView()
  }
  jobId = id
  composing = false
  localStorage.duetJob = id
  await refresh()
  syncView()
}

function schedule(delay) {
  clearTimeout(timer)
  timer = setTimeout(() => refresh().catch(() => {}), delay)
}

async function refresh() {
  const mine = ++ticket
  const id = jobId
  let next = null
  try {
    if (id) next = await api('status', {id})
    if (mine !== ticket) return
    if (running && running.id !== id) {
      const other = await api('status', {id: running.id})
      if (mine !== ticket) return
      track(other)
    }
  } catch (error) {
    if (mine !== ticket) return
    if (/찾을 수 없/.test(error.message)) {
      if (id && !next) { leaveJob(); composing = true; syncView(); return }
      running = null
      renderRunning()
    } else {
      if (!error.denied) schedule(3000)
      throw error
    }
  }
  if (next) {
    if (next.root !== root) await loadRoot(next.root).catch(error => toast(error.message, true))
    if (mine !== ticket) return
    const before = job && job.id === next.id ? job.state : ''
    job = next
    track(job)
    renderJob(job)
    $('jobPanel').hidden = composing
    if (before !== job.state) {
      loadJobs().catch(() => {})
      if (before && (FINAL.includes(job.state) || job.state === 'approval')) {
        reloadFiles().catch(() => {})
      }
    }
  }
  if (running) schedule(1000)
}

// 진행 중인 작업의 상태가 바뀌면 알린다.
function track(item) {
  const known = running && running.id === item.id ? running.state : ''
  if (FINAL.includes(item.state)) { if (running && running.id === item.id) running = null }
  else running = {id: item.id, state: item.state}
  if (known && known !== item.state) {
    $('live').textContent = STATES[item.state]
    if (MY_TURN.includes(item.state) || FINAL.includes(item.state)) announce(item)
  }
  renderRunning()
  setTitle()
}

function announce(item) {
  if (!document.hidden || !('Notification' in window) || Notification.permission !== 'granted') return
  const note = new Notification(`Duet: ${STATES[item.state]}`, {body: short(item.task, 120), tag: item.id})
  note.onclick = () => { window.focus(); showJob(item.id); note.close() }
}

function renderRunning() {
  const show = running && (composing || running.id !== jobId)
  $('runningBtn').hidden = !show
  if (!show) return
  $('runningBtn').textContent = MY_TURN.includes(running.state) ? STATES[running.state] : '진행 중인 작업 보기'
  $('runningBtn').classList.toggle('mine', MY_TURN.includes(running.state))
}
$('runningBtn').onclick = () => running && showJob(running.id)

function setTitle() {
  const state = running ? running.state : !composing && job ? job.state : ''
  document.title = state ? `${STATES[state]} - Duet` : 'Duet'
}

/* 동작 */

$('taskMore').onclick = () => {
  $('taskMore').setAttribute('aria-expanded', String($('taskMore').getAttribute('aria-expanded') !== 'true'))
  renderJob(job)
}
$('newBtn').onclick = () => compose()
$('composeClose').onclick = () => showJob(jobId)
$('followBtn').onclick = () => compose({from: job, parent: job.id})
$('retryBtn').onclick = () => compose({from: job})
$('toChanges').onclick = () => showFile(job, job.approval && job.approval.files[0])
// 동작의 대상은 언제나 화면에 그려진 job이다. 누른 순간의 값을 붙잡아 쓴다.
$('cancelBtn').onclick = () => busyWhile($('cancelBtn'), async () => {
  await api('cancel', {id: job.id})
  await refresh()
})
const approve = (button, {id, gate}) => busyWhile(button, async () => {
  try { await api('approve', {id, gate}) } finally { await refresh() }
})
$('approveBtn').onclick = () => approve($('approveBtn'), job)
$('planApprove').onclick = async () => {
  const shown = job
  if ($('planNote').value.trim() && !await ask('적은 의견을 빼고 시작할까요?', '바꾸고 싶은 점은 "계획 다시 받기"를 눌러야 전달됩니다.', '의견 없이 시작')) return
  await approve($('planApprove'), shown)
  $('planNote').value = ''
}
$('planRevise').onclick = () => {
  if (!$('planNote').value.trim()) { toast('계획에서 바꿀 점을 적으세요.', true); return $('planNote').focus() }
  return busyWhile($('planRevise'), async () => {
    await api('revise', {id: job.id, gate: job.gate, note: $('planNote').value})
    $('planNote').value = ''
    await refresh()
  })
}
$('copyRun').onclick = async () => {
  await navigator.clipboard.writeText(runCommand(job))
  toast('실행 명령을 복사했습니다.')
}
$('patchBtn').onclick = () => busyWhile($('patchBtn'), async () => {
  const {id} = job
  const text = await api('patch', {id})
  const link = el('a')
  link.href = URL.createObjectURL(new Blob([text], {type: 'text/x-patch'}))
  link.download = `duet-${id.slice(0, 8)}.patch`
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 10000)
  toast('패치를 내려받았습니다. git apply로 적용할 수 있습니다.')
})
$('rollbackBtn').onclick = async () => {
  const {id} = job
  if (!await ask('변경을 되돌릴까요?', '이 작업이 바꾼 파일을 작업 전 내용으로 돌립니다. 새로 만든 파일은 지웁니다.', '변경 되돌리기')) return
  await busyWhile($('rollbackBtn'), async () => {
    await api('rollback', {id})
    toast('변경을 되돌렸습니다.')
    await loadRoot(root)
    if (jobId === id) await refresh()
  })
}
$('deleteBtn').onclick = async () => {
  const {id} = job
  const left = Object.keys(job.changes || {}).length && !job.rolled_back ? ' 이 작업의 변경은 더 이상 되돌릴 수 없습니다.' : ''
  if (!await ask('작업 기록을 지울까요?', '프로젝트 파일은 그대로 둡니다.' + left, '기록 삭제')) return
  await api('delete', {id})
  if (jobId === id) { leaveJob(); compose() }
  toast('기록을 삭제했습니다.')
}

async function boot() {
  mode = localStorage.duetMode === 'edit' ? 'edit' : 'new'
  $('testCommand').value = mode === 'edit' ? localStorage.duetTestCommand || '' : ''
  $('confirmPlan').checked = localStorage.duetConfirmPlan !== '0'
  $('task').value = localStorage.duetDraft || ''
  resetView()
  renderFiles()
  syncView()
  setMode(mode)
  const start = await api('startup')
  $('location').value ||= localStorage.duetLocation || start.location
  loadAgents().catch(() => {
    for (const id of ['claudeStatus', 'codexStatus']) $(id).textContent = '상태를 확인하지 못했습니다'
  })
  const saved = localStorage.duetJob || ''
  const initial = start.root || localStorage.duetRoot || ''
  if (initial) await loadRoot(initial).catch(error => toast(error.message, true))
  if (start.active) return showJob(start.active)
  if (saved) {
    const old = await api('status', {id: saved}).catch(() => null)
    if (old && (!root || old.root === root)) return showJob(saved)
    localStorage.removeItem('duetJob')
  }
  $(mode === 'new' ? 'projectName' : root ? 'task' : 'root').focus()
}
boot()
