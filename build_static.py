"""Writes the whole site as plain files into site/, for a web host that cannot run anything."""
import json, os, shutil, time

import chess.svg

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
    for page, kind in (("games", "rapid"), ("daily", "daily"), ("fast", "fast")):
        save(f"{p.user}/{page}", report.game_list(kind, p))
    listing.append({"user": p.user, "name": p.name, "games": len(reviews)})
    print(p.user, len(reviews), "games", flush=True)
save("players", listing)
save("pieces", chess.svg.PIECES)
save("built", {"time": int(time.time())})
