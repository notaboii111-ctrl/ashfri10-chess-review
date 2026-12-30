"""Run by GitHub on a timer: review every newly finished game.
chess.com's monthly archives hold completed games only, never one still being played."""
import json, os, subprocess

import engine

LIMIT = 60  # games per run; anything left waits for the next one


def fetch_json(url):
    r = subprocess.run(["curl", "-sS", "-f", "-L", "-m", "60", "-A", "chess-game-review/1.0", url], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"chess.com did not answer: {r.stderr.strip()}")
    return json.loads(r.stdout)


new = 0
e = None
for player in engine.players():
    games = []
    for url in fetch_json(f"https://api.chess.com/pub/player/{player.user}/games/archives")["archives"][-2:]:
        games += fetch_json(url)["games"]
    todo = sorted(engine.pending(games, player), key=lambda g: -g["end_time"])
    for g in todo[:max(0, LIMIT - new)]:
        e = e or engine.open_engine(threads=os.cpu_count() or 2, hash_mb=256)
        engine.save_raw(engine.game_id(g), engine.meta_of(g), engine.analyse_pgn(e, g["pgn"], engine.DEEP), player.raw)
        new += 1
    print(player.user, "games waiting:", len(todo), flush=True)
if e:
    e.quit()
if os.environ.get("GITHUB_OUTPUT"):
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write(f"new={new}\n")
