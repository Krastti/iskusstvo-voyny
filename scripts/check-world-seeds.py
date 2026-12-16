"""Audit deterministic v7 geography in each format, independently of the in-game accept/retry loop."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.balance import DEPOSITS
from app.frontier import frontier, validate
from app.grid import grid
from app.heartland import opening_budget
from app.shipping import sea_route


LAYOUTS = {"duel": 80, "ffa": 128, "teams": 128, "eight": 196, "pairs": 196}


def paths(geo, source, blocked):
    cost = {source: 0}
    queue = [source]
    for p in queue:
        for q in geo.adj[p]:
            if q not in cost and q not in blocked:
                queue.append(q)
                cost[q] = cost[p] + 1
    return cost


def trial(pair):
    mode, seed = pair
    frontier.cache_clear()
    then = perf_counter()
    b = frontier(seed, mode)
    creation = perf_counter() - then
    frontier.cache_clear()
    assert b == frontier(seed, mode), pair
    assert b.size == LAYOUTS[mode] and validate(b), pair
    geo = grid(b.size)
    homes = b.homes
    alliance = [0,1,0,1] if mode == "teams" else [0,0,1,1,2,2,3,3] if mode == "pairs" else list(range(len(homes)))
    minimum = min(geo.square_distance(a, c) for (i, a), (j, c)
                  in combinations(enumerate(homes), 2) if alliance[i] != alliance[j]) ** .5
    assert minimum >= 30, (pair, minimum)
    radii = [((x-(b.size-1)/2)**2+(y-(b.size-1)/2)**2)**.5 for x,y in map(geo.point, homes)]
    # A sorted matrix of pair distances is unchanged by rotations, reflections and relabelling.
    shape = tuple(sorted(geo.square_distance(a,c) for a,c in combinations(homes, 2)))
    budgets = opening_budget(b)
    stock, delay = [], []
    for k in DEPOSITS:
        amounts = [s[k] for s,_ in budgets]
        delivery = [t[k] for _,t in budgets]
        stock.append(max(amounts) / min(amounts) - 1)
        delay.append(max(delivery) - min(delivery))
    assert max(stock) <= .100001 and max(delay) <= 3.600001, pair
    blocked = b.walls | set(homes) | {p for _,p,_ in b.nodes}
    walk = paths(geo, b.laboratory, blocked)
    distances = [1+min(walk[p] for p in geo.adj[h] if p in walk) for h in homes]
    assert set(b.passes).issubset(walk) and set(b.bridges).issubset(walk), pair
    assert all(any(p not in blocked for p in geo.adj[h]) for h in homes), pair
    assert set(b.forest) <= b.walls and 0 < b.biomes.count("n"), pair
    assert .125 <= b.biomes.count("s")/geo.count <= .2, pair
    assert len(b.posts) > 1 and len(b.posts) == len(set(b.posts)), pair
    offshore = set(b.posts) - walk.keys()
    assert offshore == set(b.posts) & set(b.islands), pair
    if b.sea:
        sea = set(b.sea)
        coast = {q for p in sea for q in geo.adj[p] if q in walk and q not in b.bridges}
        origin = min(coast, key=walk.get)
        for post in offshore:
            island = paths(geo, post, blocked)
            beach = next(p for p in island if any(q in sea for q in geo.adj[p]))
            assert sea_route(geo, sea, origin, beach), (pair, post)
        if b.geography == "archipelago":
            assert len(offshore) >= 2, pair
    return dict(seed=seed, mode=mode, shape=shape, profile=b.geography, enemy=minimum,
                radial=max(radii)-min(radii), routes=distances, offshore=len(offshore),
                attempt=b.attempt, stock=max(stock), delivery=max(delay), build_s=creation,
                snow=b.biomes.count("n")/geo.count, forest=len(b.forest)/geo.count)


def report(rows):
    for mode in LAYOUTS:
        group = [r for r in rows if r["mode"] == mode]
        unique = len({r["shape"] for r in group})
        paths = {tuple(sorted(r["routes"])) for r in group}
        if len(group) > 5:
            assert len(paths) > len(group) // 2, mode
            if mode != "duel":
                assert unique == len(group) and median(r["radial"] for r in group) > 4, mode
        print(json.dumps(dict(mode=mode, worlds=len(group), profiles=sorted({r["profile"] for r in group}),
            shapes=unique, routes=len(paths), median_radial_spread=round(median(r["radial"] for r in group),2),
            min_enemy=round(min(r["enemy"] for r in group),2), max_stock_percent=round(max(r["stock"] for r in group)*100,2),
            max_delivery_s=round(max(r["delivery"] for r in group),1), min_snow=round(min(r["snow"] for r in group)*100,1),
            offshore=sum(r["offshore"] for r in group), most_tries=1+max(r["attempt"] for r in group),
            max_build_s=round(max(r["build_s"] for r in group),3))), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--workers", type=int, default=2)
    cli.add_argument("--count", type=int, default=20)
    cli.add_argument("--output", type=Path)
    opt = cli.parse_args()
    seeds = [*range(opt.count), *[n for n in (42, 91, 107, 2**31-1) if n >= opt.count]]
    with ProcessPoolExecutor(opt.workers) as pool:
        rows = list(pool.map(trial, ((mode, seed) for seed in seeds for mode in LAYOUTS)))
    if opt.output:
        opt.output.write_text(json.dumps(rows, indent=1))
    report(rows)
