import {$, el} from './dom.js'
import {FINAL, KINDS, duration, voice} from './format.js'

const LANE_NAMES = {'시스템': '검증', '사용자': '나'}

// 지금까지 일한 구간 뒤에 앞으로 할 일(next)을 붙인다. DOM을 쓰지 않는다.
export function planNotes(job) {
  const spans = job.spans || [], steps = job.steps || []
  const final = FINAL.includes(job.state)
  if (!spans.length) return []
  const last = spans[spans.length - 1]
  const notes = spans.map(span => ({...span, live: span.end === null && !final}))
  if (!final) {
    const current = last.end === null && last.kind === 'work' ? last.label : null
    let skipped = false
    for (const step of steps) {
      if (step.status !== 'pending') continue
      if (!skipped && step.title === current) { skipped = true; continue }
      notes.push({agent: step.agent, kind: 'work', label: step.title, next: true})
    }
    const early = ['planning', 'plan_approval', 'working', 'repairing'].includes(job.state)
    if (job.test_command && (early || job.state === 'approval')) notes.push({agent: '시스템', kind: 'test', label: '검증', next: true})
    if (early || ['approval', 'testing'].includes(job.state)) {
      const worker = steps.length ? steps[steps.length - 1].agent : ''
      const reviewer = job.team.find(agent => agent.name !== worker) || job.team[0]
      if (worker) notes.push({agent: reviewer.name, kind: 'review', label: '검토', next: true})
    }
  }
  return notes
}

/* 악보: 가로는 진행 순서, 칸의 너비는 걸린 시간에 비례한다. */
export function renderScore(job, painter, onOpen) {
  const notes = planNotes(job)
  $('scoreBox').hidden = !notes.length
  if (!notes.length) return
  const lanes = job.team.map(agent => agent.name)
  if (notes.some(note => note.agent === '시스템')) lanes.push('시스템')
  if (notes.some(note => note.agent === '사용자')) lanes.push('사용자')

  painter.paint('score', [lanes, notes], () => {
    $('score').replaceChildren(
      ...lanes.map((name, row) => {
        const lane = el('li', 'lane ' + voice(job, name))
        lane.append(el('span', '', LANE_NAMES[name] || name))
        lane.style.gridRow = row + 1
        lane.setAttribute('aria-hidden', 'true')  // 이름은 각 음표가 함께 읽어 준다.
        return lane
      }),
      ...notes.map((note, column) => {
        const item = el('li', 'cell')
        item.style.gridRow = lanes.indexOf(note.agent) + 1
        item.style.gridColumn = column + 2
        const button = el('button', `note ${voice(job, note.agent)} k-${note.kind}${note.live ? ' live' : ''}${note.next ? ' next' : ''}`)
        button.type = 'button'
        button.append(el('span', 'noteName', KINDS[note.kind] || note.kind), ' ', el('span', 'noteTime'))
        button.onclick = () => onOpen(note.kind)
        item.append(button)
        return item
      }))
    const scroll = $('scoreScroll')
    const live = $('score').querySelector('.live')
    if (live) scroll.scrollLeft = Math.max(0, live.offsetLeft - scroll.clientWidth * .6)
  })

  const now = Date.now() / 1000
  const time = note => note.next ? 0 : Math.max(0, (note.end || now) - note.start)
  const total = notes.filter(note => note.kind !== 'approval').reduce((sum, note) => sum + time(note), 0) || 1
  // 내 확인을 기다린 시간은 길어질 수 있어 너비에 반영하지 않는다.
  const columns = notes.map(note => note.next || note.kind === 'approval' ? '4rem' : `minmax(4rem, ${Math.max(1, time(note) / total * 100).toFixed(1)}fr)`)
  $('score').style.gridTemplateColumns = '5.75rem ' + columns.join(' ')
  $('score').querySelectorAll('.note').forEach((button, i) => {
    const note = notes[i]
    const text = note.next ? '예정' : duration(time(note))
    button.lastChild.textContent = text
    const kind = KINDS[note.kind] || note.kind
    const detail = note.label && note.label !== kind ? `, ${note.label}` : ''
    button.title = `${kind} ${text}, ${LANE_NAMES[note.agent] || note.agent}${detail}`
    button.setAttribute('aria-label', button.title)
  })
}
