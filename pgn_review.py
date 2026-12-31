"""Runs inside the browser (Pyodide): reads a pasted PGN and judges it with the same review.py
as every other game. The engine itself is run by local.js."""
import io, json, re, time

import chess, chess.pgn

import review

RESULTS = {"1-0": ("win", "lost"), "0-1": ("lost", "win"), "1/2-1/2": ("agreed", "agreed")}


def fixed(board):
    """Positions the engine need not look at."""
    if board.is_checkmate():
        return [[-10000 if board.turn == chess.WHITE else 10000, 0, []]]
    if board.is_stalemate() or board.is_insufficient_material():
        return [[0, None, []]]
    return None


def parse(text):
    game = chess.pgn.read_game(io.StringIO(text))
    if game is None or game.errors or not list(game.mainline_moves()):
        return json.dumps({"error": "That does not look like a full PGN."})
    h = game.headers
    if h.get("Variant", "Standard") not in ("Standard", "From Position"):
        return json.dumps({"error": "Only normal chess games can be reviewed."})
    result = h.get("Result", "*")
    if result not in RESULTS:  # never help with a game that is still being played
        return json.dumps({"error": "That game has no result yet. Only finished games can be reviewed."})
    control = h.get("TimeControl", "")
    timed = bool(re.match(r"^\d+(\+\d+)?$", control))
    board = game.board()
    fens, done, moves, clocks = [board.fen()], [fixed(board)], [], []
    for node in game.mainline():
        moves.append(node.move.uci())
        clocks.append(node.clock() if timed else None)
        board.push(node.move)
        fens.append(board.fen())
        done.append(fixed(board))
    now = int(time.time())
    meta = {"id": f"local-{now}", "url": None, "end": now, "time_control": control if timed else "pgn",
            "time_class": "daily" if "/" in control else "rapid", "chesscom": None}
    for color, outcome in zip(("White", "Black"), RESULTS[result]):
        rating = h.get(color + "Elo", "")
        meta[color.lower()] = {"name": h.get(color, "").replace("?", "") or color, "result": outcome,
                               "rating": int(rating) if rating.isdigit() else None}
    return json.dumps({"moves": moves, "clocks": clocks, "start": game.board().fen(), "meta": meta, "fens": fens, "fixed": done})


def judge(text):
    return json.dumps(review.review(json.loads(text)))
