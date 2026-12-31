"""Turns the raw engine numbers into a review: a label and a comment for every move, accuracy,
and notes on opening / tactics / strategy / endgame / time. Cheap: safe to change and re-run."""
import csv, json, math, os, re, statistics

import chess

HERE = os.path.dirname(os.path.abspath(__file__))
VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}
NAME = chess.PIECE_NAMES
BAD = ("inaccuracy", "mistake", "miss", "blunder")
SERIOUS = ("mistake", "miss", "blunder")

# chess.com accuracy ~= FIT[0] * ours + FIT[1] (fitted by report.py from games chess.com has scored)
FIT = [1.0, 0.0]
try:
    with open(os.path.join(HERE, "data", "fit.json")) as _f:
        FIT = json.load(_f)
except (OSError, ValueError):
    pass


# ---------------------------------------------------------------- opening book
def _load_book():
    seen, names = set(), {}
    for letter in "abcde":
        with open(os.path.join(HERE, "book", letter + ".tsv")) as f:
            for row in csv.DictReader(f, delimiter="\t"):
                board = chess.Board()
                for tok in row["pgn"].split():
                    if tok[0].isdigit():
                        continue
                    board.push_san(tok)
                    seen.add(board.epd())
                names[board.epd()] = row["name"]
    return seen, names


BOOK, BOOK_NAMES = _load_book()


# ---------------------------------------------------------------- small helpers
def win(cp):
    return 1 / (1 + math.exp(-0.00368208 * max(-10000, min(10000, cp))))


def win_for(cp, color):
    return win(cp) if color == chess.WHITE else 1 - win(cp)


def see(board, square):
    """Material the side to move can win by trading on `square` (never negative)."""
    attackers = board.attackers(board.turn, square)
    target = board.piece_at(square)
    if not attackers or not target:
        return 0
    for frm in sorted(attackers, key=lambda s: VALUE[board.piece_type_at(s)]):
        move = chess.Move(frm, square)
        if board.piece_type_at(frm) == chess.PAWN and chess.square_rank(square) in (0, 7):
            move.promotion = chess.QUEEN
        if not board.is_legal(move):
            continue
        gain = VALUE[target.piece_type]
        board.push(move)
        gain -= see(board, square)
        board.pop()
        return max(0, gain)
    return 0


def material(board, color):
    return sum(VALUE[p.piece_type] * (1 if p.color == color else -1)
               for p in board.piece_map().values() if p.piece_type != chess.KING)


def is_endgame(board):
    return sum(VALUE[p.piece_type] for p in board.piece_map().values()
               if p.piece_type not in (chess.KING, chess.PAWN)) <= 20


def is_sacrifice(board, move):
    captured = board.piece_type_at(move.to_square)
    got = VALUE[captured] if captured else 0
    if move.promotion:  # a new queen that gets taken has only cost the pawn
        got += VALUE[move.promotion] - VALUE[chess.PAWN]
    after = board.copy(stack=False)
    after.push(move)
    already = set()  # pieces that could be won before the move: leaving one there offers nothing new
    if not board.is_check():
        idle = board.copy(stack=False)
        idle.turn, idle.ep_square = not board.turn, None
        already = {sq for sq, p in idle.piece_map().items() if p.color == board.turn and see(idle, sq) >= 2}
    for sq, p in after.piece_map().items():
        if p.color != board.turn or p.piece_type in (chess.PAWN, chess.KING) or (sq != move.to_square and sq in already):
            continue
        lost = see(after, sq) - got
        if lost >= 2 and lost - _wins_back(after, sq) >= 2:
            return True
    return False


def _wins_back(after, sq):
    """If they take the piece on `sq`, what can be taken elsewhere straight away (they pick the capture that leaves least)."""
    found = []
    for capture in [m for m in after.legal_moves if m.to_square == sq]:
        b = after.copy(stack=False)
        b.push(capture)
        found.append(max([0] + [see(b, t) for t, p in b.piece_map().items() if t != sq and p.color != b.turn]))
    return min(found, default=0)


