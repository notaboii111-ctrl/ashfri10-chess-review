"use strict";
// Practice with puzzles from lichess (their puzzle database is public domain). Uses helpers from app.js.
let practiceSource = "own", puzzleTheme = null, puzzleLevel = null;
const THEMES = { fork: "Forks", pin: "Pins", skewer: "Skewers", discoveredAttack: "Discovered attacks", hangingPiece: "Free pieces",
  trappedPiece: "Trapped pieces", mateIn1: "Mate in 1", mateIn2: "Mate in 2", backRankMate: "Back rank mates" };
// which of your missed tactics each set trains
const TRAINS = { fork: "fork", pin: "pin", skewer: "skewer", discoveredAttack: "discovered attack", hangingPiece: "free piece", mateIn1: "mating attack" };
const sourceButtons = () => `<div class="btns"><button data-source="own" class="${practiceSource === "own" ? "on" : ""}">Your own mistakes</button>
  <button data-source="lichess" class="${practiceSource === "lichess" ? "on" : ""}">Lichess puzzles</button></div>`;
document.addEventListener("click", e => {
  const b = e.target.closest("[data-source]");
  if (b && b.dataset.source !== practiceSource) { practiceSource = b.dataset.source; route(); }
});

async function lichess() {
  const [data, report] = await Promise.all([api("/api/puzzles"), api("/api/report")]);
  const missed = Object.fromEntries(report.missed);
  puzzleLevel ||= localStorage.getItem("puzzleLevel") || (ME.owner ? "hard" : "medium");
  puzzleTheme ||= Object.keys(TRAINS).filter(t => data.themes[t]).sort((a, b) => (missed[TRAINS[b]] || 0) - (missed[TRAINS[a]] || 0))[0] || Object.keys(data.themes)[0];
  const done = new Set(JSON.parse(localStorage.getItem("puzzlesDone") || "[]"));
  let list = [], at = 0, step = 0, selected = null, state = "ask";
  const pick = () => {
    list = data.themes[puzzleTheme].filter(p => p.level === puzzleLevel);
    list.sort((a, b) => done.has(a.id) - done.has(b.id)); // unsolved first
    at = 0; step = 0; selected = null; state = "ask"; draw();
  };
  function finish() {
    state = "right"; done.add(list[at].id);
    localStorage.setItem("puzzlesDone", JSON.stringify([...done]));
  }
  function move(uci) { // your move; the reply plays itself
    const p = list[at], want = p.moves[step];
    const good = uci === want.slice(0, 4) || (step === p.moves.length - 1 && p.mates?.some(m => m.slice(0, 4) === uci));
    if (!good) { state = "wrong"; selected = null; return draw(); }
    selected = null; state = "ask"; step++;
    if (step >= p.moves.length) { finish(); return draw(); }
    state = "wait"; draw();
    setTimeout(() => { if (practiceSource !== "lichess" || list[at] !== p) return; step++; state = "ask"; if (step >= p.moves.length) finish(); draw(); }, 600);
  }
  function draw() {
    const p = list[at];
    const flip = p.fens[0].split(" ")[1] === "b"; // you are the side to move at the start
    const fen = p.fens[step], last = step ? p.moves[step - 1] : p.setup;
    const over = state === "right" || state === "shown";
    const text = { ask: step ? "Right. And now?" : "Find the best move.", wrong: "Not that one. Try again.", wait: "Right.",
      right: "Solved.", shown: `The move was <b>${esc(p.sans[step])}</b>.` }[state];
    main.innerHTML = `${sourceButtons()}
      <div class="btns wrap">${Object.entries(THEMES).filter(([k]) => data.themes[k]).map(([k, name]) =>
        `<button data-theme="${k}" class="${k === puzzleTheme ? "on" : ""}">${name}${TRAINS[k] && missed[TRAINS[k]] ? ` <small>(you missed ${missed[TRAINS[k]]})</small>` : ""}</button>`).join("")}</div>
      <div class="btns">${[["easy", "Easier"], ["medium", "Medium"], ["hard", "Harder"]].map(([k, name]) => `<button data-level="${k}" class="${k === puzzleLevel ? "on" : ""}">${name}</button>`).join("")}</div>
      <div class="review"><div id="board">${board(fen, { flip, selected, last, arrow: state === "shown" ? p.moves[step] : null })}</div><div>
        <div class="say"><div class="head"><span>${flip ? "Black" : "White"} to move</span><span class="ev">${p.rating}</span></div>${text}</div>
        <div class="btns"><button id="show">Show move</button><button id="nextp">Next</button></div>
        <div class="box dim">${list.filter(x => done.has(x.id)).length} of ${list.length} solved in this set.
          ${over ? `<a href="https://lichess.org/training/${p.id}" target="_blank" rel="noopener">Open on lichess</a>` : ""}</div></div></div>`;
    for (const b of main.querySelectorAll("[data-theme]")) b.onclick = () => { puzzleTheme = b.dataset.theme; pick(); };
    for (const b of main.querySelectorAll("[data-level]")) b.onclick = () => { puzzleLevel = b.dataset.level; localStorage.setItem("puzzleLevel", puzzleLevel); pick(); };
    $("#show").onclick = () => { if (!over && state !== "wait") { state = "shown"; selected = null; draw(); } };
    $("#nextp").onclick = () => { at = (at + 1) % list.length; step = 0; selected = null; state = "ask"; draw(); };
    $("#board").onclick = e => {
      const sq = e.target.dataset?.sq;
      if (!sq || over || state === "wait") return;
      const piece = pieceAt(fen, sq), own = piece && (piece === piece.toUpperCase()) === !flip;
      if (own) { selected = selected === sq ? null : sq; state = "ask"; return draw(); }
      if (selected) move(selected + sq);
    };
  }
  pick();
}
