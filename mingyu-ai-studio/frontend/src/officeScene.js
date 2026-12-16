// Pixel office scene. Art is laid out on a 480x270 grid and drawn at 2x,
// so text (names, bubbles) can be drawn crisp at native resolution on top.
export const ART_W = 480,
  ART_H = 270,
  S = 2;
const FONT = '"Galmuri11", "Pretendard", sans-serif';

export const DESKS = {
  codex: { x: 196, y: 112, w: 88, lead: true },
  gemma: { x: 56, y: 146, w: 60 },
  qwen: { x: 336, y: 146, w: 60 },
};
const OWNER = { x: 214, y: 222, w: 52 };
const SOFA = [38, 60, 82, 104];
const BEDS = { codex: 404 };
const DOOR = { x: 438, y: 12, w: 30 };
const ORDER = ["codex", "gemma", "qwen"];

const LOOK = {
  codex: { hair: "#7a4628", style: "part", skin: "#f3c9a2" },
  gemma: { hair: "#2c2233", style: "long", skin: "#f6d2b3" },
  qwen: { hair: "#3a2f63", style: "spiky", skin: "#eec19b" },
};

// Where each member should stand for its state, in art pixels (center x, seat/feet y).
export function target(m) {
  const d = DESKS[m.id];
  if (m.state === "작업 중" || m.state === "연결 안 됨") return { x: d.x + d.w / 2, y: d.y, pose: "desk" };
  if (m.state === "휴식") return { x: BEDS[m.id] ?? 404, y: 226, pose: "bed" };
  if (m.state === "휴가") return { x: DOOR.x + DOOR.w / 2, y: 70, pose: "away" };
  return { x: SOFA[ORDER.indexOf(m.id)] ?? 60, y: 214, pose: "sofa" };
}

function night() {
  const h = new Date().getHours();
  return h >= 19 || h < 6 ? 2 : h >= 17 ? 1 : 0;
}

