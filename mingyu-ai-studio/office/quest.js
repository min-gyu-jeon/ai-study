// Original 1-bit glyphs for each desk, drawn at canvas resolution.
const symbols = [
  [
    "..####...",
    ".######..",
    "##....##.",
    "#.###..#.",
    "#......#.",
    "#.####.#.",
    "#......#.",
    "#.###..#.",
    "########.",
  ],
  [
    "..####...",
    ".##..##..",
    "##....##.",
    "#.....##.",
    "##....##.",
    ".##..##..",
    "..#####..",
    "......##.",
    ".......##",
  ],
  [
    "....#....",
    "...##....",
    "..#.#..#.",
    ".#..#...#",
    "#...#...#",
    ".#..#..#.",
    "..#.#.#..",
    "...##....",
    "....#....",
  ],
  [
    "......##.",
    ".....####",
    "....####.",
    "...####..",
    "..####...",
    ".####....",
    ".###.....",
    "##.......",
    "#........",
  ],
  [
    "..#####..",
    ".##...##.",
    ".#....##.",
    ".#..####.",
    ".####..#.",
    "..##...#.",
    ".......#.",
    ".#######.",
    ".........",
  ],
  [
    "#...#...#",
    "##.###.##",
    "#########",
    ".#######.",
    ".#######.",
    ".........",
    ".#######.",
    ".........",
    ".........",
  ],
  [
    "........#",
    ".......##",
    "......##.",
    ".....##..",
    "#...##...",
    "##.##....",
    ".###.....",
    "..#......",
    ".........",
  ],
  [
    "...###...",
    "...###...",
    "...###...",
    "...###...",
    "....#....",
    ".........",
    "...###...",
    "...###...",
    ".........",
  ],
  [
    ".#######.",
    ".##...##.",
    "..##.##..",
    "...###...",
    "....#....",
    "...###...",
    "..##.##..",
    ".#######.",
    ".#######.",
  ],
];
export function questPainter(
  r,
  b,
  active,
  from,
  finished,
  ending,
  paused,
  meeting = false,
) {
  const ink = "#28253c",
    yellow = "#ffda60",
    aqua = "#72ffe1",
    cream = "#fff9d9";
  const origin = performance.now();
  const travel = active != null && from != null && active !== from && !paused;
  function glyph(x, y, index, color) {
    symbols[index]?.forEach((row, dy) =>
      [...row].forEach((v, dx) => {
        if (v === "#") r(x + dx, y + dy, 1, 1, color);
      }),
    );
  }
  function star(x, y, col) {
    r(x - 2, y, 5, 1, col);
    r(x, y - 2, 1, 5, col);
    r(x, y, 1, 1, "white");
  }
  function bot(x, y, t) {
    // Twin thrusters, visor and a latched folder
    const lift = Math.floor(Math.sin(t / 140) * 1.5);
    y += lift;
    for (const d of [-1, 1]) {
      b(x + d * 10 - 2, y + 2, 5, 9, "#58b3be", ink);
      r(x + d * 10 - 1, y + 11, 3, 2 + (Math.floor(t / 70) % 3), aqua);
    }
    b(x - 9, y - 1, 19, 13, "#fff0bb", ink);
    b(x - 7, y + 2, 15, 7, "#314054", ink);
    for (const dx of [-4, 3]) r(x + dx, y + 4, 2, 3, aqua);
    r(x, y - 5, 1, 5, ink);
    b(x - 2, y - 7, 5, 4, "#ff6b62", ink);
    b(x - 7, y + 11, 15, 9, yellow, ink);
    r(x - 5, y + 13, 11, 2, cream);
    for (const d of [-1, 1]) b(x + 6 * d - 2, y + 10, 5, 5, "#ffbb5c", ink);
  }
  return function layer(ms) {
    const t = paused ? 0 : ms - origin;
    const u = travel ? Math.min(1, t / 880) : 1;
    const pulse = paused ? 0 : Math.round(2 * Math.sin(t / 190));
    for (let i = 0; i < 9; i++) {
      const x = meeting ? 90 + 45 * i : 30 + 60 * i;
      if (finished.includes(i) && i !== active) {
        b(x - 7, 37, 15, 14, "#175d56", ink);
        glyph(x - 4, 40, 6, aqua);
      }
      if (i !== active) continue;
      const color =
        ending === "warn" ? "#ff5555" : ending === "done" ? aqua : yellow;
      // Highlight just the active workstation.
      for (const d of [-1, 1]) {
        r(x + d * 27, 105, 2, 15, color);
        r(x + (d < 0 ? -27 : 18), 118, 11, 2, color);
      }
      if (!ending && !meeting) {
        r(x - 12, 92, 25, 10, ink);
        for (let k = 0; k < 3; k++)
          r(
            x - 10,
            93 + k * 3,
            4 + ((Math.floor(t / 115) + k * 6) % 17),
            2,
            k === 1 ? yellow : aqua,
          );
      }
      const y = 29 + pulse;
      b(x - 13, y, 27, 19, color, ink);
      b(x - 11, y + 2, 23, 15, ink, ink);
      glyph(
        x - 4,
        y + 5,
        ending === "warn"
          ? 7
          : ending === "done"
            ? 6
            : ending === "wait"
              ? 7
              : [0,1,2,3,4,5,2,4,1][i],
        color,
      );
      for (let k = 0; k < 4; k++) r(x - 4 + k, y + 19 + k, 9 - 2 * k, 1, ink);
      for (let k = 0; k < 3; k++) r(x - 2 + k, y + 18 + k, 5 - 2 * k, 1, color);
      if (u === 1)
        for (let k = 0; k < 4; k++) {
          const dx = (k % 2 ? -1 : 1) * (17 + Math.floor(k / 2) * 8);
          star(
            x + dx,
            35 + ((k * 13 + Math.floor(t / 110)) % 22),
            k % 2 ? cream : color,
          );
        }
    }
    if (travel && u < 1) {
      const f = u * u * (3 - 2 * u);
      const x =
          (meeting ? 90 : 30) +
          (meeting ? 45 : 60) * (from + (active - from) * f),
        y = 27 - 16 * Math.sin(u * Math.PI);
      for (let k = 1; k <= 4; k++)
        star(
          x - k * 7 * Math.sign(active - from),
          y + 5 + (k % 2) * 4,
          k % 2 ? yellow : cream,
        );
      bot(x, y, t);
    }
    if (ending === "wait" && active != null) {
      const f = paused ? 1 : Math.min(1, t / 1550);
      const x = Math.round(30 + 60 * (active + (5 - active) * f));
      const y = 112 + Math.round(Math.sin(f * Math.PI * 12) * 2);
      bot(x, y, t);
      b(x - 15, y - 6, 11, 13, cream, ink);
      r(x - 13, y - 3, 7, 2, ink);
      r(x - 13, y + 1, 5, 1, ink);
      r(x - 10, y + 3, 4, 2, yellow);
    }
    if (ending === "done" && t < 1600 && !paused) {
      for (let k = 0; k < 38; k++) {
        const x = (k * 47 + Math.round(Math.sin(t / 180 + k) * 5)) % 539;
        const y = Math.floor(t * (0.055 + (k % 4) * 0.013)) - (k % 9) * 7;
        if (y > 0) r(x, y, 2, 3, [aqua, yellow, "#ff8477", cream][k % 4]);
      }
    }
  };
}