def _loses_material(board, move, reply_pv):
    """Does the opponent's best reply simply win something?"""
    if not reply_pv:
        return False
    after = board.copy(stack=False)
    after.push(move)
    reply = chess.Move.from_uci(reply_pv[0])
    if not after.is_legal(reply) or not after.is_capture(reply):
        return False
    captured = board.piece_type_at(move.to_square)
    return see(after, reply.to_square) - (VALUE[captured] if captured else 0) >= 1


# ---------------------------------------------------------------- tactics
def motif(board, move, pv, mate_in=None):
    """(tag, phrase) for what `move` does. tag is None for a quiet move."""
    me = board.turn
    after = board.copy(stack=False)
    after.push(move)
    if after.is_checkmate():
        back = chess.square_rank(after.king(not me)) in (0, 7)
        return ("back-rank mate" if back else "checkmate", "is checkmate")
    if mate_in is not None and mate_in > 0:
        return ("mating attack", f"forces mate in {mate_in}")
    moved = after.piece_at(move.to_square)
    safe = see(after, move.to_square) == 0

    if board.is_capture(move):
        victim = board.piece_type_at(move.to_square) or chess.PAWN
        risk = see(after, move.to_square)
        net = VALUE[victim] - risk
        if risk == 0:
            return ("free piece", f"takes a free {NAME[victim]}")
        if net >= 2:
            return ("winning capture", f"wins material by taking the {NAME[victim]}")

    if safe:
        targets = []
        for sq in after.attacks(move.to_square):
            p = after.piece_at(sq)
            if p and p.color != me and (p.piece_type == chess.KING or VALUE[p.piece_type] > VALUE[moved.piece_type]
                                        or (p.piece_type != chess.PAWN and not after.attackers(not me, sq))):
                targets.append(p.piece_type)
        if len(targets) >= 2:
            targets.sort(key=lambda t: -VALUE[t])
            return ("fork", f"forks the {NAME[targets[0]]} and {NAME[targets[1]]}")

    # a piece behind the moved one now hits something it did not before
    for sq, p in after.piece_map().items():
        if p.color == me and sq != move.to_square and p.piece_type in (chess.BISHOP, chess.ROOK, chess.QUEEN):
            for t in after.attacks(sq):
                q = after.piece_at(t)
                if (q and q.color != me and t not in board.attacks(sq) and move.from_square in chess.SquareSet.between(sq, t)
                        and (q.piece_type == chess.KING or VALUE[q.piece_type] > VALUE[p.piece_type]
                             or (q.piece_type != chess.PAWN and not after.attackers(not me, t)))):
                    return ("discovered attack", f"uncovers an attack on the {NAME[q.piece_type]}")

    if safe and moved.piece_type in (chess.BISHOP, chess.ROOK, chess.QUEEN):
        for first in after.attacks(move.to_square):
            a = after.piece_at(first)
            if not a or a.color == me:
                continue
            step_f = chess.square_file(first) - chess.square_file(move.to_square)
            step_r = chess.square_rank(first) - chess.square_rank(move.to_square)
            df, dr = (step_f > 0) - (step_f < 0), (step_r > 0) - (step_r < 0)
            f, r = chess.square_file(first) + df, chess.square_rank(first) + dr
            while 0 <= f < 8 and 0 <= r < 8:
                b = after.piece_at(chess.square(f, r))
                if b:
                    if b.color != me and b.piece_type != chess.PAWN:
                        if VALUE[b.piece_type] > VALUE[a.piece_type] and a.piece_type != chess.PAWN:
                            return ("pin", f"pins the {NAME[a.piece_type]} to the {NAME[b.piece_type]}")
                        if VALUE[a.piece_type] > VALUE[b.piece_type] and VALUE[a.piece_type] > VALUE[moved.piece_type]:
                            return ("skewer", f"skewers the {NAME[a.piece_type]} and the {NAME[b.piece_type]} behind it")
                    break
                f, r = f + df, r + dr

    if move.promotion:
        return ("promotion", "promotes a pawn")

    line = board.copy(stack=False)
    start = material(line, me)
    for i, uci in enumerate(pv[:6]):
        m = chess.Move.from_uci(uci)
        if not line.is_legal(m):
            break
        line.push(m)
        if i % 2 == 1 and i >= 3 and material(line, me) - start >= 2:
            return ("wins material", "wins material a few moves later")
    return (None, "")