export function paint(ctx, { members, spots, board, tick, owner }) {
  const p = (x, y, w, h, c) => {
    ctx.fillStyle = c;
    ctx.fillRect(Math.round(x) * S, Math.round(y) * S, Math.round(w) * S, Math.round(h) * S);
  };
  const dark = night();
  ctx.imageSmoothingEnabled = false;

  // back wall
  p(0, 0, ART_W, 64, dark === 2 ? "#5b6a85" : "#c9d6e3");
  p(0, 58, ART_W, 6, dark === 2 ? "#46536b" : "#93a7bd");
  // windows with skyline
  const sky = ["#a7d8f2", "#f2b58a", "#1f2d4d"][dark];
  const far = ["#8fb0cc", "#b98a83", "#2b3c61"][dark];
  const near = ["#6f8fae", "#8d6a77", "#18233d"][dark];
  for (const [wx, ww] of [
    [12, 176],
    [292, 136],
  ]) {
    p(wx - 3, 5, ww + 6, 50, "#5d6f86");
    p(wx, 8, ww, 44, sky);
    if (dark === 1) p(wx, 36, ww, 16, "#f5cf9a");
    for (let i = 0; i < ww; i += 9) {
      const h = 12 + ((i * 37 + wx) % 23);
      p(wx + i, 52 - h, 8, h, far);
    }
    for (let i = 4; i < ww - 4; i += 14) {
      const h = 8 + ((i * 53 + wx * 3) % 17);
      p(wx + i, 52 - h, 11, h, near);
      if (dark === 2)
        for (let k = 0; k < h - 4; k += 4)
          for (let j = 2; j < 10; j += 4) if ((i + k + j + wx) % 3) p(wx + i + j, 52 - h + 2 + k, 2, 2, "#ffe58a");
    }
    for (let i = 44; i < ww; i += 44) p(wx + i - 1, 8, 2, 44, "#5d6f86");
    p(wx, 28, ww, 2, "#5d6f86");
    p(wx, 8, ww, 2, "#ffffff40");
  }
  // whiteboard (kanban)
  p(196, 6, 88, 50, "#5a6678");
  p(199, 9, 82, 44, "#fbfbf7");
  const colors = ["#ffd447", "#7cc8ff", "#7fe09a"];
  for (let c = 0; c < 3; c++) {
    const x = 202 + c * 27;
    if (c) p(x - 2, 18, 1, 33, "#d5d9de");
    for (let k = 0; k < Math.min(board[c], 9); k++) p(x + (k % 3) * 8, 20 + Math.floor(k / 3) * 10, 6, 7, colors[c]);
  }
  // door
  p(DOOR.x, DOOR.y, DOOR.w, 52, "#7a5636");
  p(DOOR.x + 3, DOOR.y + 3, DOOR.w - 6, 22, "#8c6744");
  p(DOOR.x + 3, DOOR.y + 28, DOOR.w - 6, 21, "#8c6744");
  p(DOOR.x + DOOR.w - 7, DOOR.y + 28, 3, 3, "#f2c94c");

  // floor tiles
  for (let y = 64; y < ART_H; y += 16)
    for (let x = 0; x < ART_W; x += 16) {
      p(x, y, 16, 16, (x / 16 + y / 16) % 2 ? "#e9dcc3" : "#e3d4b8");
      p(x, y, 16, 1, "#d8c7a7");
    }
  p(0, 64, ART_W, 3, "#00000018");
  // lounge rug and rest area rug
  p(18, 196, 112, 66, "#7d9cc9");
  p(22, 200, 104, 58, "#8eaad3");
  p(346, 200, 124, 62, "#c9b59a");
  // props: coffee bar, water cooler, printer, plants, bookshelf
  p(4, 66, 40, 16, "#8a6a4a");
  p(4, 64, 40, 4, "#a8835c");
  p(10, 56, 10, 10, "#3b4250");
  p(13, 58, 4, 3, dark ? "#ff8a5b" : "#c94f3a");
  p(26, 60, 6, 6, "#ffffff");
  p(184, 46, 10, 22, "#c6d3df");
  p(185, 36, 8, 11, "#9fd3f2");
  p(186, 38, 3, 6, "#ffffff80");
  p(300, 66, 22, 14, "#d8dde3");
  p(302, 62, 18, 6, "#b8bfc7");
  p(304, 70, 14, 2, "#ffffff");
  for (const [x, y, s] of [
    [452, 74, 1],
    [6, 240, 1.2],
    [318, 236, 1],
    [146, 76, 0.9],
  ]) {
    p(x, y + 10 * s, 12 * s, 10 * s, "#a0613c");
    p(x + 1, y + 10 * s, 10 * s, 2, "#7f4a2b");
    p(x - 3 * s, y, 18 * s, 10 * s, "#4f9a5a");
    p(x, y - 6 * s, 12 * s, 8 * s, "#5fb26a");
    p(x + 3 * s, y - 10 * s, 6 * s, 6 * s, "#6fc47a");
  }
  // sofa back
  p(26, 198, 100, 10, "#3f5f8f");
  p(26, 198, 100, 2, "#5274a8");

  // beds
  for (const x of Object.values(BEDS)) {
    p(x - 26, 206, 52, 34, "#8a6a4a");
    p(x - 24, 208, 48, 28, "#f3efe6");
    p(x - 22, 210, 14, 8, "#ffffff");
  }

  // draw order: desks/people sorted by y so nearer things cover farther ones
  const things = [];
  for (const [id, d] of Object.entries(DESKS)) {
    const cx = d.x + d.w / 2;
    // the chair sits behind the person, the desk in front
    things.push({ y: d.y - 30, draw: () => (p(cx - 9, d.y - 22, 18, 16, "#39465a"), p(cx - 9, d.y - 22, 18, 2, "#52627b")) });
    things.push({ y: d.y, draw: () => desk(p, d, members.find((m) => m.id === id), tick, dark) });
  }
  things.push({ y: OWNER.y, draw: () => ownerDesk(p, tick) });
  for (const m of members) {
    const s = spots[m.id];
    if (!s || s.hidden) continue;
    things.push({ y: s.y - 0.5, draw: () => person(p, m, s, tick) });
  }
  things.sort((a, b) => a.y - b.y).forEach((t) => t.draw());

  // sofa seat in front of sitters, blankets over sleepers
  p(22, 208, 108, 12, "#4f74ab");
  p(22, 208, 108, 2, "#6b8fc4");
  p(18, 200, 8, 22, "#3a5888");
  p(126, 200, 8, 22, "#3a5888");
  p(56, 232, 40, 14, "#9b7350");
  p(56, 232, 40, 3, "#b48c66");
  p(66, 228, 6, 5, "#ffffff");
  for (const [id, x] of Object.entries(BEDS)) {
    const resting = spots[id] && !spots[id].hidden && spots[id].pose === "bed" && spots[id].arrived;
    p(x - 24, 218, 48, 18, resting ? members.find((m) => m.id === id)?.color + "cc" : "#9fc2a6");
    p(x - 24, 218, 48, 2, "#ffffff50");
  }

  if (dark === 2) {
    ctx.fillStyle = "rgba(18,26,56,.28)";
    ctx.fillRect(0, 64 * S, ART_W * S, (ART_H - 64) * S);
    for (const d of Object.values(DESKS)) {
      const g = ctx.createRadialGradient((d.x + d.w / 2) * S, d.y * S, 4, (d.x + d.w / 2) * S, d.y * S, 70);
      g.addColorStop(0, "rgba(255,226,150,.35)");
      g.addColorStop(1, "rgba(255,226,150,0)");
      ctx.fillStyle = g;
      ctx.fillRect((d.x - 30) * S, (d.y - 40) * S, (d.w + 60) * S, 90 * S);
    }
  }

  // ---- text layer (native resolution)
  ctx.textBaseline = "middle";
  ctx.font = `12px ${FONT}`;
  ["할 일", "진행", "완료"].forEach((t, i) => tag(ctx, t, 212 + i * 27, 14, null, "#4a5568", false, 13));
  tag(ctx, "휴게실", 408, 255, "#00000055", "#ffffff");
  tag(ctx, "라운지", 74, 255, "#00000055", "#ffffff");
  for (const [id, d] of Object.entries(DESKS)) {
    const m = members.find((v) => v.id === id);
    const label = d.lead ? "팀장 " + (m?.name || "") : d.contract ? "계약직 " + (m?.name || "") : m?.name || id;
    tag(ctx, label, d.x + d.w / 2, d.y + 28, "#2a2f3a", "#ffffff");
  }
  tag(ctx, owner || "나 (대표)", OWNER.x + OWNER.w / 2, OWNER.y + 28, "#2a2f3a", "#ffd447");
  const away = members.filter((m) => m.state === "휴가");
  if (away.length) {
    const lines = ["휴가 중", ...away.map((m) => `${m.name} ${m.returns || ""} 복귀`)];
    note(ctx, lines, DOOR.x + DOOR.w, 68);
  }
  for (const m of members) {
    const s = spots[m.id];
    if (!s || s.hidden) continue;
    if (s.pose === "bed" && s.arrived) {
      ctx.font = `bold 16px ${FONT}`;
      ctx.fillStyle = "#3d4d7a";
      const z = 1 + (tick % 3);
      ctx.fillText("z".repeat(z), (s.x + 6) * S, (s.y - 22 - z * 2) * S);
      ctx.font = `12px ${FONT}`;
    }
    if (m.state === "연결 안 됨" && s.arrived) bubble(ctx, "연결 안 됨", s.x, s.y - 30, "#ff6b6b");
    else if (m.bubble && s.arrived) bubble(ctx, m.bubble, s.x, s.y - 30 - (m.id === "qwen" && s.pose === "desk" ? 16 : 0));
  }
}

