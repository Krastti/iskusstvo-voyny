"""Render real terrain data at a fixed 3 px/cell. Only --png needs Pillow and DejaVu Sans.

python scripts/world-atlas.py --seeds 0 1 2 17 42 91 --png docs/worlds-v7.png
"""
import argparse
from itertools import combinations
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.frontier import frontier, validate
from app.grid import grid

N, SCALE = 196, 3
PROFILES = {"valley": "Речная долина", "delta": "Дельта", "divide": "Водораздел",
            "lakes": "Озёрный край", "archipelago": "Архипелаг"}
COLORS = dict(f="#91af83", s="#ddb371", e="#babe77", n="#e1eff0", rocks="#5a5258",
              lake="#5cbbcf", river="#399daf", sea="#275474", trees="#175a46", fir="#346e68",
              rim="#60cd77", bridge="#ffe2ad", route="#ffe565", lab="#fb84bb",
              post="#ffb053", base="#ffffff", ink="#0e202d", muted="#abc5c6")


def describe(seed):
    b = frontier(seed, "pairs")
    assert validate(b) and b.size == N and b.version == 7
    geo = grid(N)
    blocked = b.walls | set(b.homes) | {p for _, p, _ in b.nodes}
    walk = geo.route(b.homes[0], b.laboratory, blocked)
    assert walk
    mountains = b.walls.difference(b.sea, b.river, b.lakes, b.forest)
    min_enemy = min(geo.square_distance(a, c) for (i, a), (j, c)
                    in combinations(enumerate(b.homes), 2) if i//2 != j//2) ** .5
    info = dict(seed=seed, geography=b.geography, attempt=b.attempt, route=len(walk),
                min_enemy=round(min_enemy, 2), posts=len(b.posts), crossings=len(b.crossings),
                overseas=sum(p in b.islands for p in b.posts), forest=len(b.forest), snow=b.biomes.count("n"),
                river=len(b.river), lakes=len(b.lakes), mountain=len(mountains), islands=len(b.islands),
                sea=len(b.sea))
    print(json.dumps(info), flush=True)
    return b, walk, info


def draw(path, rows):
    from PIL import Image, ImageColor, ImageDraw, ImageFont

    def font(n, bold=False):
        return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", n)

    side = N*SCALE
    gap, pad, head, captions = 27, 38, 152, 84
    width = 3*side+2*gap+2*pad
    height = 2*(side+captions)+head+gap+pad
    canvas = Image.new("RGB", (width, height), COLORS["ink"])
    d = ImageDraw.Draw(canvas)
    d.text((pad, 19), "РУБЕЖ   /   Атлас шести миров", font=font(36, True), fill="#ffffff")
    d.text((width-pad, 41), "v7      2 × 2 × 2 × 2      196 × 196      3 пикселя на клетку",
           anchor="rm", font=font(22), fill=COLORS["muted"])
    legend = [("base", "Штабы"), ("lab", "Лаборатория"), ("post", "Торговый пост"),
              ("route", "Путь от штаба № 1"), ("rocks", "Хребты"), ("n", "Снег"),
              ("trees", "Чаща"), ("rim", "Древесина"), ("bridge", "Мост"), ("s", "Песок")]
    x = pad
    for key, label in legend:
        d.rectangle((x, 93, x+16, 109), fill=COLORS[key])
        d.text((x+25, 100), label, font=font(20), anchor="lm", fill="#efefdf")
        x += 25 + round(d.textlength(label, font=font(20))) + 36
    for index, (b, walk, info) in enumerate(rows):
        ox = pad + index%3*(side+gap)
        oy = head + index//3*(side+gap+captions)
        shade = list(b.biomes)
        for layer, color in [(b.walls, "rocks"), (b.lakes, "lake"), (b.river, "river"),
                             (b.sea, "sea"), (b.bridges, "bridge")]:
            for p in layer:
                shade[p] = color
        for p in b.forest:
            shade[p] = "fir" if b.biomes[p] == "n" else "trees"
        for kind, p, _ in b.nodes:
            if kind == "wood":
                shade[p] = "rim"
        patch = Image.new("RGB", (N,N))
        palette = {k: ImageColor.getrgb(c) for k,c in COLORS.items()}
        patch.putdata([palette.get(k, palette["f"]) for k in shade])
        canvas.paste(patch.resize((side,side), Image.Resampling.NEAREST), (ox,oy))

        def point(p):
            return ox + SCALE*(p%N) + SCALE//2, oy + SCALE*(p//N) + SCALE//2

        def box(p,r):
            x,y = point(p)
            return x-r, y-r, x+r, y+r

        d.line([point(p) for p in (b.homes[0], *walk)], fill=COLORS["ink"], width=5)
        d.line([point(p) for p in (b.homes[0], *walk)], fill=COLORS["route"], width=3)
        for p in b.posts:
            x,y = point(p)
            d.polygon([(x-8,y),(x,y-8),(x+8,y),(x,y+8)], fill=COLORS["post"], outline=COLORS["ink"], width=2)
        d.rectangle(box(b.laboratory, 9), fill=COLORS["lab"], outline=COLORS["ink"], width=2)
        d.text(point(b.laboratory), "+", font=font(16, True), fill=COLORS["ink"], anchor="mm")
        for i,p in enumerate(b.homes):
            d.ellipse(box(p,10), fill=COLORS["base"], outline=COLORS["ink"], width=2)
            x,y = point(p)
            d.text((x,y-1), str(i+1), font=font(13, True), fill=COLORS["ink"], anchor="mm")
        d.text((ox,oy+side+10), PROFILES[b.geography], font=font(24, True), fill="white")
        d.text((ox+side,oy+side+10), f"Сид {info['seed']}", font=font(23), anchor="rt", fill=COLORS["route"])
        d.text((ox,oy+side+46), f"Путь: {len(walk)} кл.    Переправы: {len(b.crossings)}    Посты за морем: {info['overseas']}",
               font=font(19), fill=COLORS["muted"])
    canvas.save(path, optimize=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--seeds", nargs="+", type=int, required=True)
    cli.add_argument("--png", type=Path)
    opt = cli.parse_args()
    worlds = [describe(seed) for seed in opt.seeds]
    if opt.png:
        if len(worlds) != 6:
            cli.error("Supply six seeds for the two-row print")
        draw(opt.png, worlds)
