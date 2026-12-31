"""Pick practice puzzles out of the lichess puzzle database (public domain, database.lichess.org).
  ./.venv/bin/python -I make_puzzles.py part.zst data/puzzles.json
A slice from the start of the file is enough: puzzle ids are random."""
import csv, io, json, random, sys

import chess
import zstandard

THEMES = ("fork", "pin", "skewer", "discoveredAttack", "hangingPiece", "trappedPiece", "mateIn1", "mateIn2", "backRankMate")
LEVELS = (("easy", 900, 1300), ("medium", 1300, 1700), ("hard", 1700, 2100))
EACH = 40  # per theme and level

pools = {(t, l): [] for t in THEMES for l, _, _ in LEVELS}
stream = io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(open(sys.argv[1], "rb")), encoding="utf-8", errors="replace")
try:
    rows = csv.reader(stream)
    header = next(rows)
    for row in rows:
        if len(row) != len(header):
            continue
        p = dict(zip(header, row))
        if int(p["Popularity"]) < 90 or int(p["NbPlays"]) < 1000:
            continue
        for level, lo, hi in LEVELS:
            if lo <= int(p["Rating"]) < hi:
                for t in THEMES:
                    if t in p["Themes"].split():
                        pools[t, level].append(p)
except zstandard.ZstdError:
    pass  # the slice ends in the middle

random.seed(7)
themes, used = {t: [] for t in THEMES}, set()
for (theme, level), pool in pools.items():
    random.shuffle(pool)
    taken = 0
    for p in pool:
        if taken == EACH or p["PuzzleId"] in used:
            continue
        board = chess.Board(p["FEN"])
        moves = p["Moves"].split()
        board.push_uci(moves[0])  # their move sets the puzzle up
        fens, sans, mates = [board.fen()], [], []
        for i, u in enumerate(moves[1:]):
            move = chess.Move.from_uci(u)
            sans.append(board.san(move))
            if i == len(moves) - 2:  # any mate counts for the last move
                for other in board.legal_moves:
                    board.push(other)
                    if board.is_checkmate():
                        mates.append(other.uci())
                    board.pop()
            board.push(move)
            fens.append(board.fen())
        entry = {"id": p["PuzzleId"], "level": level, "rating": int(p["Rating"]), "setup": moves[0], "moves": moves[1:], "fens": fens, "sans": sans}
        if len(mates) > 1:
            entry["mates"] = mates
        themes[theme].append(entry)
        used.add(p["PuzzleId"])
        taken += 1
    print(theme, level, taken, "of", len(pool))
with open(sys.argv[2], "w") as f:
    json.dump({"themes": themes}, f, separators=(",", ":"))