function desk(p, d, m, tick, dark) {
  const working = m?.state === "작업 중";
  const broken = m?.state === "연결 안 됨";
  const cx = d.x + d.w / 2;
  // desk top and front
  p(d.x, d.y, d.w, 14, "#c99b6b");
  p(d.x, d.y, d.w, 2, "#dcb486");
  p(d.x, d.y + 14, d.w, 9, "#a87a4e");
  p(d.x + 3, d.y + 23, 4, 4, "#6e4a2f");
  p(d.x + d.w - 7, d.y + 23, 4, 4, "#6e4a2f");
  // monitors (backs face us), light spill on the desk when working
  const screens = d.lead ? [cx - 22, cx + 4] : [cx - 9];
  for (const sx of screens) {
    p(sx, d.y - 7, 18, 12, "#2e3540");
    p(sx + 1, d.y - 6, 16, 1, "#4a5361");
    p(sx + 7, d.y + 5, 4, 3, "#2e3540");
    if (working) p(sx - 2, d.y + 8, 22, 3, tick % 2 ? "#8ff3d066" : "#6fdcb766");
    if (broken) p(sx + 7, d.y - 3, 4, 4, "#ff6b6b");
  }
  // keyboard, mug, papers
  p(cx - 8, d.y + 9, 16, 3, "#e8ebef");
  p(d.x + 4, d.y + 4, 5, 6, "#ffffff");
  p(d.x + 5, d.y + 5, 3, 2, "#6b3f2a");
  p(d.x + d.w - 13, d.y + 3, 9, 7, "#fdf6d8");
  if (d.lead) {
    p(d.x + d.w - 26, d.y + 3, 10, 4, "#ffd447");
    p(d.x + 8, d.y + 16, d.w - 16, 4, "#8a6440");
  }
  if (d.contract) p(d.x + d.w - 4, d.y - 14, 2, 14, "#8a95a5");
  if (dark === 2 && !working) p(cx - 9, d.y + 8, 18, 3, "#00000022");
}