def what_next(board, pv):
    """The engine's continuation from `board`, and the material the side to move comes out with."""
    b, steps, me = board.copy(stack=False), [], board.turn
    start = material(b, me)
    for uci in pv:
        m = chess.Move.from_uci(uci)
        if not b.is_legal(m):
            break
        taken = None
        if b.is_capture(m):
            taken = NAME[b.piece_type_at(m.to_square) or chess.PAWN]
        san, mover = b.san(m), b.turn
        had = {t for sq, p in b.piece_map().items() if p.color == mover for t in b.attacks(sq)}
        b.push(m)
        hits = []  # pieces this move newly puts under real pressure
        for sq, p in b.piece_map().items():
            if p.color != mover or (sq != m.to_square and p.piece_type not in (chess.BISHOP, chess.ROOK, chess.QUEEN)):
                continue
            for t in b.attacks(sq):
                q = b.piece_at(t)
                if (q and q.color != mover and q.piece_type not in (chess.PAWN, chess.KING) and t not in had
                        and (VALUE[q.piece_type] > VALUE[p.piece_type] or not b.attackers(not mover, t))):
                    hits.append(NAME[q.piece_type])
        steps.append({"uci": uci, "san": san, "fen": b.fen(), "takes": taken, "swing": material(b, me) - start,
                      "hits": hits, "check": b.is_check()})
    # do not stop halfway through a trade: the count would be wrong
    while len(steps) > 1 and steps[-1]["takes"]:
        steps.pop()
    return steps, (steps[-1]["swing"] if steps else 0)


def tricky_answer(after, move, lines):
    """`after`: the position `move` leaves the opponent in. The one good answer, if it is hard to see."""
    if len(lines) < 2 or not lines[0][2] or after.is_check() or after.legal_moves.count() < 6:
        return None
    answer = chess.Move.from_uci(lines[0][2][0])
    if not after.is_legal(answer) or win_for(lines[0][0], after.turn) - win_for(lines[1][0], after.turn) < 0.15:
        return None
    if after.is_capture(answer) and (answer.to_square == move.to_square or see(after, answer.to_square) > 0):
        return None  # taking back, or taking something for free, is what anyone would do
    idle = after.copy(stack=False)
    idle.turn, idle.ep_square = not after.turn, None
    if see(idle, answer.from_square) > 0:
        return None  # so is moving a piece that is about to be lost
    return after.san(answer), answer.uci()


# ---------------------------------------------------------------- the review
def _spent(clocks, i, base, inc):
    if clocks[i] is None:
        return None, None
    prev = clocks[i - 2] if i >= 2 else base
    if prev is None:
        return None, clocks[i]
    return max(0.0, prev - clocks[i] + inc), clocks[i]


def _time_control(text):
    m = re.match(r"^(\d+)(?:\+(\d+))?$", text or "")
    return (float(m.group(1)), float(m.group(2) or 0)) if m else (600.0, 0.0)


def move_accuracy(loss):
    return max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * loss * 100) - 3.1669 + 1))


def game_accuracy(rows):
    """Average of the move scores: of the formulas tried, the closest to chess.com's numbers."""
    return statistics.mean(r["acc"] for r in rows) if rows else None


def scaled(acc):
    return None if acc is None else round(max(0.0, min(100.0, FIT[0] * acc + FIT[1])), 1)


