"""Geometry belongs to the match; a 64×64 replay can coexist with a 256×256 game."""

from functools import lru_cache
from heapq import heappop, heappush


class Grid:
    def __init__(self, size):
        if size not in (64, 80, 128, 196, 256):
            raise ValueError("Неподдерживаемый размер поля")
        self.size = size
        self.count = size * size
        self.adj = tuple(
            tuple(
                q
                for q in (
                    p - 1 if p % size else -1,
                    p - size,
                    p + size,
                    p + 1 if p % size != size - 1 else -1,
                )
                if 0 <= q < self.count
            )
            for p in range(self.count)
        )

    def cell(self, x, y):
        return x + self.size * y

    def point(self, pos):
        return pos % self.size, pos // self.size

    def mirror(self, pos):
        x, y = self.point(pos)
        return self.cell(self.size - 1 - x, y)

    def dist(self, a, b):
        n = self.size
        return abs(a % n - b % n) + abs(a // n - b // n)

    def square_distance(self, a, b):
        n = self.size
        return (a % n - b % n) ** 2 + (a // n - b // n) ** 2

    def around(self, pos, radius=1):
        x, y = self.point(pos)
        for i in range(-radius, radius + 1):
            d = radius - abs(i)
            for j in range(-d, d + 1):
                if 0 <= x + i < self.size and 0 <= y + j < self.size:
                    yield self.cell(x + i, y + j)

    @lru_cache(maxsize=2048)
    def disk(self, pos, radius):
        x, y = self.point(pos)
        span = 0
        for j in range(-radius, radius + 1):
            if 0 <= j + y < self.size:
                half = int((radius * radius - j * j) ** 0.5)
                lo, hi = max(0, x - half), min(self.size - 1, x + half)
                span |= ((1 << (hi - lo + 1)) - 1) << self.cell(lo, y + j)
        return span

    def route(self, start: int, end: int, blocked, adjacent=False, busy=None, *, budget=None) -> list[int] | None:
        """A*: [] is success. Only speculative detours can have a search budget."""
        if not 0 <= end < self.count or (not adjacent and end in blocked and end != start):
            return None
        adj, dist = self.adj, self.dist
        if adjacent and all(p in blocked and p != start for p in adj[end]):
            return None
        todo = [(dist(start, end), 0, start)]
        links = {start: start}
        costs = {start: 0}
        while todo:
            _, neg, p = heappop(todo)
            cost = -neg
            if cost != costs[p]:
                continue
            if p == end or (adjacent and p in adj[end]):
                path = []
                while p != start:
                    path.append(p)
                    p = links[p]
                return path[::-1]
            if budget is not None and len(links) >= budget:
                return None
            for q in adj[p]:
                if q in blocked:
                    continue
                n = cost + (5 if busy and q in busy else 1)
                if n < costs.get(q, 10**8):
                    costs[q] = n
                    links[q] = p
                    heappush(todo, (n + dist(q, end), -n, q))
        return None

    def preserves_access(self, site: int, blocked) -> bool:
        """Removing a free tile must not split walkable ground into separate regions."""
        free = set(self.adj[site]) - blocked
        if not free:
            return False
        start = free.pop()
        seen = {start, site}
        visit = [start]
        for p in visit:
            for q in self.adj[p]:
                if q not in seen and q not in blocked:
                    free.discard(q)
                    if not free:
                        return True
                    seen.add(q)
                    visit.append(q)
        return not free


@lru_cache(maxsize=5)
def grid(size):
    return Grid(size)


def bit(pos):
    # Do not keep one full-width Python bigint for each of the 65,536 cells.
    return 1 << pos