function ownerDesk(p, tick) {
  const { x, y, w } = OWNER;
  const cx = x + w / 2;
  p(cx - 8, y - 20, 16, 14, "#39465a");
  // the owner: a duck
  p(cx - 7, y - 16, 14, 12, "#ffb43a");
  p(cx - 5, y - 24, 10, 10, "#ffc24f");
  p(cx + 4, y - 20, 5, 3, "#ff7a1a");
  p(cx - 2, y - 21, 2, 2, "#1f1f1f");
  p(cx - 9, y - 10 + (tick % 2), 4, 4, "#ffb43a");
  p(x, y, w, 12, "#c99b6b");
  p(x, y, w, 2, "#dcb486");
  p(x, y + 12, w, 8, "#a87a4e");
  p(cx - 8, y - 6, 16, 10, "#2e3540");
  p(x + w - 10, y + 3, 6, 6, "#ffffff");
}

function person(p, m, s, tick) {
  const look = LOOK[m.id] || LOOK.codex;
  const { x, y } = s;
  if (s.pose === "bed" && s.arrived) {
    // lying down: head on the pillow, body under the blanket (drawn later)
    p(x - 21, y - 14, 10, 9, look.skin);
    p(x - 21, y - 15, 10, 3, look.hair);
    p(x - 17, y - 10, 2, 1, "#2a2a2a");
    return;
  }
  const walking = !s.arrived;
  const bob = walking ? tick % 2 : m.state === "작업 중" ? tick % 2 : 0;
  if (walking) {
    p(x - 6, y - 1, 12, 3, "#00000026");
    const step = tick % 2 ? 2 : -2;
    p(x - 4, y - 8, 3, 8 + Math.min(0, step), "#2f3a4d");
    p(x + 1, y - 8, 3, 8 - Math.max(0, step), "#2f3a4d");
  }
  const top = walking ? y - 30 : y - 26;
  // body
  p(x - 6, top + 11 - bob, 12, walking ? 12 : 13, m.color);
  p(x - 6, top + 11 - bob, 12, 2, "#ffffff30");
  // arms: typing at desk
  if (s.pose === "desk" && s.arrived) {
    p(x - 9, top + 14 - bob, 3, 8, m.color);
    p(x + 6, top + 14 - bob, 3, 8, m.color);
    p(x - 9, top + 21 - (tick % 2), 3, 2, look.skin);
    p(x + 6, top + 21 - ((tick + 1) % 2), 3, 2, look.skin);
  } else {
    p(x - 8, top + 13 - bob, 2, 8, m.color);
    p(x + 6, top + 13 - bob, 2, 8, m.color);
  }
  // head
  p(x - 5, top - bob, 10, 11, look.skin);
  p(x - 3, top + 5 - bob, 2, 2, "#262626");
  p(x + 1, top + 5 - bob, 2, 2, "#262626");
  if (look.style === "part") {
    p(x - 6, top - 2 - bob, 12, 4, look.hair);
    p(x - 6, top + 1 - bob, 3, 4, look.hair);
  } else if (look.style === "long") {
    p(x - 6, top - 2 - bob, 12, 4, look.hair);
    p(x - 7, top - bob, 3, 13, look.hair);
    p(x + 4, top - bob, 3, 13, look.hair);
  } else if (look.style === "spiky") {
    p(x - 6, top - 2 - bob, 12, 3, look.hair);
    for (let i = -6; i < 6; i += 3) p(x + i, top - 4 - bob, 2, 2, look.hair);
  } else {
    p(x - 6, top - 3 - bob, 12, 4, look.hair);
    p(x - 1, top + 1 - bob, 8, 2, look.hair);
    p(x - 7, top + 3 - bob, 2, 5, "#9aa4b2");
  }
  if (m.id === "codex") p(x - 1, top + 12 - bob, 2, 5, "#2b3c61");
}

