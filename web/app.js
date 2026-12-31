"use strict";
const $ = (s, el = document) => el.querySelector(s);
const main = $("#main");
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
// whose games: ?player=name. Without it the page asks first.
const asked = new URLSearchParams(location.search).get("player");
const WHO = "ashfri10";
const STATIC = !!window.STATIC; // the online copy: ready-made files, nothing to ask a server to do
const address = url => {
  if (!STATIC) return WHO ? url + "?player=" + encodeURIComponent(WHO) : url;
  const name = url.slice("/api/".length);
  return "api/" + (name === "players" || name === "pieces" || name === "built" || name === "puzzles" ? "" : WHO + "/") + name + ".json";
};
const api = async (url, body) => {
  if (STATIC && url.startsWith("/api/game/local-")) return Local.game(url.slice("/api/game/".length));
  const r = await fetch(address(url), body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined);
  if (STATIC && !r.ok) throw new Error("Not found. Try again in a minute.");
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || "Something went wrong");
  return data;
};
let PIECES = null, ME = null, keyHandler = null, timer = null;

const ORDER = ["brilliant", "great", "book", "best", "excellent", "good", "inaccuracy", "mistake", "miss", "blunder"];
const ICON = { brilliant: "!!", great: "!", book: "B", best: "★", excellent: "✓+", good: "✓", inaccuracy: "?!", mistake: "?", miss: "✕", blunder: "??" };
const WORD = { brilliant: "is brilliant", great: "is a great move", book: "is a book move", best: "is best", excellent: "is excellent", good: "is good", inaccuracy: "is an inaccuracy", mistake: "is a mistake", miss: "is a miss", blunder: "is a blunder" };
const tag = l => `<span class="tag ${l}">${ICON[l]}</span>`;
const date = t => t ? new Date(t * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "2-digit" }) : "";
const evalText = (cp, mate) => mate ? (mate > 0 ? "M" : "-M") + Math.abs(mate) : Math.abs(cp) > 9000 ? (cp > 0 ? "1-0" : "0-1") : (cp >= 0 ? "+" : "") + (cp / 100).toFixed(2);
const winW = cp => 1 / (1 + Math.exp(-0.00368208 * Math.max(-10000, Math.min(10000, cp))));

/* ---------- board ---------- */
const xy = (sq, flip) => {
  const f = sq.charCodeAt(0) - 97, r = +sq[1] - 1;
  return [(flip ? 7 - f : f) * 45, (flip ? r : 7 - r) * 45];
};
function board(fen, { flip = false, last = null, arrow = null, selected = null, badge = null, ink = "#2f7d32" } = {}) {
  let s = `<svg class="board" viewBox="0 0 360 360">`;
  for (let r = 0; r < 8; r++) for (let f = 0; f < 8; f++) {
    const name = "abcdefgh"[f] + (r + 1), [x, y] = xy(name, flip);
    const on = (last && (last.slice(0, 2) === name || last.slice(2, 4) === name)) || selected === name;
    s += `<rect data-sq="${name}" x="${x}" y="${y}" width="45" height="45" fill="${(r + f) % 2 ? (on ? "#cdd26a" : "#ebecd0") : (on ? "#aaa23a" : "#739552")}"/>`;
  }
  fen.split(" ")[0].split("/").forEach((row, i) => {
    let f = 0;
    for (const c of row) {
      if (/\d/.test(c)) { f += +c; continue; }
      const [x, y] = xy("abcdefgh"[f] + (8 - i), flip);
      s += `<g transform="translate(${x},${y})" pointer-events="none">${PIECES[c]}</g>`;
      f++;
    }
  });
  for (let i = 0; i < 8; i++) {
    s += `<text x="${i * 45 + 36}" y="357" font-size="9" fill="#333" pointer-events="none">${"abcdefgh"[flip ? 7 - i : i]}</text>`;
    s += `<text x="2" y="${i * 45 + 11}" font-size="9" fill="#333" pointer-events="none">${flip ? i + 1 : 8 - i}</text>`;
  }
  if (arrow) {
    const [ax, ay] = xy(arrow.slice(0, 2), flip).map(v => v + 22.5), [bx, by] = xy(arrow.slice(2, 4), flip).map(v => v + 22.5);
    const a = Math.atan2(by - ay, bx - ax), c = Math.cos(a), n = Math.sin(a), ex = bx - 13 * c, ey = by - 13 * n;
    s += `<g opacity=".85" pointer-events="none"><line x1="${ax}" y1="${ay}" x2="${ex}" y2="${ey}" stroke="${ink}" stroke-width="7"/>` +
      `<polygon points="${bx},${by} ${ex - 9 * n},${ey + 9 * c} ${ex + 9 * n},${ey - 9 * c}" fill="${ink}"/></g>`;
  }
  if (badge) {
    const [x, y] = xy(badge.square, flip);
    const px = Math.min(x + 31, 341), py = Math.max(y - 5, 1);
    s += `<g class="${badge.label}" pointer-events="none"><rect x="${px}" y="${py}" width="18" height="18" style="fill:var(--c)" stroke="#fff"/>` +
      `<text x="${px + 9}" y="${py + 13}" text-anchor="middle" font-size="11" font-weight="700" fill="#fff">${ICON[badge.label]}</text></g>`;
  }
  return s + "</svg>";
}

