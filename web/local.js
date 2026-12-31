"use strict";
// Pasted games on the online copy: a lighter Stockfish and the site's own review code, both in the browser.
// The full review of his own chess.com games is done on GitHub and shows up in the lists by itself.
const Local = (() => {
  const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
  const KEY = "pasted", KEEP = 20, NODES = 250000;
  const all = () => { try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; } };
  const store = list => { // drop the oldest until it fits
    while (list.length) {
      try { return localStorage.setItem(KEY, JSON.stringify(list)); } catch { list.pop(); }
    }
    localStorage.removeItem(KEY);
  };
  let python = null, engine = null;

  async function startPython() {
    const { loadPyodide } = await import(PYODIDE + "pyodide.mjs");
    const py = await loadPyodide({ indexURL: PYODIDE });
    const zip = await fetch("py.zip");
    if (!zip.ok) throw new Error("could not load the review code");
    py.unpackArchive(await zip.arrayBuffer(), "zip");
    py.runPython("import sys; sys.path.insert(0, '.'); import pgn_review");
    return py.pyimport("pgn_review");
  }

  function startEngine() {
    const worker = new Worker("engine/stockfish-19-lite-single.js");
    let listen = null;
    worker.onmessage = e => listen?.(String(e.data));
    const ask = (commands, until, each) => new Promise((done, fail) => {
      const timer = setTimeout(() => fail(new Error("the engine did not answer")), 120000);
      listen = line => { each?.(line); if (line.startsWith(until)) { clearTimeout(timer); listen = null; done(); } };
      commands.forEach(c => worker.postMessage(c));
    });
    return { ask, stop: () => worker.terminate() };
  }

  // one position: [[score from White, mate from White, moves], second best line]
  async function look(fen) {
    const sign = fen.split(" ")[1] === "w" ? 1 : -1, lines = {};
    await engine.ask(["position fen " + fen, "go nodes " + NODES], "bestmove", line => {
      const m = line.match(/^info .*?multipv (\d+) score (cp|mate) (-?\d+)( lowerbound| upperbound)? .*? pv (.+)$/);
      if (!m || (m[4] && lines[m[1]])) return;
      const n = sign * +m[3];
      lines[m[1]] = m[2] === "cp" ? [n, null, m[5].split(" ").slice(0, 8)] : [n > 0 ? 10000 - n : -10000 - n, n, m[5].split(" ").slice(0, 8)];
    });
    const out = [lines[1], lines[2]].filter(Boolean);
    if (!out.length) throw new Error("the engine gave no answer for a position");
    return out;
  }

  async function review(pgn, say) {
    say("Getting ready (the first time takes a little longer)...");
    python ||= startPython().catch(e => { python = null; throw e; });
    const py = await python;
    const raw = JSON.parse(py.parse(pgn));
    if (raw.error) throw new Error(raw.error);
    engine = startEngine();
    try {
      await engine.ask(["uci"], "uciok");
      await engine.ask(["setoption name MultiPV value 2", "ucinewgame", "isready"], "readyok");
      raw.positions = [];
      for (let i = 0; i < raw.fens.length; i++) {
        say(`Lighter engine: position ${i + 1} of ${raw.fens.length}. Keep this page open.`);
        raw.positions.push(raw.fixed[i] || await look(raw.fens[i]));
      }
    } finally { engine.stop(); engine = null; }
    const result = JSON.parse(py.judge(JSON.stringify(raw)));
    store([{ id: result.id, key: raw.moves.join(" "), review: result }, ...all().filter(x => x.key !== raw.moves.join(" "))].slice(0, KEEP));
    return result.id;
  }

  return {
    review, all,
    game(id) {
      const hit = all().find(x => x.id === id);
      if (!hit) throw new Error("That pasted game is not saved on this device any more. Paste it again.");
      return hit.review;
    },
  };
})();
