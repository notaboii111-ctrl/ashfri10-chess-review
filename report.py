"""Adds up every reviewed game: what to work on, how the system does as White and as Black,
what happens when the centre closes, and your own mistakes as puzzles."""
import json, os, statistics, threading
from collections import Counter

import chess

import engine, review

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = engine.RAW
USER = engine.USER

_caches, _locks = {}, {}  # one of each per player


def kind(raw):
    """"rapid" or "daily" (the first games saved did not record it: they are all rapid)."""
    return raw["meta"].get("time_class") or "rapid"


def fit_accuracy():
    """Line our accuracy up with chess.com's on the games where chess.com published one."""
    review.FIT = [1.0, 0.0]
    pairs = []
    for name in os.listdir(RAW):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(RAW, name)) as f:
            raw = json.load(f)
        cc = raw["meta"].get("chesscom")
        if not cc:
            continue
        r = review.review(raw)
        pairs += [(r["sides"][c]["accuracy"], cc[c]) for c in ("white", "black") if r["sides"][c]["accuracy"] is not None]
    if len(pairs) >= 10:
        xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
        mx, my = statistics.mean(xs), statistics.mean(ys)
        slope = sum((x - mx) * (y - my) for x, y in pairs) / sum((x - mx) ** 2 for x in xs)
        review.FIT = [slope, my - slope * mx]
        with open(os.path.join(HERE, "data", "fit.json"), "w") as f:
            json.dump(review.FIT, f)
        err = statistics.mean(abs(slope * x + review.FIT[1] - y) for x, y in pairs)
        return len(pairs), round(err, 1)
    return len(pairs), None


def reviewed(player=None):
    """Every analysed game of one player, reviewed once and remembered until its file changes."""
    player = player or engine.CURRENT
    folder = player.raw
    with _locks.setdefault(folder, threading.Lock()):
        fit = os.path.join(HERE, "data", "fit.json")
        if os.path.exists(fit):
            with open(fit) as f:
                value = json.load(f)
            if value != review.FIT:  # re-tuned since we started: score everything again
                review.FIT = value
                for c in list(_caches.values()):
                    c.clear()
        cache = _caches.setdefault(folder, {})
        for name in os.listdir(folder) if os.path.isdir(folder) else []:
            if not name.endswith(".json"):
                continue
            path = os.path.join(folder, name)
            stamp = os.path.getmtime(path)
            if name not in cache or cache[name][0] != stamp:
                with open(path) as f:
                    raw = json.load(f)
                cache[name] = (stamp, raw, review.review(raw))
        return [(raw, r) for _, raw, r in cache.values()]


def my_color(r, user=USER):
    for c in ("white", "black"):
        if r["sides"][c]["name"].lower() == user:
            return c
    return None


def outcome(result):
    if result == "win":
        return 1.0
    if result in ("agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient"):
        return 0.5
    return 0.0


def uses_system(r, color):
    """Fianchetto on the king's side (g3 + Bg2 as White, ...g6 + ...Bg7 as Black) by your 8th move."""
    sans = [m["san"].rstrip("+#") for m in r["moves"] if m["color"] == color][:8]
    a, b = ("g3", "Bg2") if color == "white" else ("g6", "Bg7")
    return a in sans and b in sans


def pct(n, d):
    return round(100 * n / d, 1) if d else None


def side_stats(games):
    """games: list of (review, color) for the player."""
    mine = [(r, c, [m for m in r["moves"] if m["color"] == c]) for r, c in games]
    op = [m for _, _, ms in mine for m in ms if m["ply"] < 24]
    moves = [m for _, _, ms in mine for m in ms]
    pushes = ({"c4", "d4", "e4", "cxd5", "dxe5", "exd5"} if not games or games[0][1] == "white"
              else {"c5", "d5", "e5", "cxd4", "dxe4", "exd4"})
    long_games = [ms for _, _, ms in mine if len(ms) >= 10]
    broke = sum(any(m["san"].rstrip("+#") in pushes for m in ms[:12]) for ms in long_games)
    return {
        "games": len(games),
        "score": pct(sum(outcome(r["sides"][c]["result"]) for r, c in games), len(games)),
        "accuracy": round(statistics.mean(a for r, c in games if (a := r["sides"][c]["accuracy"]) is not None), 1) if games else None,
        "opening_errors": pct(sum(m["label"] in review.SERIOUS for m in op), len(op)),
        "serious": pct(sum(m["label"] in review.SERIOUS for m in moves), len(moves)),
        "castled": pct(sum(any(m["san"].startswith("O-O") for m in ms[:10]) for ms in long_games), len(long_games)),
        "centre": pct(broke, len(long_games)),
    }