/* ---------- what to work on ---------- */
const diagram = (x, arrow, flip, dots) => `<div class="box"><b>${x.title}</b><div style="margin:8px 0">${board(x.fen, { arrow, flip })}</div>
  <table>${x.rows.map(r => `<tr><td><b>7${dots}${r[0]}</b></td><td>${r[1]}</td><td>${r[2]}</td></tr>`).join("")}</table></div>`;
function carry(d) {
  const w = d.system.white.system, b = d.system.black.system, o = d.system.white.other, k = d.system.black.other;
  const worse = (x, y, more, same) => Math.abs(x - y) < same ? "about the same" : "as " + ((more ? x < y : x > y) ? "White" : "Black");
  const says = (c, s, x) => `<div><b>As ${c}:</b> ${s.score}% score with it, ${x.score}% without. ${s.serious} serious mistakes per 100 moves with it, ${x.serious} without. ${
    s.score >= x.score + 3 ? "It is winning you games." : s.serious < x.serious ? "You play it cleaner, but it is not winning you more games yet." : "No clear gain yet."}</div>`;
  return `<div class="box">${says("White", w, o)}${says("Black", b, k)}</div>
  <table><tr><th>Carries across both colours</th><th>White</th><th>Black</th><th>Where to work</th></tr>
    <tr><td>Castle by move 10</td><td>${w.castled}%</td><td>${b.castled}%</td><td>${worse(w.castled, b.castled, true, 5)}</td></tr>
    <tr><td>Break in the centre by move 12</td><td>${w.centre}%</td><td>${b.centre}%</td><td>${worse(w.centre, b.centre, true, 5)}</td></tr>
    <tr><td>Serious mistakes in moves 1-12, per 100</td><td>${w.opening_errors}</td><td>${b.opening_errors}</td><td>${worse(w.opening_errors, b.opening_errors, false, 1)}</td></tr>
    <tr><td>When they push past your c-pawn</td><td>...d4: play e3</td><td>d5: play ...e6</td><td>both</td></tr></table>`;
}
const bar = (v, max) => `<div style="background:#777;height:9px;width:${max ? Math.round(v / max * 100) : 0}%"></div>`;
const val = (v, unit = "") => v == null ? "-" : v + unit;
function count(list) {
  const m = new Map();
  for (const v of list) m.set(v, (m.get(v) || 0) + 1);
  return [...m].sort((a, b) => b[1] - a[1]);
}

function ratingChart(points) {
  if (points.length < 2) return "";
  const rs = points.map(p => p.r), lo = Math.min(...rs), hi = Math.max(...rs);
  const path = points.map((p, i) => `${i ? "L" : "M"}${(i / (points.length - 1) * 1000).toFixed(1)},${(120 - (p.r - lo) / (hi - lo || 1) * 110).toFixed(1)}`).join("");
  return `<svg class="chart" viewBox="0 0 1000 130" preserveAspectRatio="none"><path d="${path}" fill="none" stroke="#86b04a" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>
    <div class="dim">${lo} to ${hi}, game by game, ${date(points[0].t)} to ${date(points.at(-1).t)}</div>`;
}

async function home() {
  const d = await api("/api/report");
  return friendHome(d);
}

