import { questPainter } from "./quest";
export const palette = [
  "#f2915e",
  "#65caaa",
  "#70aae9",
  "#d599df",
  "#e6c158",
  "#39c3c0","#7291eb","#ff987a","#9cce72",
];
const dark = "#392f37",
  brown = "#824833",
  wood = "#b76c43",
  edge = "#ffcb83",
  paper = "#fff5cf";
export function scene(
  canvas,
  active,
  focus,
  night,
  { from, finished = [], ending, paused = false, meeting = false } = {},
) {
  const c = canvas.getContext("2d");
  const r = (x, y, w, h, col) => {
    c.fillStyle = col;
    c.fillRect(Math.round(x), Math.round(y), w, h);
  };
  const b = (x, y, w, h, col, line = dark) => {
    r(x, y, w, h, line);
    r(x + 1, y + 1, w - 2, h - 2, col);
  };
  const leaf = (x, y, s) => {
    r(x, y, 5 * s, 4 * s, "#32634b");
    r(x + s, y - s, 3 * s, 5 * s, "#508855");
    r(x + s, y - s, 2 * s, 2 * s, "#94b74e");
  };
  function plant(x, y, s = 1) {
    r(x - 6 * s, y - 1, 13 * s, 2, "#874b39");
    b(x - 4 * s, y - 6 * s, 9 * s, 6 * s, "#cf693e");
    b(x - 5 * s, y - 7 * s, 11 * s, 3 * s, "#f7985b");
    r(x - 2 * s, y - 4 * s, s, 3 * s, "#ffa35d");
    for (let i = 0; i < 7; i++) {
      let j = (i % 2 ? -1 : 1) * Math.floor(i / 2) * 2 * s;
      r(x + j, y - 17 * s + i * s, 1, 10 * s - i * s, "#355640");
      leaf(x + j - 2 * s, y - 19 * s + i * 2 * s, s);
    }
  }
  function books(x, y, n) {
    for (let i = 0; i < n; i++) {
      let h = 6 + ((i * 7) % 5);
      b(
        x + i * 4,
        y - h,
        5,
        h + 1,
        ["#c0553d", "#417778", "#ffbf65", "#93b48b", "#fcdeab"][i % 5],
        brown,
      );
      r(x + 1 + i * 4, y - h + 2, 3, 1, paper);
    }
  }
  r(0, 0, 540, 142, "#f8d198");
  for (let x = 0; x < 540; x += 12) r(x, 0, 1, 80, "#efbc85");
  r(0, 73, 540, 12, brown);
  r(0, 74, 540, 3, edge);
  for (let y = 83; y < 142; y += 8) {
    r(0, y, 540, 8, "#b16c47");
    for (let x = -((y * 13) % 51); x < 540; x += 51) {
      r(x, y + 1, 50, 7, ["#e89e62", "#f4b374", "#efac6a"][(x + 612) % 3]);
      r(x, y + 1, 50, 1, "#ffca80");
      r(x + 6, y + 4, 10, 1, "#dd9156");
    }
  }
  for (const x of [36, 206, 376]) {
    r(x + 2, 8, 130, 64, "#ce875b");
    b(x, 5, 130, 64, wood);
    b(x + 3, 8, 124, 58, "#8bcedd", brown);
    for (let k = 0; k < 4; k++)
      r(
        x + 4,
        9 + k * 14,
        122,
        14,
        ["#86cee5", "#a1dfee", "#bfebeb", "#fbefc0"][k],
      );
    if (night) {
      for (let k = 0; k < 4; k++)
        r(
          x + 4,
          9 + k * 14,
          122,
          14,
          ["#192d59", "#304476", "#555a89", "#956989"][k],
        );
      for (let j = 0; j < 21; j++)
        r(x + 6 + ((j * 31 + x) % 116), 11 + ((j * 17) % 30), 1, 1, paper);
      if (x === 206) {
        r(x + 95, 28, 12, 10, paper);
        r(x + 97, 26, 8, 14, paper);
        r(x + 100, 26, 8, 10, "#304476");
      }
    } else
      for (let j = 0; j < 3; j++) {
        const a = x + 9 + j * 39,
          y = 22 + ((j * 9 + x) % 14);
        r(a, y, 31, 4, paper);
        r(a + 6, y - 4, 19, 6, paper);
        r(a + 11, y - 7, 9, 5, paper);
      }
    for (let j = 0; j < 122; j++) {
      let h = Math.round(
        16 + 6 * Math.sin(j * 0.075 + x) + 4 * Math.sin(j * 0.152),
      );
      r(x + 4 + j, 65 - h, 1, h, night ? "#31406a" : "#70b4aa");
      h = Math.round(10 + 5 * Math.cos(j * 0.14 + x));
      r(x + 4 + j, 65 - h, 1, h, night ? "#203953" : "#5b9279");
    }
    for (let j = 0; j < 9; j++) {
      let a = x + 9 + 13 * j,
        y = 53 + Math.round(5 * Math.sin(j + x));
      for (let k = 0; k < 5; k++)
        r(
          a - k,
          y + k * 2,
          1 + 2 * k,
          5,
          night ? "#182f44" : j % 2 ? "#417562" : "#387061",
        );
    }
    if (!night)
      for (let j = 0; j < 3; j++) {
        r(x + 12 + j * 39, 10, 2, 24, "#cfedf1");
        r(x + 16 + j * 39, 10, 1, 14, "#cfedf1");
      }
    for (let j of [43, 84]) b(x + j, 6, 4, 61, edge, brown);
    b(x + 1, 23, 128, 4, edge, brown);
    b(x - 3, 65, 136, 5, wood, brown);
    r(x - 2, 66, 134, 1, edge);
    plant(x + 116, 65);
    books(x + 7, 64, 5);
  }
  for (let x of [3, 507]) {
    b(x, 16, 30, 70, wood);
    r(x + 3, 19, 24, 64, "#693e36");
    for (let j = 0; j < 4; j++) {
      if (j % 2) books(x + 4, 31 + j * 16, 5);
      else {
        b(x + 5, 23 + j * 16, 19, 9, j ? "#91a18b" : "#d99765");
        r(x + 11, 26 + j * 16, 6, 2, paper);
      }
      b(x + 1, 32 + j * 16, 28, 3, edge, brown);
    }
    plant(x + 14, 91, 2);
  }
  b(170, 31, 32, 30, brown);
  b(172, 33, 28, 26, "#c28755");
  for (let i = 0; i < 4; i++) {
    let x = 175 + (i % 2) * 12,
      y = 35 + Math.floor(i / 2) * 11;
    r(x, y, 9, 9, [paper, "#ff9e6d", "#ffdb72", "#a7d6c2"][i]);
    r(x + 4, y, 2, 2, brown);
    r(x + 2, y + 4, 5, 1, wood);
  }
  for (let k = 0; k < 3; k++) {
    const x = 356;
    r(
      x - 10 + k * 2,
      32 - k * 2,
      21 - k * 4,
      13 + k * 4,
      [dark, wood, paper][k],
    );
  }
  r(356, 32, 1, 7, dark);
  r(356, 38, 5, 1, dark);
  plant(357, 70);
  for (let x of [5, 151, 221, 388, 516]) {
    for (let i = 0; i < 6; i++) {
      let h = 7 + ((i * 13 + x) % 18);
      r(x + i * 3, 0, 1, h, "#496542");
      for (let j = 2; j < h; j += 5) leaf(x + i * 3 - 2, j, 1);
    }
  }
  for (let x of [95, 270, 445]) {
    r(x, 0, 2, 13, dark);
    b(x - 3, 11, 8, 5, brown);
    for (let k = 0; k < 4; k++)
      r(x - 5 - k * 2, 14 + 2 * k, 12 + k * 4, 2, "#265656");
    b(x - 12, 21, 26, 3, edge);
    r(x - 5, 24, 12, 2, "#fff5a5");
  }
  if (night) {
    r(0, 0, 540, 142, "#10193588");
    for (let x of [95, 270, 445]) {
      for (let k = 0; k < 14; k++)
        r(x - 12 - k * 2, 24 + k * 4, 24 + k * 4, 4, "#ffbc622b");
      r(x - 10, 22, 21, 2, "#ffdc95");
      r(x - 5, 24, 12, 2, paper);
    }
  }
  const bg = c.getImageData(0, 0, 540, 142);
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const still = paused || reduced.matches;
  const overlay = questPainter(
    r,
    b,
    active,
    from,
    finished,
    ending,
    still,
    meeting,
  );
  const start = performance.now();
  function frame() {
    const t = still
      ? 0
      : Math.floor(performance.now() / (active != null && !ending ? 145 : 240));
    c.putImageData(bg, 0, 0);
    for (let i = 0; i < 9; i++) {
      const x =
          30 +
          60 * i +
          (meeting
            ? (60 - 15 * i) *
              (still ? 1 : Math.min(1, (performance.now() - start) / 620))
            : 0),
        busy = active === i && !ending,
        beat = (t + i) % 2,
        y = 67 + (busy ? beat : Math.floor(((t + i * 3) % 12) / 9));
      const a = palette[i],
        hair = [
          "#924d33",
          "#54323a",
          "#333344",
          "#9c5151",
          "#5e413a",
          "#233946",
        ][i % 6];
      const skin = [
        "#ffca92",
        "#ffd89e",
        "#ffd497",
        "#ffbf91",
        "#cf895f",
        "#f6c297",
      ][i % 6];
      if (!meeting) {
        r(x - 30, 110, 60, 21, "#b9704d");
        r(x - 29, 111, 58, 18, focus === i || busy ? "#55a595" : "#bd694a");
        for (let k = 0; k < 28; k++) r(x - 27 + k * 2, 127, 1, 2, "#ffcd85");
      }
      b(x - 15, 83, 31, 30, "#5c6972");
      b(x - 11, y + 19, 23, 18, a);
      r(x - 3, y + 20, 7, 4, paper);
      if (i === 1 || i === 3) {
        b(x - 15, y + 3, 31, 23, hair);
        b(x - 8, y - 9, 15, 11, hair);
      }
      b(x - 13, y, 27, 20, hair);
      b(x - 10, y - 4, 21, 6, hair);
      r(x - 9, y, 19, 4, hair);
      r(x - 9, y + 5, 19, 15, skin);
      r(x - 6, y + 20, 13, 2, skin);
      r(x - 10, y + 3, 10, 5, hair);
      r(x - 9, y + 7, 5, 3, hair);
      r(x + 7, y + 4, 4, 5, hair);
      r(x - 8, y - 2, 8, 2, "#ffffff35");
      r(x - 10, y + 1, 4, 2, "#ffffff35");
      if (i === 5) {
        b(x - 9, y - 10, 19, 8, "#ffcc52");
        for (const dx of [-9, -1, 7]) r(x + dx, y - 12, 3, 5, "#ffcc52");
        r(x - 1, y - 8, 3, 3, "#159780");
      }
      if (i === 0) {
        b(x + 5, y - 6, 6, 7, hair);
        r(x + 4, y - 3, 5, 6, hair);
      }
      if (i === 3) {
        r(x + 7, y + 2, 6, 3, "#ffc759");
        r(x + 8, y + 1, 3, 5, "#fff3b8");
      }
      for (let d of [-1, 1]) {
        if (i === 4 || i === 1) b(x + d * 5 - 4, y + 9, 9, 7, "#ffe2b6");
        if (i === 2) {
          b(x + d * 13 - 3, y + 7, 7, 11, "#387397");
          r(x + d * 13 - 1, y + 9, 2, 6, a);
          r(x - 8, y - 5, 17, 2, a);
        }
        r(x + d * 5 - 1, y + 11, 2, (t + i) % 23 === 0 ? 1 : 4, dark);
        r(x + d * 7 - 1, y + 16, 3, 2, "#ec906a");
      }
      r(x - 1, y + 17, 3, 1, brown);
      if (meeting) continue;
      for (let d of [-1, 1]) b(x + d * 29 - 3, 108, 7, 16, wood);
      b(x - 38, 99, 77, 13, wood);
      r(x - 37, 100, 75, 5, edge);
      r(x - 36, 106, 73, 1, brown);
      b(x + 13, 109, 19, 11, wood);
      r(x + 21, 113, 4, 2, edge);
      for (let d of [-1, 1])
        b(
          x + 6 * d - 4,
          96 - (busy && beat == (d + 1) / 2 ? 2 : 0),
          8,
          6,
          skin,
        );
      b(x - 16, 88, 33, 17, "#53616e");
      r(x - 14, 90, 29, 1, "#90a5aa");
      r(x - 2, 95, 5, 4, busy ? "#6affb4" : "#c4d7cb");
      b(x - 18, 104, 37, 3, "#919ba2");
      if (i % 2) books(x - 33, 100, 4);
      else plant(x - 26, 101);
      b(x + 21, 94, 12, 6, dark);
      b(x + 19, 92, 11, 10, a);
      r(x + 20, 93, 9, 2, paper);
      for (let k = 0; k < 2; k++)
        r(x + 22 + k * 4, 86 - ((t + 2 * k) % 4), 1, 4, "#fff4d8");
      if (night) {
        r(x - 16, 88, 33, 16, "#18304d55");
        r(x - 2, 95, 5, 4, busy ? "#6affb4" : "#b1e7ff");
      }
    }
    if (meeting) {
      b(68, 97, 404, 22, wood);
      b(62, 95, 416, 14, edge);
      for (let k = 0; k < 9; k++) {
        const x = 90 + 45 * k;
        b(x - 11, 97, 22, 9, paper);
        r(x - 8, 100, 15, 1, brown);
        r(x - 8, 103, 10, 1, brown);
        b(x + 14, 94, 8, 8, palette[k]);
      }
    }
    // Sleeping ginger cat
    b(296, 126, 28, 10, "#e99047");
    b(311, 119, 5, 6, wood);
    b(322, 119, 5, 6, wood);
    b(310, 122, 18, 13, "#ffc876");
    r(313, 128, 3, 1, dark);
    r(322, 128, 3, 1, dark);
    r(317, 130, 4, 2, paper);
    r(300, 127, 3, 4, wood);
    r(305, 127, 2, 4, wood);
    b(288, 130 - (t % 2), 15, 6, "#ffce8a");
    overlay(performance.now());
  }
  frame();
  if (still) return;
  const id = setInterval(
    () => {
      if (!document.hidden) frame();
    },
    active != null ? 100 : 400,
  );
  return () => clearInterval(id);
}
