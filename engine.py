"""Stockfish looks at every position of a game; the result is saved as data/players/<name>/raw/<id>.json."""
import io, json, os, re

import chess, chess.engine, chess.pgn

HERE = os.path.dirname(os.path.abspath(__file__))
SF = os.environ.get("STOCKFISH") or os.path.join(HERE, "engine", "stockfish", "stockfish-macos-universal")
NODES = 200_000          # first pass over hundreds of games
DEEP = 1_200_000         # second look, and any single new game

OWNER = ""  # this copy has no owner section: one player, under data/players
PLAYER = "ashfri10"


class Player:
    """Everyone but the owner gets a folder of their own, so games never mix."""

    def __init__(self, name):
        self.user = name.lower()
        if not re.fullmatch(r"[a-z0-9_-]+", self.user):
            raise SystemExit("not a chess.com name: " + self.user)
        self.owner = self.user == OWNER
        self.name = self.user
        self.data = os.path.join(HERE, "data") if self.owner else os.path.join(HERE, "data", "players", self.user)
        self.raw = os.path.join(self.data, "raw")
        self.kinds = ("rapid", "daily") if self.owner else ("rapid", "daily", "blitz", "bullet")


def players():
    """The owner first, then whoever has a folder under data/players."""
    others = os.path.join(HERE, "data", "players")
    names = sorted(n for n in os.listdir(others) if os.path.isdir(os.path.join(others, n, "raw"))) if os.path.isdir(others) else []
    return [Player(n) for n in names]


# the command line tools work on one player: CHESS_PLAYER=name
CURRENT = Player(os.environ.get("CHESS_PLAYER", PLAYER))
USER, DATA, RAW, KINDS = CURRENT.user, CURRENT.data, CURRENT.raw, CURRENT.kinds



def open_engine(threads=1, hash_mb=32):
    e = chess.engine.SimpleEngine.popen_uci(SF)
    e.configure({"Threads": threads, "Hash": hash_mb})
    return e


def game_id(g):
    return g["url"].rstrip("/").split("/")[-1]


def line(info):
    """(centipawns from White, mate in n from White or None, principal variation)"""
    s = info["score"].white()
    pv = [m.uci() for m in info.get("pv", [])[:8]]
    return [s.score(mate_score=10000), s.mate(), pv]


def analyse_position(engine, board, nodes=NODES):
    if board.is_checkmate():
        v = -10000 if board.turn == chess.WHITE else 10000
        return [[v, 0, []]]
    if board.is_stalemate() or board.is_insufficient_material():
        return [[0, None, []]]
    infos = engine.analyse(board, chess.engine.Limit(nodes=nodes), multipv=2)
    return [line(i) for i in infos]


def analyse_pgn(engine, pgn_text, nodes=NODES):
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    if game is None:
        raise ValueError("could not read that PGN")
    board = game.board()
    positions = [analyse_position(engine, board, nodes)]
    moves, clocks = [], []
    for node in game.mainline():
        moves.append(node.move.uci())
        clocks.append(node.clock())
        board.push(node.move)
        positions.append(analyse_position(engine, board, nodes))
    return {"moves": moves, "clocks": clocks, "positions": positions, "start": game.board().fen()}


def save_raw(gid, meta, raw, folder=None):
    folder = folder or RAW
    os.makedirs(folder, exist_ok=True)
    raw["meta"] = meta
    tmp = os.path.join(folder, gid + ".tmp")
    with open(tmp, "w") as f:
        json.dump(raw, f, separators=(",", ":"))
    os.replace(tmp, os.path.join(folder, gid + ".json"))


def meta_of(g):
    return {
        "id": game_id(g), "url": g["url"], "pgn": g["pgn"], "end": g["end_time"],
        "time_control": g.get("time_control"), "time_class": g.get("time_class"),
        "white": {"name": g["white"]["username"], "rating": g["white"]["rating"], "result": g["white"]["result"]},
        "black": {"name": g["black"]["username"], "rating": g["black"]["rating"], "result": g["black"]["result"]},
        "chesscom": g.get("accuracies"),
    }


def pending(games, player=None):
    player = player or CURRENT
    return [g for g in games if g.get("rules") == "chess" and g.get("time_class") in player.kinds and g.get("pgn")
            and '[Result "*"]' not in g["pgn"]
            and not os.path.exists(os.path.join(player.raw, game_id(g) + ".json"))]