def review(raw):
    board = chess.Board(raw.get("start") or chess.STARTING_FEN)
    base, inc = _time_control(raw["meta"].get("time_control"))
    pos = raw["positions"]
    clocks = raw["clocks"] if raw["meta"].get("time_class") != "daily" else [None] * len(raw["moves"])
    moves, opening, prev_loss, prev_capture = [], None, 0.0, None
    windows = [win(p[0][0]) for p in pos]

    for i, uci in enumerate(raw["moves"]):
        move = chess.Move.from_uci(uci)
        me = board.turn
        first, second = pos[i][0], pos[i][1] if len(pos[i]) > 1 else None
        best = chess.Move.from_uci(first[2][0]) if first[2] else move
        before = win_for(first[0], me)
        after_win = win_for(pos[i + 1][0][0], me)
        is_best = move == best
        loss = 0.0 if is_best else max(0.0, before - after_win)
        gap = before - win_for(second[0], me) if second else 1.0
        san = board.san(move)
        best_san = board.san(best) if board.is_legal(best) else san
        mate_before = None if first[1] is None else (first[1] if me == chess.WHITE else -first[1])
        best_tag, best_text = motif(board, best, first[2], mate_before) if board.is_legal(best) else (None, "")
        only = board.legal_moves.count() == 1
        sacrifice = loss <= 0.02 and not only and is_sacrifice(board, move)
        endgame = is_endgame(board)
        recapture = board.is_capture(move) and prev_capture == move.to_square
        fen_before = board.fen()

        after = board.copy(stack=False)
        after.push(move)
        epd = after.epd()
        in_book = i < 16 and epd in BOOK and loss < 0.05
        if epd in BOOK_NAMES and i < 30:
            opening = BOOK_NAMES[epd]

        if in_book:
            label = "book"
        elif after.is_checkmate():
            label = "best"
        elif sacrifice and before < 0.92 and after_win >= 0.45:
            label = "brilliant"
        elif is_best and not only and gap >= 0.15 and not recapture and best_tag != "free piece" and after_win >= 0.35:
            label = "great"
        elif is_best or only:
            label = "best"
        elif loss >= 0.10 and ((prev_loss >= 0.10 and (best_tag or after_win >= before - prev_loss - 0.05))
                               or (best_tag and not _loses_material(board, move, pos[i + 1][0][2]))):
            label = "miss"
        elif loss >= 0.20:
            label = "blunder"
        elif loss >= 0.10:
            label = "mistake"
        elif loss >= 0.05:
            label = "inaccuracy"
        elif loss >= 0.02:
            label = "good"
        else:
            label = "excellent"

        # what the move allows
        reply_tag, reply_text, reply_san = None, "", None
        nxt = pos[i + 1][0]
        if nxt[2]:
            reply = chess.Move.from_uci(nxt[2][0])
            if after.is_legal(reply):
                reply_san = after.san(reply)
                reply_mate = None if nxt[1] is None else (nxt[1] if after.turn == chess.WHITE else -nxt[1])
                reply_tag, reply_text = motif(after, reply, nxt[2], reply_mate)

        tricky = None
        if loss <= 0.05 and not in_book and 0.2 <= after_win <= 0.9 and i + 1 < len(raw["moves"]):
            hard = tricky_answer(after, move, pos[i + 1])
            if hard:
                tricky = {"answer": hard[0], "uci": hard[1]}
        steps, gain = what_next(after, nxt[2])
        spent, left = _spent(clocks, i, base, inc)
        critical = not only and (gap >= 0.10 or prev_loss >= 0.10)

        line = board.variation_san([chess.Move.from_uci(u) for u in first[2][:6]]) if first[2] else ""
        row = {
            "ply": i, "color": "white" if me else "black", "uci": uci, "san": san, "label": label,
            "best": best.uci(), "best_san": best_san, "line": line, "fen": after.fen(), "fen_before": fen_before,
            "eval": pos[i + 1][0][0], "mate": pos[i + 1][0][1], "loss": round(loss, 4),
            "acc": move_accuracy(loss), "swing": abs(windows[i + 1] - windows[i]), "gap": round(gap, 4),
            "spent": spent, "left": left, "critical": critical, "endgame": endgame, "sacrifice": sacrifice,
            "best_tag": best_tag, "best_text": best_text, "reply_tag": reply_tag, "reply_text": reply_text,
            "reply_san": reply_san, "tricky": tricky, "next": steps, "next_gain": gain, "next_mate": nxt[1], "win_before": round(before, 3), "win_after": round(after_win, 3),
        }
        row["comment"] = comment(row)
        moves.append(row)
        prev_loss, prev_capture = loss, (move.to_square if board.is_capture(move) else None)
        board.push(move)

    for m, reply in zip(moves, moves[1:]):  # did they find it?
        if m["tricky"]:
            m["tricky"]["status"] = "worked" if reply["loss"] >= 0.2 else "found" if reply["uci"] == m["tricky"]["uci"] else "partly"
            m["tricky"]["played"] = reply["san"]
    return finish(raw, moves, opening)


