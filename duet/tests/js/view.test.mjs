import assert from 'node:assert/strict'
import test from 'node:test'
import {countLines, diffLines, hunks, lineText} from '../../static/js/diff.js'
import {duration} from '../../static/js/format.js'
import {planNotes} from '../../static/js/score.js'

const apply = lines => lines.filter(line => line[0] !== '-').map(line => line[3])
const team = [{name: 'Claude', provider: 'claude'}, {name: 'Codex', provider: 'codex'}]

test('새 파일과 삭제에 가짜 빈 줄이 없다', () => {
  assert.deepEqual(diffLines(null, 'a\nb\n'), [['+', 0, 1, 'a'], ['+', 0, 2, 'b']])
  assert.deepEqual(diffLines('a\n', null), [['-', 1, 0, 'a']])
  assert.deepEqual(diffLines(null, ''), [])
})

test('수정한 줄과 줄 번호', () => {
  const lines = diffLines('a\nb\nc\n', 'a\nx\nc\nd\n')
  assert.deepEqual(lines, [[' ', 1, 1, 'a'], ['-', 2, 0, 'b'], ['+', 0, 2, 'x'], [' ', 3, 3, 'c'], ['+', 0, 4, 'd']])
  assert.equal(countLines(lines, '+'), 2)
})

test('줄바꿈만 바뀌어도 차이로 보인다', () => {
  assert.equal(countLines(diffLines('a', 'a\n'), '+'), 1)
})

test('줄바꿈 안내와 같은 글자가 파일에 있어도 변경을 숨기지 않는다', () => {
  const lines = diffLines('x', 'x  (파일 끝에 줄바꿈 없음)\n')
  assert.deepEqual(lines.map(line => line[0]), ['-', '+'])
  assert.equal(lineText(lines[0][3]), 'x  (파일 끝에 줄바꿈 없음)')
})

test('비교량이 한도를 넘는 큰 파일도 새 내용이 온전하다', () => {
  const before = Array.from({length: 2500}, (_, i) => 'old' + i), after = before.map((_, i) => 'new' + i)
  assert.deepEqual(apply(diffLines(before.join('\n') + '\n', after.join('\n') + '\n')), after)
})

test('바뀌지 않은 줄은 접는다', () => {
  const text = Array.from({length: 30}, (_, i) => String(i)).join('\n') + '\n'
  const groups = hunks(diffLines(text, text.replace('15\n', 'x\n')))
  assert.deepEqual(groups.map(group => [group.folded, group.lines.length]), [[true, 12], [false, 8], [true, 11]])
})

test('악보는 진행 중인 단계를 예정에 다시 넣지 않는다', () => {
  const notes = planNotes({state: 'working', team, test_command: 'x',
    spans: [{agent: 'Claude', kind: 'plan', label: '계획', start: 1, end: 2}, {agent: 'Claude', kind: 'work', label: 'A', start: 2, end: null}],
    steps: [{agent: 'Claude', title: 'A', status: 'pending'}, {agent: 'Codex', title: 'B', status: 'pending'}]})
  assert.deepEqual(notes.map(note => [note.kind, note.agent, Boolean(note.next)]),
    [['plan', 'Claude', false], ['work', 'Claude', false], ['work', 'Codex', true], ['test', '시스템', true], ['review', 'Claude', true]])
})

test('끝난 작업과 예전 기록에는 예정이 없다', () => {
  assert.deepEqual(planNotes({state: 'done', team, steps: []}), [])
  const failed = planNotes({state: 'failed', team, test_command: 'x', steps: [{agent: 'Codex', title: 'B', status: 'pending'}],
    spans: [{agent: 'Claude', kind: 'plan', label: '계획', start: 1, end: 2}]})
  assert.equal(failed.length, 1)
})

test('시간 표시', () => {
  assert.deepEqual([0.12, 42.4, 125, 3700].map(duration), ['0.1초', '42초', '2분 5초', '1시간 1분'])
})
