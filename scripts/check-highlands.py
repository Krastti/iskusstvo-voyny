"""Audit seeds 0–99 for all compact layouts, separately from the pytest smoke set."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.balance import DEPOSITS
from app.biomes import delivery_times
from app.frontier import frontier, validate
from app.grid import grid


def audit(layout, seed):
    board = frontier(seed, layout)
    geo = grid(board.size)
    assert board.size == (80 if layout == "duel" else 128)
    assert validate(board), (layout, seed)
    resources = {p: k for k, p, _ in board.nodes}
    blocked = set(board.homes) | board.walls | resources.keys()
    costs = [delivery_times(geo, home, blocked, resources) for home in board.homes]
    worst = max(max(row[k] for row in costs) - min(row[k] for row in costs) for k in DEPOSITS)
    return board.biomes.count("s"), len(board.passes), round(worst, 2), board.attempt


if __name__ == "__main__":
    for layout in ("duel", "ffa", "teams"):
        rows = [audit(layout, seed) for seed in range(100)]
        intervals = [(min(col), max(col)) for col in zip(*rows)]
        print(layout, "sand, pass tiles, first delivery spread (s), retries:", *intervals, flush=True)