def _secs(s):
    return f"{s:.0f}s" if s >= 10 else f"{s:.1f}s"


def comment(r):
    label, spent = r["label"], r["spent"]
    quick = spent is not None and spent <= 5 and r["ply"] >= 12
    slow = spent is not None and spent >= 40
    parts = []
    if label in BAD:
        if quick and r["critical"]:
            parts.append(f"You moved quickly ({_secs(spent)}) in a position that needed real thought.")
        elif quick:
            parts.append(f"Only {_secs(spent)} on this one.")
        elif slow:
            parts.append(f"You thought for {_secs(spent)} here and it still slipped.")
        if r["left"] is not None and r["left"] < 60:
            parts.append(f"You had {_secs(r['left'])} left on the clock.")
        if label == "miss":
            parts.append("Your opponent had just given you a chance.")
        if r["reply_tag"]:
            parts.append(f"This allows {r['reply_san']}, which {r['reply_text']}.")
        if r["best_tag"]:
            parts.append(f"{r['best_san']} was better: it {r['best_text']}.")
        else:
            parts.append(f"{r['best_san']} was better.")
    elif label == "book":
        parts.append("A known opening move.")
    elif label == "brilliant":
        parts.append("A real sacrifice that works.")
    else:
        if label == "great":
            parts.append("The only move that kept this good.")
        elif label == "best":
            parts.append("Best move." if not r["best_tag"] else f"Best move: it {r['best_text']}.")
        else:
            parts.append("Fine." if label == "good" else "Very close to the best move.")
            if label == "good":
                parts.append(f"{r['best_san']} was a bit stronger.")
        if r["critical"] and label in ("great", "best") and spent is not None and r["ply"] >= 12:
            if spent >= 20:
                parts.append(f"You took {_secs(spent)} and it paid off.")
            elif spent <= 4:
                parts.append(f"Found in {_secs(spent)}.")
    return " ".join(parts)


def explain(r):
    """The longer text behind the Explain button."""
    mover = "White" if r["color"] == "white" else "Black"
    out = [f"Winning chances for {mover}: {r['win_before']*100:.0f}% before the move, {r['win_after']*100:.0f}% after."]
    if r["line"]:
        out.append(f"The engine's line was {r['line']}.")
    if r["spent"] is not None:
        out.append(f"{mover} spent {_secs(r['spent'])} on it and had {_secs(r['left'])} left.")
    return " ".join(out)


def grade(acc):
    if acc is None:
        return "none"
    return "good" if acc >= 80 else "ok" if acc >= 65 else "bad"


def mean_acc(rows):
    return scaled(game_accuracy(rows)) if rows else None


def common(values):
    values = [v for v in values if v]
    return max(set(values), key=values.count) if values else None