/* ---------- game list ---------- */
const result = s => s == null ? "-" : s === 1 ? `<span class="res won">won</span>` : s === 0 ? `<span class="res lost">lost</span>` : `<span class="res draw">draw</span>`;
let gameFilter = "all";
async function games() {
  const all = await api("/api/games");
  const draw = () => {
    const list = all.filter(g => gameFilter === "all" || (gameFilter === "system" ? g.system : gameFilter === "lost" ? g.score === 0 : g.color === gameFilter));
    $("#list").innerHTML = `<table><tr><th>Date</th><th>You</th><th>Opponent</th><th>Result</th><th>Accuracy</th><th>Blunders</th><th>Opening</th></tr>
      ${list.slice(0, 1000).map(g => `<tr class="click" data-go="#game/${g.id}"><td>${date(g.end)}</td><td>${g.mine ? g.color : "-"}</td><td>${esc(g.opponent)} ${g.opponent_rating || ""}</td>
      <td>${result(g.score)}</td><td>${val(g.accuracy)}</td><td>${g.blunders}</td><td class="dim">${esc(g.opening)}</td></tr>`).join("")}</table>`;
    for (const b of main.querySelectorAll("[data-f]")) b.classList.toggle("on", b.dataset.f === gameFilter);
  };
  const done = STATIC ? await api("/api/done") : {};
  main.innerHTML = `<div class="box"><b>Review a game by pasting it</b><div class="dim">Paste a PGN (chess.com: Share, then PGN). Finished games only.</div>
    <div>A lighter engine reviews PGN games right away. Then wait 30 minutes and the actual engine reviews it.</div>
    <div class="dim">The actual engine only picks up your own chess.com games, and it can sometimes take longer. Other pasted games keep the lighter review.</div>
    <textarea id="pgn"></textarea><button id="go">Review it</button> <span id="msg" class="dim"></span></div>
    ${Local.all().length ? `<div class="box"><b>Pasted on this device</b><table><tr><th>Date</th><th>White</th><th>Black</th><th>Lighter review</th><th>Actual engine</th></tr>
      ${Local.all().map(x => `<tr><td>${date(x.review.end)}</td><td>${esc(x.review.sides.white.name)}</td><td>${esc(x.review.sides.black.name)}</td>
        <td><a href="#game/${x.id}">open</a></td><td>${done[x.key] ? `<a href="#game/${done[x.key]}">ready, open</a>` : `<span class="dim">not yet</span>`}</td></tr>`).join("")}</table></div>` : ""}
    <div class="btns">${[["all", "All"], ["white", "White"], ["black", "Black"], ...(ME.owner ? [["system", "System games"]] : []), ["lost", "Losses"]].map(([f, n]) => `<button data-f="${f}">${n}</button>`).join("")}</div><div id="list"></div>`;
  for (const b of main.querySelectorAll("[data-f]")) b.onclick = () => { gameFilter = b.dataset.f; draw(); };
  $("#go").onclick = async () => {
    $("#go").disabled = true; $("#msg").textContent = "Analysing...";
    try {
      const id = STATIC ? await Local.review($("#pgn").value, t => $("#msg").textContent = t)
        : (await api("/api/pgn", { pgn: $("#pgn").value })).id;
      if ((location.hash.slice(1).split("/")[0] || "home") === "games") location.hash = "#game/" + id; // unless they have moved on
    }
    catch (e) { $("#msg").textContent = e.message; $("#go").disabled = false; }
  };
  draw();
}

/* ---------- daily games, kept apart from rapid ---------- */
async function daily() {
  const list = await api("/api/daily");
  const mine = list.filter(g => g.mine && g.score != null);
  const count = v => mine.filter(g => g.score === v).length;
  const acc = list.filter(g => g.accuracy != null);
  main.innerHTML = `<div class="row">
      <div class="box"><div class="big">${mine[0]?.rating ?? "-"}</div>daily rating after your last completed game</div>
      <div class="box"><div class="big">${count(1)} / ${count(0.5)} / ${count(0)}</div>won / drawn / lost</div>
      <div class="box"><div class="big">${acc.length ? (acc.reduce((t, g) => t + g.accuracy, 0) / acc.length).toFixed(1) : "-"}</div>accuracy</div>
    </div>
    <div class="box dim">Completed games only. A game still being played is never fetched or analysed, because engine help on it would break chess.com's fair play rules.</div>
    <table><tr><th>Finished</th><th>You</th><th>Opponent</th><th>Result</th><th>Accuracy</th><th>Blunders</th><th>Opening</th></tr>
      ${list.map(g => `<tr class="click" data-go="#game/${g.id}"><td>${date(g.end)}</td><td>${g.color}</td><td>${esc(g.opponent)} ${g.opponent_rating || ""}</td>
      <td>${result(g.score)}</td><td>${val(g.accuracy)}</td><td>${g.blunders}</td><td class="dim">${esc(g.opening)}</td></tr>`).join("")}</table>`;
}

/* ---------- blitz and bullet, kept apart from rapid ---------- */
async function fast() {
  const list = await api("/api/fast");
  main.innerHTML = `<div class="box dim">Blitz and bullet games. They are not counted in the advice: with so little time the mistakes are different ones.</div>
    <table><tr><th>Date</th><th>You</th><th>Opponent</th><th>Result</th><th>Accuracy</th><th>Blunders</th><th>Opening</th></tr>
      ${list.map(g => `<tr class="click" data-go="#game/${g.id}"><td>${date(g.end)}</td><td>${g.color}</td><td>${esc(g.opponent)} ${g.opponent_rating || ""}</td>
      <td>${result(g.score)}</td><td>${val(g.accuracy)}</td><td>${g.blunders}</td><td class="dim">${esc(g.opening)}</td></tr>`).join("")}</table>`;
}

