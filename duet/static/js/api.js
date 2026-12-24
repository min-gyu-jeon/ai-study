// 서버 호출. 연결과 세션 키 문제는 화면 위쪽 띠로 알린다.
import {$} from './dom.js'

if (location.hash.length > 1 && location.hash !== '#main') {
  sessionStorage.duetToken = location.hash.slice(1)
  history.replaceState(null, '', '/')
}

function offline(message) {
  $('offline').textContent = message || ''
  $('offline').hidden = !message
}

export async function api(action, params = {}) {
  let response
  try {
    response = await fetch('/api', {method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-Duet': sessionStorage.duetToken || ''},
      body: JSON.stringify({action, ...params})})
  } catch {
    offline('Duet 서버에 연결할 수 없습니다. 터미널에서 python3 server.py를 실행한 뒤 새로 나온 주소를 여세요.')
    throw Error('서버에 연결할 수 없습니다.')
  }
  if (response.status === 403) {
    offline('세션 키가 맞지 않습니다. 터미널에 나온 주소를 # 뒤까지 모두 복사해서 여세요.')
    throw Object.assign(Error('세션 키가 맞지 않습니다.'), {denied: true})
  }
  const result = await response.json()
  offline('')
  if (result.error) throw Error(result.error)
  return result.value
}