def notes_for(rows, opening):
    """Openings / Tactics / Strategy / Endgames / Time, for one side."""
    out = {}
    op = [r for r in rows if r["ply"] < 20]
    slip = next((r for r in op if r["label"] in SERIOUS), None)
    a = mean_acc(op)
    text = f"{opening or 'An unusual opening'}. "
    text += (f"First real mistake was move {slip['ply']//2+1}: {slip['san']} ({slip['best_san']} was better)."
             if slip else "No serious mistakes in your first 10 moves.")
    out["Openings"] = {"grade": "bad" if slip else grade(a), "acc": a, "text": text}

    missed = [r for r in rows if r["label"] in SERIOUS and r["best_tag"]]
    allowed = [r for r in rows if r["label"] in SERIOUS and r["reply_tag"]]
    if missed or allowed:
        worst = common([r["best_tag"] for r in missed] + [r["reply_tag"] for r in allowed])
        text = f"You missed {len(missed)} chance(s) and allowed {len(allowed)}. Practise this pattern: {worst}."
    else:
        text = "You did not miss or allow any clear tactic."
    n = len(missed) + len(allowed)
    out["Tactics"] = {"grade": "good" if n == 0 else "ok" if n <= 2 else "bad", "acc": None, "text": text}

    quiet = [r for r in rows if not r["best_tag"] and not r["reply_tag"] and r["ply"] >= 20 and not r["endgame"]]
    a = mean_acc(quiet)
    if a is None:
        text = "Not enough quiet middlegame positions to judge."
    else:
        text = {"good": "Your quiet moves were strong: good plans.",
                "ok": "Your quiet moves were reasonable. Ask before each one: which piece is doing least?",
                "bad": "Your quiet moves drifted. When nothing is forcing, improve your worst piece or prepare a pawn break."}[grade(a)]
    out["Strategy"] = {"grade": grade(a), "acc": a, "text": text}

    end = [r for r in rows if r["endgame"]]
    a = mean_acc(end)
    if not end:
        text = "This game did not reach an endgame."
    else:
        threw = next((r for r in end if r["win_before"] >= 0.8 and r["win_after"] < 0.6), None)
        if threw:
            text = f"You were winning and let it go at move {threw['ply']//2+1} ({threw['san']}; {threw['best_san']} kept it)."
        else:
            text = {"good": "Clean endgame.", "ok": "Decent endgame. Get your king active early.",
                    "bad": "The endgame cost you. Get your king active and push passed pawns."}[grade(a)]
    out["Endgames"] = {"grade": grade(a), "acc": a, "text": text}

    timed = [r for r in rows if r["spent"] is not None]
    if timed:
        fast_bad = [r for r in timed if r["label"] in SERIOUS and r["spent"] <= 5]
        left = timed[-1]["left"]
        text = (f"Average {statistics.mean(r['spent'] for r in timed):.0f}s a move, {_secs(left)} left at the end. "
                + (f"{len(fast_bad)} serious mistake(s) were played in 5 seconds or less." if fast_bad
                   else "No serious mistakes from rushing."))
        out["Time"] = {"grade": "good" if not fast_bad and left > 30 else "ok" if len(fast_bad) <= 1 else "bad",
                       "acc": None, "text": text}
    return out


def finish(raw, moves, opening):
    meta = raw["meta"]
    sides = {}
    for color in ("white", "black"):
        rows = [r for r in moves if r["color"] == color]
        counts = {}
        for r in rows:
            counts[r["label"]] = counts.get(r["label"], 0) + 1
        acc = mean_acc(rows)
        rating = meta[color].get("rating")
        est = None
        if acc is not None and rating and len(rows) >= 10:
            est = int(round(max(100, min(2800, rating + (acc - 71) * 45)) / 50) * 50)
        sides[color] = {"name": meta[color]["name"], "rating": rating, "result": meta[color].get("result"),
                        "accuracy": acc, "counts": counts, "estimate": est, "notes": notes_for(rows, opening)}
    for r in moves:
        r["explain"] = explain(r)
    return {"id": meta["id"], "url": meta.get("url"), "end": meta.get("end"), "opening": opening,
            "chesscom": meta.get("chesscom"), "sides": sides, "moves": moves}
