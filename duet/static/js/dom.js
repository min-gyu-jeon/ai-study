// 여러 화면이 함께 쓰는 DOM 도구.
export const $ = id => document.getElementById(id)

export function el(tag, cls, text) {
  const node = document.createElement(tag)
  if (cls) node.className = cls
  if (text !== undefined) node.textContent = text
  return node
}

// 내용이 바뀐 부분만 다시 그리는 함수를 만든다. 펼친 상자, 스크롤, 선택이 유지된다.
export function createPainter() {
  const painted = new Map()
  return {
    paint(name, value, draw) {
      const key = JSON.stringify(value)
      if (painted.get(name) === key) return
      painted.set(name, key)
      draw()
    },
    clear: () => painted.clear(),
  }
}

let toastTimer = 0
export function toast(message, bad) {
  clearTimeout(toastTimer)
  $('toast').textContent = message || ''
  $('toast').classList.toggle('bad', Boolean(bad))
  $('toast').hidden = !message
  if (message) toastTimer = setTimeout(() => { $('toast').hidden = true }, bad ? 9000 : 4000)
}
export function ask(title, text, yes) {
  $('askTitle').textContent = title
  $('askText').textContent = text
  $('askYes').textContent = yes
  $('ask').returnValue = 'no'
  $('ask').showModal()
  return new Promise(done => { $('ask').onclose = () => done($('ask').returnValue === 'yes') })
}

export async function busyWhile(button, work) {
  button.disabled = true
  try { return await work() } finally { button.disabled = false }
}

// 탭 목록 하나를 연결한다. 버튼의 data-tab이 `tab-이름` 패널을 가리킨다. 여는 함수를 돌려준다.
export function setupTabs(list) {
  const buttons = [...list.children]
  function open(name) {
    for (const button of buttons) {
      const on = button.dataset.tab === name
      button.setAttribute('aria-selected', String(on))
      button.tabIndex = on ? 0 : -1
      $('tab-' + button.dataset.tab).hidden = !on
    }
  }
  list.onclick = e => { if (e.target.dataset.tab) open(e.target.dataset.tab) }
  list.onkeydown = e => {
    const at = buttons.indexOf(document.activeElement)
    const to = {ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: buttons.length - 1}[e.key]
    if (at < 0 || to === undefined) return
    e.preventDefault()
    const next = buttons[(to + buttons.length) % buttons.length]
    open(next.dataset.tab)
    next.focus()
  }
  return open
}