def closed_centre(games):
    """Moments where the opponent pushed a centre pawn into your half (d4/e4 against White,
    d5/e5 against Black), and what you did about it."""
    out = []
    for r, c in games:
        targets = ("d4", "e4") if c == "white" else ("d5", "e5")
        ms = r["moves"]
        for i, m in enumerate(ms):
            if m["color"] != c and m["san"].rstrip("+#") in targets and 6 <= i < 30 and i + 1 < len(ms):
                pushed = chess.parse_square(m["uci"][2:4])
                front = pushed + (-8 if c == "white" else 8)
                mine_there = chess.Board(m["fen"]).piece_at(front)
                if mine_there != chess.Piece(chess.PAWN, c == "white"):
                    continue
                reply = ms[i + 1]
                later = ms[min(len(ms) - 1, i + 8)]
                after = later["win_after"] if later["color"] == c else 1 - later["win_after"]
                out.append({"game": r["id"], "ply": i, "push": m["san"], "color": c, "fen": m["fen"],
                            "played": reply["san"], "played_uci": reply["uci"], "best": reply["best_san"],
                            "best_uci": reply["best"], "loss": reply["loss"], "label": reply["label"],
                            "chance": round(100 * after), "end": r["end"]})
                break
    return out


def opening_name(r, color):
    mine = [m["san"].rstrip("+#") for m in r["moves"] if m["color"] == color]
    if not mine:
        return None
    if color == "white":
        return "London (d4 + Bf4)" if "d4" in mine[:5] and "Bf4" in mine[:5] else "Other 1." + mine[0]
    first = r["moves"][0]["san"]
    names = {("e4", "c6"): "Caro-Kann (1...c6)", ("d4", "c6"): "...c6 then ...d5", ("d4", "d5"): "1...d5"}
    return f"vs 1.{first}: " + names.get((first, mine[0]), "1..." + mine[0])


def repertoire(items):
    """What the player actually opens with, and how each choice goes."""
    out = {}
    for color in ("white", "black"):
        games = [(r, c) for r, c in items if c == color]
        groups = {}
        for i, (r, c) in enumerate(games):
            name = opening_name(r, c)
            if name:
                groups.setdefault(name, []).append((i, r, c))
        rows = []
        for name, g in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            if len(g) < 5:
                continue
            s = side_stats([(r, c) for _, r, c in g])
            rows.append({"name": name, "games": s["games"], "score": s["score"], "accuracy": s["accuracy"],
                         "errors": s["opening_errors"], "recent": sum(i >= len(games) - 100 for i, _, _ in g)})
        out[color] = rows
    return out


def repeats(items):
    """Opening positions reached again and again where the same poor move gets played."""
    seen = {}
    for r, c in items:
        for m in r["moves"]:
            if m["color"] == c and m["ply"] < 28:
                key = (" ".join(m["fen_before"].split()[:4]), m["san"])
                seen.setdefault(key, []).append((r, c, m))
    recent = {r["id"] for c in ("white", "black") for r in [r for r, col in items if col == c][-150:]}
    out = []
    for (_, san), hits in seen.items():
        r, c, m = hits[-1]
        if len(hits) >= 3 and r["id"] in recent and m["label"] in review.BAD and m["loss"] >= 0.06 and m["best_san"] != san:
            out.append({"game": r["id"], "ply": m["ply"], "color": c, "fen": m["fen_before"], "played": san,
                        "played_uci": m["uci"], "best": m["best"], "best_san": m["best_san"], "times": len(hits),
                        "lost": round(100 * m["loss"]), "line": m["line"], "label": m["label"]})
    return sorted(out, key=lambda x: -x["times"] * x["lost"])[:12]


