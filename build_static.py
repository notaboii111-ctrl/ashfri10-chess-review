"""Writes the whole site as plain files into site/, for a web host that cannot run anything."""
import json, os, shutil, time, zipfile

import chess, chess.svg

import engine, report

OUT = os.path.join(engine.HERE, "site")


def save(name, data):
    path = os.path.join(OUT, "api", name + ".json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, separators=(",", ":"))


shutil.rmtree(OUT, ignore_errors=True)
shutil.copytree(os.path.join(engine.HERE, "web"), OUT)
with open(os.path.join(OUT, "config.js"), "w") as f:
    f.write("window.STATIC = true;\n")

listing = []
for p in engine.players():
    reviews = report.reviewed(p)
    for _, r in reviews:
        save(f"{p.user}/game/{r['id']}", r)
    save(f"{p.user}/me", {"user": p.user, "owner": p.owner, "name": p.name})
    save(f"{p.user}/report", report.build(p))
    save(f"{p.user}/highlights", report.highlights(p))
    for page, kind in (("games", "rapid"), ("daily", "daily"), ("fast", "fast")):
        save(f"{p.user}/{page}", report.game_list(kind, p))
    listing.append({"user": p.user, "name": p.name, "games": len(reviews)})
    print(p.user, len(reviews), "games", flush=True)
save("players", listing)
save("pieces", chess.svg.PIECES)
with open(os.path.join(engine.HERE, "data", "puzzles.json")) as f:
    save("puzzles", json.load(f))
save("built", {"time": int(time.time())})

# pasted games: the review code goes along, to run in the browser
done = {}
for p in engine.players():
    for raw, r in report.reviewed(p):
        done[" ".join(raw["moves"])] = r["id"]
    save(f"{p.user}/done", done)
with zipfile.ZipFile(os.path.join(OUT, "py.zip"), "w", zipfile.ZIP_DEFLATED) as z:
    package = os.path.dirname(chess.__file__)
    for folder, _, names in os.walk(package):
        for n in names:
            if n.endswith(".py"):
                path = os.path.join(folder, n)
                z.write(path, os.path.join("chess", os.path.relpath(path, package)))
    for n in ("review.py", "pgn_review.py", "data/fit.json"):
        z.write(os.path.join(engine.HERE, n), n)
    for n in sorted(os.listdir(os.path.join(engine.HERE, "book"))):
        z.write(os.path.join(engine.HERE, "book", n), "book/" + n)
