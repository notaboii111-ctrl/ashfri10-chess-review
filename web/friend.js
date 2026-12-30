"use strict";
// The front page for anyone who is not the owner: what they open with, what to fix, and checks/captures/attacks.
// Uses helpers from app.js (it is only called after app.js has loaded).
function friendHome(d) {
  const a = d.advice || {};
  const table = (title, rows) => `<div><table><tr><th>${title}</th><th>Games</th><th>In last 100</th><th>Score</th><th>Accuracy</th><th>Opening mistakes per 100</th></tr>
    ${rows.map(x => `<tr><td>${esc(x.name)}</td><td>${x.games}</td><td>${x.recent}</td><td>${val(x.score, "%")}</td><td>${val(x.accuracy)}</td><td>${val(x.errors)}</td></tr>`).join("")}</table></div>`;
  const card = x => `<div class="box"><b>${x.title}</b>
    <div style="margin:8px 0">${board(x.fen, { flip: x.color === "black", arrow: x.arrow, ink: x.bad ? "#c9302c" : undefined })}</div>
    <div><b style="color:${x.bad ? "#e2625c" : "#7fbf6a"}">${esc(x.move)}</b> (the arrow). ${x.text}</div>
    ${x.game ? `<div class="dim"><a href="#game/${x.game}/${x.ply + 1}">See the game</a></div>` : ""}</div>`;
  const last = d.rating.at(-1).r;
  main.innerHTML = `
    <div class="row">
      <div class="box"><div class="big">${last}</div>rapid rating</div>
      <div class="box"><div class="big">${d.games}</div>rapid games analysed</div>
      <div class="box"><div class="big">${val(d.white.accuracy)}</div>accuracy as White (${val(d.white.score, "%")} score)</div>
      <div class="box"><div class="big">${val(d.black.accuracy)}</div>accuracy as Black (${val(d.black.score, "%")} score)</div>
    </div>
    ${a.summary ? `<h2>The short version</h2><div class="box">${a.summary.map(s => `<div>${s}</div>`).join("")}</div>` : ""}

    <h2>Checks, captures, attacks: the easy version</h2>
    <div class="box cca">After they move, ask:
      <ol><li><b>What checks can they do if it is their turn?</b></li>
      <li><b>Why did they capture that piece?</b></li>
      <li><b>Did that move let them attack my king, or a piece?</b></li></ol></div>

    <h2>Checks, captures, attacks: in depth</h2>
    <div class="box cca">
      <b>1. Checks.</b> Imagine it is their turn again and find every move that hits your king, even silly looking ones. A check forces your reply, so a check that also hits a second piece wins it.
      <br><br><b>2. Captures.</b> When they take something, don't take back on autopilot. Ask what the capture changed:
      <ul><li>Which of your pieces was that one defending? It is loose now.</li><li>What did it open up? A line for their bishop, rook or queen.</li>
      <li>Do you have to take back right now, or is there a check or a bigger capture first?</li><li>If you can take back two ways, which piece is safer on that square?</li></ul>
      <b>3. Attacks</b> (what they can take <i>next</i> turn). Look at the piece that moved: what does it touch now? Then look <b>behind</b> it: did it uncover a bishop, rook or queen?
      <br><br><b>Before you let go of your own piece</b>, ask the same three about your move: after this, can they check me, take something, or attack something? And what did my piece stop defending?</div>
    ${a.examples?.length ? `<div class="box">One from your own games for each question. The <b style="color:#e2625c">red arrow</b> is what they could do next.</div><div class="cols">${a.examples.map(card).join("")}</div>` : ""}

    <h2>What you play</h2>
    ${table("As White", d.repertoire.white)}${table("As Black", d.repertoire.black)}
    <div class="dim">Score: a win counts 1, a draw a half. "Opening mistakes" are serious mistakes in moves 1-12.</div>

    ${(a.sections || []).map(s => `<h2>${esc(s.title)}</h2>${s.intro ? `<div class="box">${s.intro}</div>` : ""}<div class="cols">${s.cards.map(card).join("")}</div>`).join("")}

    <h2>Opening moves you keep repeating that hurt</h2>
    <div class="cols">${d.repeats.slice(0, 6).map(x => `<div class="box"><b>You played ${esc(x.played)} ${x.times} times</b>
      <div style="margin:8px 0">${board(x.fen, { flip: x.color === "black", arrow: x.best, last: x.played_uci })}</div>
      The arrow is better: <b>${esc(x.best_san)}</b>. Yellow is the move you made.
      <div class="dim">${esc(x.line)}</div><div class="dim"><a href="#game/${x.game}/${x.ply + 1}">See the game</a></div></div>`).join("")}</div>

    <h2>What to work on, biggest first</h2>
    ${d.work.map((w, i) => `<div class="box work"><div class="num">${i + 1}</div><div><b>${esc(w.title)}</b><div class="dim">${esc(w.why)}</div><div>${esc(w.do)}</div></div></div>`).join("")}

    <h2>Where the mistakes are</h2>
    <div class="cols">
      <table><tr><th>Part of the game</th><th>Serious per 100 moves</th></tr>${Object.entries(d.phases).map(([k, v]) => `<tr><td>${k}</td><td>${val(v.rate)}</td></tr>`).join("")}</table>
      <table><tr><th>Tactics you missed</th><th>Times</th></tr>${d.missed.map(([k, n]) => `<tr><td>${esc(k)}</td><td>${n}</td></tr>`).join("")}</table>
      <table><tr><th>Tactics you walked into</th><th>Times</th></tr>${d.allowed.map(([k, n]) => `<tr><td>${esc(k)}</td><td>${n}</td></tr>`).join("")}</table>
    </div>
    <h2>Time</h2>
    <table><tr><th>Time spent on the move (from move 7)</th><th>Moves</th><th>Serious mistakes per 100</th></tr>
      ${d.buckets.map(b => `<tr><td>${b.label}</td><td>${b.moves}</td><td>${val(b.rate)}</td></tr>`).join("")}</table>
    <h2>Rating</h2>${ratingChart(d.rating)}`;
}