def build(player=None):
    player = player or engine.CURRENT
    items = []
    for raw, r in reviewed(player):
        c = my_color(r, player.user)
        if c and kind(raw) == "rapid" and raw["meta"].get("time_control") != "pgn":
            items.append((r, c))
    items.sort(key=lambda x: x[0]["end"] or 0)
    mine = [(r, c, m) for r, c in items for m in r["moves"] if m["color"] == c]
    total = len(mine)
    serious = [x for x in mine if x[2]["label"] in review.SERIOUS]

    buckets = []
    for label, lo, hi in (("0-5s", 0, 5), ("5-15s", 5, 15), ("15-40s", 15, 40), ("over 40s", 40, 1e9)):
        ms = [m for _, _, m in mine if m["spent"] is not None and lo <= m["spent"] < hi and m["ply"] >= 12]
        buckets.append({"label": label, "moves": len(ms), "rate": pct(sum(m["label"] in review.SERIOUS for m in ms), len(ms))})

    missed = Counter(m["best_tag"] for _, _, m in serious if m["best_tag"])
    allowed = Counter(m["reply_tag"] for _, _, m in serious if m["reply_tag"])

    phases = {}
    for name, test in (("Opening (moves 1-10)", lambda m: m["ply"] < 20),
                       ("Middlegame", lambda m: m["ply"] >= 20 and not m["endgame"]),
                       ("Endgame", lambda m: m["ply"] >= 20 and m["endgame"])):
        ms = [m for _, _, m in mine if test(m)]
        phases[name] = {"moves": len(ms), "rate": pct(sum(m["label"] in review.SERIOUS for m in ms), len(ms))}

    system = {}
    for color in ("white", "black"):
        g = [(r, c) for r, c in items if c == color]
        system[color] = {"system": side_stats([x for x in g if uses_system(*x)]),
                         "other": side_stats([x for x in g if not uses_system(*x)])}

    closed = closed_centre([x for x in items if uses_system(*x)])

    # what to work on, biggest first, each backed by a count from your own games
    work = []
    free = [x for x in serious if x[2]["reply_tag"] in ("free piece", "winning capture")]
    work.append({"size": len(free), "title": "Check what they can take before you let go",
                 "why": f"{len(free)} of your {len(serious)} serious mistakes let the opponent win material on the very next move.",
                 "do": "Before each move, look at every capture and check they would have afterwards. White or Black, same habit."})
    sharp = [x for x in mine if x[2]["critical"] and x[2]["ply"] >= 12]
    calm = [x for x in mine if not x[2]["critical"] and x[2]["ply"] >= 12]
    bad = [x for x in sharp if x[2]["label"] in review.SERIOUS]
    timed = [x for x in sharp if x[2]["spent"] is not None]
    quick = sum(x[2]["spent"] <= 5 for x in timed)
    left = [ms[-1]["left"] for r, c in items if (ms := [m for m in r["moves"] if m["color"] == c and m["left"] is not None])]
    work.append({"size": len(bad), "title": "Sharp moments: stop and scan",
                 "why": f"When something is attacked or only one move works, {pct(len(bad), len(sharp))}% of your moves are serious mistakes "
                        f"(quiet positions: {pct(sum(x[2]['label'] in review.SERIOUS for x in calm), len(calm))}%). You answer {pct(quick, len(timed))}% of them within 5 seconds, "
                        f"and typically finish with {int(statistics.median(left or [0]) // 60)}:{int(statistics.median(left or [0]) % 60):02d} unused.",
                 "do": "Say their checks, captures and threats to yourself before you touch a piece. You have the time."})
    taken = [x for x in serious if x[2]["best_tag"] in ("free piece", "winning capture")]
    work.append({"size": len(taken), "title": "Take what they leave you",
                 "why": f"{len(taken)} times the best move simply won material and you played something else.",
                 "do": "After their move ask: what did that stop defending?"})
    tactic = [x for x in serious if x[2]["best_tag"] in ("fork", "pin", "skewer", "discovered attack")]
    top = Counter(x[2]["best_tag"] for x in tactic).most_common(2)
    work.append({"size": len(tactic), "title": "Puzzles: " + (" and ".join(t + "s" for t, _ in top) or "forks"),
                 "why": f"{len(tactic)} missed forks, pins, skewers and discovered attacks.",
                 "do": "10 puzzles a day on those themes (lichess.org/training/themes is free)."})
    won = [(r, c) for r, c in items
           if any(m["color"] == c and m["win_after"] >= 0.85 for m in r["moves"])]
    blown = [(r, c) for r, c in won if outcome(r["sides"][c]["result"]) < 1]
    work.append({"size": len(blown) * 3, "title": "Finish won games",
                 "why": f"{len(blown)} of {len(won)} games where you were clearly winning did not end in a win.",
                 "do": "When far ahead: swap pieces, keep the king safe, check for stalemate, watch the clock."})
    work.sort(key=lambda w: -w["size"])

    puzzles = []
    for r, c, m in reversed(serious):
        if m["gap"] >= 0.15 and m["best_tag"] and m["ply"] >= 8 and m["win_before"] >= 0.3:
            puzzles.append({"game": r["id"], "ply": m["ply"], "color": c, "fen": m["fen_before"], "best": m["best"],
                            "best_san": m["best_san"], "played": m["san"], "tag": m["best_tag"], "why": m["best_text"],
                            "system": uses_system(r, c)})

    advice = os.path.join(player.data, "advice.json")
    extra = {}
    if not player.owner:
        extra = {"repertoire": repertoire(items), "repeats": repeats(items)}
        if os.path.exists(advice):
            with open(advice) as f:
                extra["advice"] = json.load(f)

    return {
        **extra,
        "games": len(items), "moves": total, "serious": len(serious),
        "rating": [{"t": r["end"], "r": r["sides"][c]["rating"]} for r, c in items],
        "white": side_stats([x for x in items if x[1] == "white"]),
        "black": side_stats([x for x in items if x[1] == "black"]),
        "buckets": buckets, "missed": missed.most_common(6), "allowed": allowed.most_common(6),
        "phases": phases, "system": system, "closed": sorted(closed, key=lambda x: -(x["end"] or 0)),
        "work": work, "puzzles": puzzles[:120],
    }