function tag(ctx, text, ax, ay, bg, fg, bold = false, size = 15) {
  ctx.font = `${bold ? "bold " : ""}${size}px ${FONT}`;
  const w = ctx.measureText(text).width;
  const x = ax * S - w / 2,
    y = ay * S;
  if (bg) {
    ctx.fillStyle = bg;
    ctx.fillRect(Math.round(x - 6), Math.round(y - size / 2 - 3), Math.round(w + 12), size + 6);
  }
  ctx.fillStyle = fg;
  ctx.fillText(text, Math.round(x), Math.round(y + 1));
  ctx.font = `12px ${FONT}`;
}

function bubble(ctx, raw, ax, ay, border = "#22304a") {
  const text = raw.length > 11 ? raw.slice(0, 10) + "…" : raw;
  ctx.font = `15px ${FONT}`;
  const w = Math.ceil(ctx.measureText(text).width) + 16;
  const x = Math.round(Math.min(ART_W * S - w - 4, Math.max(4, ax * S - w / 2))),
    y = Math.round(ay * S - 28);
  ctx.fillStyle = border;
  ctx.fillRect(x - 2, y, w + 4, 28);
  ctx.fillRect(x, y - 2, w, 32);
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(x, y, w, 28);
  ctx.fillStyle = border;
  ctx.fillRect(ax * S - 4, y + 30, 8, 2);
  ctx.fillRect(ax * S - 2, y + 32, 4, 2);
  ctx.fillStyle = "#1f2633";
  ctx.fillText(text, x + 8, y + 15);
}

function note(ctx, lines, ax, ay) {
  ctx.font = `13px ${FONT}`;
  const w = Math.max(...lines.map((l) => ctx.measureText(l).width)) + 14;
  const x = ax * S - w,
    y = ay * S;
  ctx.fillStyle = "#fff3b0";
  ctx.fillRect(x, y, w, 10 + lines.length * 17);
  ctx.fillStyle = "#c9a227";
  ctx.fillRect(x, y, w, 3);
  ctx.fillStyle = "#5b4510";
  lines.forEach((l, i) => ctx.fillText(l, x + 7, y + 14 + i * 17));
  ctx.font = `12px ${FONT}`;
}