/* ---------- brilliant and tricky moves ---------- */
let bestAll = { brilliant: false, tricky: false };
async function best() {
  const d = await api("/api/highlights");
  const card = (x, text) => `<div class="box click" data-go="#game/${x.game}/${x.ply + 1}">
    <b>${x.n}${x.color === "white" ? "." : "..."} ${esc(x.san)}</b> <span class="dim">against ${esc(x.opponent)}, ${date(x.end)}, ${x.kind}</span> ${x.score == null ? "" : result(x.score)}
    <div style="margin:8px 0">${board(x.fen, { flip: x.color === "black", arrow: x.uci })}</div>${text}</div>`;
  const section = (key, title, intro, text) => {
    const list = d[key], shown = bestAll[key] ? list : list.slice(0, 9);
    return `<h2>${title} (${list.length})</h2><div class="box dim">${intro}</div>
      <div class="cols">${shown.map(x => card(x, text(x))).join("") || `<div class="box">None yet.</div>`}</div>
      ${list.length > shown.length ? `<div class="btns"><button data-all="${key}">Show all ${list.length}</button></div>` : ""}`;
  };
  const draw = () => {
    main.innerHTML = section("brilliant", "Brilliant moves", "A sound move that newly offers a piece. The arrow is your move.", () => "") +
      section("tricky", "Tricky moves that worked", `A sound move that left them only one good answer, not an obvious one, and they missed it. They found the answer ${d.found} other times.`,
        x => `<div>Their answer had to be <b>${esc(x.answer)}</b>. They played <b>${esc(x.played)}</b>.</div>`);
    for (const b of main.querySelectorAll("[data-all]")) b.onclick = () => { bestAll[b.dataset.all] = true; draw(); };
  };
  draw();
}