def highlights(player=None):
    """The player's brilliant moves, and the tricky ones the opponent failed to answer."""
    player = player or engine.CURRENT
    both = reviewed(player)
    published = {tuple(raw["moves"]) for raw, r in both if not r["id"].startswith("pgn-")}
    out = {"brilliant": [], "tricky": [], "found": 0}
    for raw, r in both:
        c = my_color(r, player.user)
        if not c or (r["id"].startswith("pgn-") and tuple(raw["moves"]) in published):
            continue
        o = "black" if c == "white" else "white"
        for i, m in enumerate(r["moves"]):
            if m["color"] != c:
                continue
            t = m["tricky"]
            out["found"] += bool(t and t.get("status") == "found")
            if m["label"] != "brilliant" and not (t and t.get("status") == "worked"):
                continue
            entry = {"game": r["id"], "ply": i, "n": i // 2 + 1, "san": m["san"], "uci": m["uci"], "fen": m["fen_before"],
                     "color": c, "opponent": r["sides"][o]["name"], "end": r["end"], "kind": kind(raw),
                     "score": outcome(r["sides"][c]["result"]) if r["sides"][c]["result"] else None}
            if m["label"] == "brilliant":
                out["brilliant"].append(entry)
            if t and t.get("status") == "worked":
                out["tricky"].append({**entry, "answer": t["answer"], "played": t["played"]})
    for key in ("brilliant", "tricky"):
        out[key].sort(key=lambda x: -(x["end"] or 0))
    return out


def game_list(which="rapid", player=None):
    player = player or engine.CURRENT
    out = []
    both = reviewed(player)
    published = {tuple(raw["moves"]) for raw, r in both if not r["id"].startswith("pgn-")}
    kinds = ("blitz", "bullet") if which == "fast" else (which,)
    for raw, r in both:
        if kind(raw) not in kinds:
            continue
        if r["id"].startswith("pgn-") and tuple(raw["moves"]) in published:
            continue  # pasted by hand, and chess.com has since published it
        c = my_color(r, player.user) or "white"
        o = "black" if c == "white" else "white"
        me = r["sides"][c]
        out.append({"id": r["id"], "end": r["end"], "color": c, "opponent": r["sides"][o]["name"],
                    "opponent_rating": r["sides"][o]["rating"], "rating": me["rating"], "mine": my_color(r, player.user) is not None,
                    "score": outcome(me["result"]) if my_color(r, player.user) and me["result"] else None, "accuracy": me["accuracy"],
                    "blunders": me["counts"].get("blunder", 0), "system": uses_system(r, c), "opening": r["opening"]})
    return sorted(out, key=lambda x: -(x["end"] or 0))
