// 줄 단위 비교. DOM을 쓰지 않는다.
// 파일에 들어갈 수 없는 NUL로 표시해 실제 내용과 섞이지 않게 한다.
const NO_NEWLINE = '\0'
export const lineText = line => line.endsWith(NO_NEWLINE) ? line.slice(0, -1) + '  (파일 끝에 줄바꿈 없음)' : line

function split(text) {
  if (!text) return []
  const lines = text.split('\n')
  if (lines[lines.length - 1] === '') lines.pop()
  else lines[lines.length - 1] += NO_NEWLINE
  return lines
}

const diffCache = new Map()
// [기호, 이전 줄 번호, 새 줄 번호, 내용] 목록. 같은 앞뒤를 먼저 떼어 비교량을 줄인다.
export function diffLines(before, after) {
  const key = JSON.stringify([before, after])
  if (diffCache.has(key)) return diffCache.get(key)
  const a = split(before), b = split(after), out = []
  let head = 0, tailA = a.length, tailB = b.length
  while (head < tailA && head < tailB && a[head] === b[head]) { out.push([' ', head + 1, head + 1, a[head]]); head++ }
  while (tailA > head && tailB > head && a[tailA - 1] === b[tailB - 1]) { tailA--; tailB-- }
  const n = tailA - head, m = tailB - head
  let i = 0, j = 0
  if (n * m <= 4_000_000) {
    const dp = Array.from({length: n + 1}, () => new Uint32Array(m + 1))
    for (let x = n - 1; x >= 0; x--)
      for (let y = m - 1; y >= 0; y--)
        dp[x][y] = a[head + x] === b[head + y] ? dp[x + 1][y + 1] + 1 : Math.max(dp[x + 1][y], dp[x][y + 1])
    while (i < n && j < m) {
      if (a[head + i] === b[head + j]) { out.push([' ', head + i + 1, head + j + 1, a[head + i]]); i++; j++ }
      else if (dp[i + 1][j] >= dp[i][j + 1]) { out.push(['-', head + i + 1, 0, a[head + i]]); i++ }
      else { out.push(['+', 0, head + j + 1, b[head + j]]); j++ }
    }
  }
  while (i < n) { out.push(['-', head + i + 1, 0, a[head + i]]); i++ }
  while (j < m) { out.push(['+', 0, head + j + 1, b[head + j]]); j++ }
  for (let k = 0; tailA + k < a.length; k++) out.push([' ', tailA + k + 1, tailB + k + 1, a[tailA + k]])
  if (diffCache.size > 60) diffCache.clear()
  diffCache.set(key, out)
  return out
}

export const countLines = (lines, sign) => lines.filter(line => line[0] === sign).length

// 바뀐 줄과 그 앞뒤 context줄은 {lines}, 나머지는 {lines, folded: true}로 묶는다.
export function hunks(lines, context = 3) {
  const near = lines.map(() => false)
  lines.forEach((line, i) => {
    if (line[0] === ' ') return
    for (let k = Math.max(0, i - context); k <= Math.min(lines.length - 1, i + context); k++) near[k] = true
  })
  const groups = []
  lines.forEach((line, i) => {
    const last = groups[groups.length - 1]
    if (last && last.folded === !near[i]) last.lines.push(line)
    else groups.push({folded: !near[i], lines: [line]})
  })
  return groups
}