/* ---------- one game ---------- */
async function game(id, start) {
  const g = await api("/api/game/" + id);
  const mine = g.sides.black.name.toLowerCase() === ME.user ? "black" : "white";
  let flip = mine === "black", ply = start ? Math.min(+start, g.moves.length) : 0, showBest = false, showMore = false, playing = false, step = null; // step: place in the "what happens next" line
  const n = g.moves.length;
  const other = mine === "white" ? "black" : "white";
  const startFen = n ? g.moves[0].fen_before : "8/8/8/8/8/8/8/8";

  main.innerHTML = `<div class="review"><div>
      <div class="player" id="top"></div>
      <div class="boardwrap"><div class="evalbar" id="evalbar"><div></div><span></span></div><div style="flex:1" id="board"></div></div>
      <div class="player" id="bottom"></div></div>
    <div>
      <div class="say" id="say"></div>
      <div class="btns"><button id="explain">Explain</button><button id="best">Best</button><button id="after">What happens next</button><button id="next">Next key move</button></div>
      <div class="moves" id="moves"></div>
      <svg class="graph" id="graph" viewBox="0 0 1000 100" preserveAspectRatio="none"></svg>
      <div class="btns"><button data-n="first">|&lt;</button><button data-n="prev">&lt;</button><button data-n="play">&#9654;</button><button data-n="nxt">&gt;</button><button data-n="last">&gt;|</button><button data-n="flip">Flip</button></div>
    </div></div><div id="time"></div><div id="summary"></div>`;

  const time = s => s == null ? "-" : `${Math.floor(Math.round(s) / 60)}:${String(Math.round(s) % 60).padStart(2, "0")}`;
  const took = s => s == null ? "" : s < 10 ? s.toFixed(1) + "s" : time(s);
  const who = color => {
    const theirs = g.moves.filter(m => m.color === color);
    const done = theirs.filter(m => m.ply < ply);
    // before their first move the clock shows the full starting time
    const left = done.length ? done.at(-1).left : theirs[0]?.left != null ? theirs[0].left + theirs[0].spent : null;
    const moving = ply < n && g.moves[ply].color === color;
    const used = done.length && done.at(-1).ply === ply - 1 ? done.at(-1).spent : null;
    return `<span>${esc(g.sides[color].name)} ${g.sides[color].rating ? "(" + g.sides[color].rating + ")" : ""}</span>
      <span class="timer">${used != null ? `<span class="dim">took ${took(used)}</span>` : ""}${left == null ? "" : `<span class="clock${moving ? " on" : ""}${left < 60 ? " low" : ""}">${time(left)}</span>`}</span>`;
  };

  $("#moves").innerHTML = Array.from({ length: Math.ceil(n / 2) }, (_, i) => `<div class="line"><span class="dim">${i + 1}.</span>${[0, 1].map(k => {
    const m = g.moves[i * 2 + k];
    return m ? `<span class="${m.label}" data-p="${i * 2 + k + 1}">${["best", "excellent", "good"].includes(m.label) ? "" : tag(m.label)}${esc(m.san)}<small>${took(m.spent)}</small></span>` : "<span></span>";
  }).join("")}</div>`).join("");

  const pts = [50, ...g.moves.map(m => 100 - winW(m.eval) * 100)];
  const gx = i => n ? i / n * 1000 : 0;
  const graphBase = `<polygon points="0,100 ${pts.map((y, i) => `${gx(i)},${y}`).join(" ")} 1000,100" fill="#eee"/><line x1="0" y1="50" x2="1000" y2="50" stroke="#888" vector-effect="non-scaling-stroke"/>` +
    g.moves.map((m, i) => ["brilliant", "great", "mistake", "miss", "blunder"].includes(m.label) ? `<g class="${m.label}"><rect x="${gx(i + 1) - 5}" y="${pts[i + 1] - 4}" width="10" height="8" style="fill:var(--c)"/></g>` : "").join("");

  const side = c => c === mine ? "You" : "They";
  const gainText = (m, punisher) => {
    if (m.next_mate) return `It ends in forced mate.`;
    const worth = m.next_gain, who = punisher === mine ? "you" : "they";
    if (worth <= -1) return `${who === "you" ? "You" : "They"} give up material in this line, for position.`;
    if (worth < 1) return `No material changes hands in this line. The gain is position: the engine has it at ${evalText(m.eval, m.mate)}.`;
    const what = worth >= 9 ? "a queen or more" : worth >= 5 ? "about a rook" : worth >= 3 ? "about a piece" : worth === 2 ? "two pawns' worth" : "a pawn";
    return `At the end of it ${who} are <b>${what}</b> better off.`;
  };
  function drawAfter(m) {
    const punisher = m.color === "white" ? "black" : "white";
    const nextMove = m.next[step], prev = step ? m.next[step - 1] : null;
    $("#board").innerHTML = board(prev ? prev.fen : m.fen, { flip, last: prev ? prev.uci : m.uci, arrow: nextMove?.uci, ink: step % 2 ? "#c9302c" : "#2f7d32" });
    const first = Math.floor(ply / 2) + 1, offset = ply % 2;
    const line = m.next.map((s, i) => {
      const at = offset + i, num = at % 2 === 0 ? `${first + at / 2}.` : i === 0 ? `${first + (at - 1) / 2}...` : "";
      return `<span class="stp${i === step - 1 ? " on" : ""}${i % 2 ? " reply" : ""}" data-s="${i + 1}">${num}${esc(s.san)}</span>`;
    }).join(" ");
    const played = g.moves[ply];
    const did = !played ? "The game ended here." : played.uci === m.next[0]?.uci ? `In the game ${side(punisher).toLowerCase()} did play <b>${esc(played.san)}</b>.`
      : `In the game ${side(punisher).toLowerCase()} played <b>${esc(played.san)}</b> instead.`;
    const now = nextMove ? `${side(step % 2 ? m.color : punisher)} play <b>${esc(nextMove.san)}</b>${nextMove.takes ? `, taking the ${nextMove.takes}` : ""}${nextMove.check ? ", with check" : ""}${nextMove.hits.length ? `, attacking the ${nextMove.hits.join(" and the ")}` : ""}.` : gainText(m, punisher);
    $("#say").innerHTML = `<div class="head"><span>After ${esc(m.san)}: what ${punisher === mine ? "you" : "they"} can do</span><span class="ev">${evalText(m.eval, m.mate)}</span></div>
      <div>${line}</div><div class="more">${now}</div><div class="more">${did}</div>`;
  }

  function draw() {
    const m = g.moves[ply - 1];
    $("#after").classList.toggle("on", step != null);
    if (step != null) {
      drawAfter(m);
      $("#best").classList.remove("on"); $("#explain").classList.remove("on");
      return;
    }
    const fen = showBest && m ? m.fen_before : m ? m.fen : startFen;
    $("#board").innerHTML = board(fen, showBest && m ? { flip, arrow: m.best } : { flip, last: m?.uci, badge: m ? { square: m.uci.slice(2, 4), label: m.label } : null });
    const bar = $("#evalbar");
    bar.classList.toggle("flip", flip);
    bar.firstElementChild.style.height = (m ? winW(m.eval) * 100 : 50) + "%";
    // the number sits at the end of whoever is ahead: + is White, - is Black
    const num = bar.lastElementChild, cp = m ? m.eval : 0;
    const short = m?.mate ? (m.mate > 0 ? "+M" : "-M") + Math.abs(m.mate) : Math.abs(cp) > 9000 ? (cp > 0 ? "1-0" : "0-1")
      : Math.abs(cp) < 5 ? "0.0" : (cp > 0 ? "+" : "-") + (Math.abs(cp) / 100).toFixed(1);
    num.textContent = short;
    num.className = (cp >= 0 ? "w " : "b ") + ((cp >= 0) !== flip ? "low" : "high");
    $("#top").innerHTML = who(flip ? "white" : "black");
    $("#bottom").innerHTML = who(flip ? "black" : "white");
    $("#say").innerHTML = !m ? `<div class="head"><span>${esc(g.opening || "Game review")}</span></div>Press Next key move, or use the arrow keys.` :
      `<div class="head"><span>${tag(m.label)}${esc(m.san)} ${WORD[m.label]}</span><span class="ev">${evalText(m.eval, m.mate)}</span></div>` +
      (showBest ? `Best was <b>${esc(m.best_san)}</b>. ${esc(m.line)}` : esc(m.comment)) + (showMore ? `<div class="more">${esc(m.explain)}</div>` : "") +
      (m.tricky && !showBest ? `<div class="more"><b>Tricky:</b> the only good answer was <b>${esc(m.tricky.answer)}</b>${m.tricky.status === "worked" ? `, and it was missed (${esc(m.tricky.played)} instead)` : m.tricky.status === "found" ? ", and it was found" : ""}.</div>` : "");
    $("#best").classList.toggle("on", showBest);
    $("#explain").classList.toggle("on", showMore);
    for (const s of $("#moves").querySelectorAll("[data-p]")) s.classList.toggle("on", +s.dataset.p === ply);
    const on = $("#moves .on"), box = $("#moves");
    if (on) box.scrollTop = on.offsetTop - box.offsetTop - box.clientHeight / 2;
    $("#graph").innerHTML = graphBase + `<line x1="${gx(ply)}" y1="0" x2="${gx(ply)}" y2="100" stroke="#e2625c" stroke-width="2" vector-effect="non-scaling-stroke"/>`;
  }
  const stop = () => { clearInterval(timer); playing = false; };
  const go = p => { ply = Math.max(0, Math.min(n, p)); showBest = false; showMore = false; step = null; draw(); };
  const walk = s => { step = Math.max(0, Math.min(g.moves[ply - 1].next.length, s)); draw(); };
  const playLine = () => { stop(); playing = true; walk(0); timer = setInterval(() => step >= g.moves[ply - 1].next.length ? stop() : walk(step + 1), 1500); };
  const nav = k => {
    if (k === "flip") { flip = !flip; return draw(); }
    if (step != null) { // inside the line the arrows walk through it
      if (k === "play") return playing ? stop() : playLine();
      stop(); return walk({ first: 0, prev: step - 1, nxt: step + 1, last: 99 }[k]);
    }
    if (k === "play") { if (playing) return stop(); playing = true; timer = setInterval(() => ply >= n ? stop() : go(ply + 1), 900); return; }
    stop(); go({ first: 0, prev: ply - 1, nxt: ply + 1, last: n }[k]);
  };
  for (const b of main.querySelectorAll("[data-n]")) b.onclick = () => nav(b.dataset.n);
  $("#moves").onclick = e => { const s = e.target.closest("[data-p]"); if (s) { stop(); go(+s.dataset.p); } };
  $("#graph").onclick = e => { const r = e.currentTarget.getBoundingClientRect(); stop(); go(Math.round((e.clientX - r.left) / r.width * n)); };
  $("#best").onclick = () => { if (ply) { stop(); step = null; showBest = !showBest; draw(); } };
  $("#after").onclick = () => {
    if (!ply || !g.moves[ply - 1].next.length) return;
    if (step != null) { stop(); step = null; return draw(); }
    showBest = false; showMore = false; playLine();
  };
  $("#say").onclick = e => { const s = e.target.closest("[data-s]"); if (s) { stop(); walk(+s.dataset.s); } };
  $("#explain").onclick = () => { if (ply) { stop(); step = null; showMore = !showMore; draw(); } };
  $("#next").onclick = () => {
    stop();
    const i = g.moves.findIndex((m, i) => i >= ply && m.color === mine && ["brilliant", "great", "inaccuracy", "mistake", "miss", "blunder"].includes(m.label));
    go(i < 0 ? n : i + 1);
  };
  keyHandler = e => { const k = { ArrowLeft: "prev", ArrowRight: "nxt", ArrowUp: "first", ArrowDown: "last" }[e.key]; if (k) { e.preventDefault(); nav(k); } };

  $("#time").innerHTML = timeSection(g, mine, other);
  $("#time").onclick = e => { const t = e.target.closest("[data-jump]"); if (t) { stop(); go(+t.dataset.jump); window.scrollTo(0, 0); } };
  const A = g.sides[mine], B = g.sides[other];
  const row = (name, a, b) => `<tr><td>${name}</td><td>${a}</td><td>${b}</td></tr>`;
  $("#summary").innerHTML = `<h2>Game review</h2><div class="cols">
      <div><table><tr><th></th><th>${esc(A.name)}</th><th>${esc(B.name)}</th></tr>
        ${row("Accuracy", `<b>${val(A.accuracy)}</b>`, `<b>${val(B.accuracy)}</b>`)}
        ${row("Game rating (rough guess)", val(A.estimate), val(B.estimate))}
        ${ORDER.map(l => row(tag(l) + l[0].toUpperCase() + l.slice(1), A.counts[l] || 0, B.counts[l] || 0)).join("")}</table>
        ${g.chesscom ? `<div class="dim">chess.com's own accuracy: ${g.chesscom[mine]} and ${g.chesscom[other]}.</div>` : ""}
        ${g.url ? `<div class="dim"><a href="${esc(g.url)}" target="_blank" rel="noopener">Open on chess.com</a></div>` : ""}</div>
      <div>${Object.entries(A.notes).map(([k, v]) => `<div class="box note ${v.grade}"><b>${k}${v.acc != null ? " · " + v.acc : ""}</b><div>${esc(v.text)}</div></div>`).join("")}</div>
    </div>`;
  draw();
}

/* ---------- time: you against them ---------- */
const YOU = "#338ced", THEM = "#e76624";
function timeSection(g, mine, other) {
  const rows = c => g.moves.filter(m => m.color === c && m.spent != null);
  const me = rows(mine), them = rows(other);
  if (!me.length || !them.length) return "";
  const no = m => Math.floor(m.ply / 2) + 1;
  const count = no(g.moves.at(-1)), start = me[0].left + me[0].spent;
  const W = 1000, x = i => (i / count) * W;
  const longest = Math.max(...me.concat(them).map(m => m.spent), 1);
  const line = (list, colour) => `<polyline fill="none" stroke="${colour}" stroke-width="2" vector-effect="non-scaling-stroke" points="0,4 ${list.map(m => `${x(no(m))},${126 - m.left / start * 122}`).join(" ")}"/>`;
  const bars = (list, colour, shift) => list.map(m => {
    const h = Math.max(1, m.spent / longest * 122), w = W / count * 0.38;
    return `<rect x="${x(no(m) - 1) + W / count * 0.1 + shift * w}" y="${126 - h}" width="${w * 0.9}" height="${h}" fill="${colour}"/>`;
  }).join("");
  const hover = Array.from({ length: count }, (_, i) => {
    const say = c => { const m = g.moves[i * 2 + (c === "black")]; return m ? `${g.sides[c].name} ${m.san}: ${m.spent == null ? "-" : m.spent.toFixed(1) + "s"}` : ""; };
    return `<rect x="${x(i)}" y="0" width="${W / count}" height="130" fill="transparent" data-jump="${i * 2 + 1 + (mine === "black")}"><title>Move ${i + 1}\n${esc(say(mine))}\n${esc(say(other))}</title></rect>`;
  }).join("");
  const chart = inner => `<svg class="chart timechart" viewBox="0 0 ${W} 130" preserveAspectRatio="none"><line x1="0" y1="126" x2="${W}" y2="126" stroke="#666" vector-effect="non-scaling-stroke"/>${inner}${hover}</svg>`;
  const avg = l => l.length ? (l.reduce((t, m) => t + m.spent, 0) / l.length).toFixed(1) + "s" : "-";
  const slips = l => l.filter(m => ["mistake", "miss", "blunder"].includes(m.label)).length;
  const stages = [[1, 10], [11, 20], [21, 30], [31, 999]].filter(([lo]) => lo <= count).map(([lo, hi]) => {
    const pick = l => l.filter(m => no(m) >= lo && no(m) <= hi);
    return `<tr><td>Moves ${lo}${hi > 900 ? " on" : "-" + Math.min(hi, count)}</td><td>${avg(pick(me))}</td><td>${avg(pick(them))}</td><td>${slips(pick(me))}</td><td>${slips(pick(them))}</td></tr>`;
  }).join("");
  const key = `<span class="key" style="background:${YOU}"></span>You <span class="key" style="background:${THEM}"></span>${esc(g.sides[other].name)}`;
  return `<h2>Time: you and your opponent</h2><div class="dim">${key}</div>
    <div>Seconds spent on each move (tallest: ${longest.toFixed(0)}s)</div>${chart(bars(me, YOU, 0) + bars(them, THEM, 1))}
    <div style="margin-top:8px">Clock left</div>${chart(line(me, YOU) + line(them, THEM))}
    <table style="margin-top:8px"><tr><th></th><th>Your time per move</th><th>Theirs</th><th>Your serious mistakes</th><th>Theirs</th></tr>${stages}</table>`;
}

/* ---------- practice on your own mistakes ---------- */
let practiceSystem = false;
const solved = new Set(JSON.parse(localStorage.getItem("solved") || "[]"));
async function practice() {
  if (practiceSource === "lichess") return lichess();
  const d = await api("/api/report");
  const key = p => p.game + ":" + p.ply;
  let list = [], at = 0, selected = null, state = "ask";
  const pick = () => {
    list = d.puzzles.filter(p => !practiceSystem || p.system);
    list.sort((a, b) => solved.has(key(a)) - solved.has(key(b)));
    at = 0; selected = null; state = "ask"; draw();
  };
  function draw() {
    const p = list[at];
    if (!p) { main.innerHTML = sourceButtons() + `<div class="box">No positions yet.</div>`; return; }
    const flip = p.color === "black";
    const text = { ask: `You played <b>${esc(p.played)}</b> here. Find something much better.`, wrong: "Not that one. Try again.",
      right: `Yes: <b>${esc(p.best_san)}</b>. It ${esc(p.why)}.`, shown: `It was <b>${esc(p.best_san)}</b>: it ${esc(p.why)}.` }[state];
    const done = state === "right" || state === "shown";
    main.innerHTML = `${sourceButtons()}<div class="review"><div id="board">${board(p.fen, { flip, selected, arrow: done ? p.best : null })}</div><div>
      <div class="say"><div class="head"><span>${p.color === "white" ? "White" : "Black"} to move</span><span class="ev">${at + 1} / ${list.length}</span></div>${text}</div>
      <div class="btns"><button id="show">Show answer</button><button id="nextp">Next</button></div>
      <div class="btns">${ME.owner ? `<button id="sys" class="${practiceSystem ? "on" : ""}">Only system games</button>` : ""}<button data-go="#game/${p.game}/${p.ply + 1}">See the game</button></div>
      <div class="box dim">${list.filter(x => solved.has(key(x))).length} of ${list.length} solved. These are positions from your own games where you missed something clear.</div></div></div>`;
    $("#show").onclick = () => { state = "shown"; selected = null; draw(); };
    $("#nextp").onclick = () => { at = (at + 1) % list.length; state = "ask"; selected = null; draw(); };
    if (ME.owner) $("#sys").onclick = () => { practiceSystem = !practiceSystem; pick(); };
    $("#board").onclick = e => {
      const sq = e.target.dataset?.sq;
      if (!sq || state === "right" || state === "shown") return;
      if (selected && selected !== sq) {
        if (selected + sq === p.best.slice(0, 4)) { state = "right"; solved.add(key(p)); localStorage.setItem("solved", JSON.stringify([...solved])); selected = null; return draw(); }
        const ownPiece = pieceAt(p.fen, sq);
        if (ownPiece && (ownPiece === ownPiece.toUpperCase()) === (p.color === "white")) selected = sq;
        else { state = "wrong"; selected = null; }
      } else selected = sq;
      draw();
    };
  }
  pick();
}
function pieceAt(fen, sq) {
  const row = fen.split(" ")[0].split("/")[8 - +sq[1]];
  let f = 0;
  for (const c of row) {
    if (/\d/.test(c)) f += +c;
    else { if (f === sq.charCodeAt(0) - 97) return c; f++; }
  }
  return null;
}

/* ---------- first screen ---------- */
async function chooser() {
  document.body.classList.add("choosing");
  const list = await api("/api/players");
  main.innerHTML = `<h2>Choose the player</h2><div class="row">${list.map(p =>
    `<a class="box pick" href="?player=${encodeURIComponent(p.user)}"><div class="big">${esc(p.name)}</div>${p.games} games reviewed</a>`).join("")}</div>`;
}

/* ---------- pages ---------- */
async function route() {
  clearInterval(timer); keyHandler = null;
  if (!WHO) return chooser();
  const [page, a, b] = (location.hash.slice(1) || "home").split("/");
  for (const l of document.querySelectorAll("nav a")) l.classList.toggle("on", l.hash === "#" + page);
  main.innerHTML = "Loading...";
  try {
    if (!ME) {
      ME = await api("/api/me");
      document.title = ME.name + " chess review";
      if (!ME.owner) $("nav a[href='#practice']").insertAdjacentHTML("beforebegin", `<a href="#fast">Blitz &amp; bullet</a>`);
      $("nav .grow").insertAdjacentHTML("afterend", `<span class="who">${esc(ME.name)}</span>`);
    }
    for (const l of document.querySelectorAll("nav a")) l.classList.toggle("on", l.hash === "#" + page);
    PIECES ||= await api("/api/pieces");
    await ({ home, games, daily, fast, best, practice, game: () => game(a, b) }[page] || home)();
  } catch (e) { main.innerHTML = `<div class="box">${esc(e.message)}</div>`; }
  window.scrollTo(0, 0);
}
document.addEventListener("keydown", e => { if (!e.target.matches?.("textarea")) keyHandler?.(e); });
document.addEventListener("click", e => { const t = e.target.closest("[data-go]"); if (t) location.hash = t.dataset.go; });
// The server looks for new games by itself; pick them up here without interrupting a review or a puzzle.
let seen = null;
async function watchStatus() {
  if (STATIC) {
    $("#refresh").hidden = true;
    try {
      const t = (await api("/api/built")).time;
      $("#status").textContent = "Updated " + new Date(t * 1000).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
    } catch (e) { /* it shows on the next try */ }
    return;
  }
  if (!WHO) return;
  try {
    const s = await api("/api/status");
    $("#status").textContent = s.text;
    if (seen !== null && s.added > seen && !s.busy) {
      const page = location.hash.slice(1).split("/")[0] || "home";
      if (page === "home" || page === "daily" || page === "fast" || page === "best" || (page === "games" && !$("#pgn")?.value)) route();
    }
    if (!s.busy) seen = s.added;
  } catch (e) { $("#status").textContent = "The site is not running."; }
}
setInterval(watchStatus, 5000);
watchStatus();
$("#refresh").onclick = async () => { await api("/api/refresh", {}); watchStatus(); };
window.addEventListener("hashchange", route);
route();
