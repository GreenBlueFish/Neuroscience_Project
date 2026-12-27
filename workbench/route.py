"""Finds a path for a wire: level and upright pieces, around parts, with few bends.

`find` looks for the cheapest way along the lines that run just beside the parts
nearby. `Lanes` then slides the pieces apart so two wires do not hide each other.
"""

import heapq
from collections import defaultdict

MARGIN = 14             # how far a path keeps from a part
BEND = 45               # one bend costs as much as this much length
THROUGH = 4000          # crossing a part is the last resort, not forbidden
LANE = 6                # the gap between wires side by side
NEAR = 160              # how far around the straight way to look for parts
SLIDE = 12              # how far a wire may move along the side of a part


class Blocks:
    """The rectangles of all parts, in a grid of squares so nearby ones are quick to find."""

    SIZE = 400

    def __init__(self):
        self.rects, self.squares = {}, defaultdict(set)

    def _squares(self, rect):
        for i in range(int(rect[0] // self.SIZE), int(rect[2] // self.SIZE) + 1):
            for j in range(int(rect[1] // self.SIZE), int(rect[3] // self.SIZE) + 1):
                yield i, j

    def set(self, key, rect):
        old = self.rects.pop(key, None)
        if old:
            for square in self._squares(old):
                self.squares[square].discard(key)
        if rect:
            self.rects[key] = rect
            for square in self._squares(rect):
                self.squares[square].add(key)

    def near(self, box):
        if (box[2] - box[0]) * (box[3] - box[1]) > 400 * self.SIZE ** 2 * max(1, len(self.rects) ** 0.5):
            keys = self.rects
        else:
            keys = set().union(*(self.squares.get(s, ()) for s in self._squares(box)))
        found = (self.rects[k] for k in keys)
        return sorted(r for r in found if r[0] < box[2] and r[2] > box[0] and r[1] < box[3] and r[3] > box[1])


def crosses(a, b, rect, by=0):
    """Does a level or upright piece go through a rectangle?"""
    return (min(a[0], b[0]) < rect[2] - by and max(a[0], b[0]) > rect[0] + by
            and min(a[1], b[1]) < rect[3] - by and max(a[1], b[1]) > rect[1] + by)


def find(starts, goals, blocks):
    """A path from one of `starts` to one of `goals`, each (x, y, way x, way y).

    The way points out of the part. The path is a list of points, bends included.
    """
    lead = [(x + dx * MARGIN, y + dy * MARGIN) for x, y, dx, dy in starts]
    land = [(x + dx * MARGIN, y + dy * MARGIN) for x, y, dx, dy in goals]
    every = lead + land
    box = (min(p[0] for p in every) - NEAR, min(p[1] for p in every) - NEAR,
           max(p[0] for p in every) + NEAR, max(p[1] for p in every) + NEAR)
    near = blocks.near(box)
    edge = MARGIN - 1
    xs = sorted({p[0] for p in every} | {r[0] - edge for r in near} | {r[2] + edge for r in near})
    ys = sorted({p[1] for p in every} | {r[1] - edge for r in near} | {r[3] + edge for r in near})
    column = {x: i for i, x in enumerate(xs)}
    row = {y: i for i, y in enumerate(ys)}
    ends = {}
    for k, (x, y) in enumerate(land):
        ends.setdefault((column[x], row[y]), []).append(k)

    # For every grid line, the parts it runs through. Most lines miss most parts.
    in_row, in_column = {}, {}

    def step(i, j, m, n):
        """The cost of going to the next grid point."""
        if j == n:
            if j not in in_row:
                in_row[j] = [(r[0], r[2]) for r in near if r[1] < ys[j] < r[3]]
            low, high, through = xs[min(i, m)], xs[max(i, m)], in_row[j]
        else:
            if i not in in_column:
                in_column[i] = [(r[1], r[3]) for r in near if r[0] < xs[i] < r[2]]
            low, high, through = ys[min(j, n)], ys[max(j, n)], in_column[i]
        cost = high - low
        for start, stop in through:
            if start < high and stop > low:
                cost += THROUGH
        return cost

    left = {}

    def ahead(i, j):
        """The least it can still cost from a grid point, with a bend unless a goal is in line."""
        best = left.get((i, j))
        if best is None:
            x, y = xs[i], ys[j]
            best = left[i, j] = min(abs(x - u) + abs(y - v) + (BEND if x != u and y != v else 0) for u, v in land)
        return best

    heap, came, order = [], {}, 0
    for k, (x, y) in enumerate(lead):
        way = 0 if starts[k][2] else 1              # 0 is level, 1 is upright
        i, j = column[x], row[y]
        toward = starts[k][2] + starts[k][3]
        heapq.heappush(heap, (ahead(i, j), 0, order, (i, j, way), None, toward, k))
        order += 1
    wide, tall = len(xs), len(ys)
    while heap:
        _, so_far, _, here, back, toward, k = heapq.heappop(heap)
        so_far = -so_far
        if here in came:
            continue
        came[here] = back, k
        i, j, way = here
        if way == 2:                                # one more step was added for the last bend
            break
        for goal in ends.get((i, j), ()):
            turn = BEND if way != (0 if goals[goal][2] else 1) else 0
            order += 1
            heapq.heappush(heap, (so_far + turn, -so_far - turn, order, (i, j, 2), (here, goal), 0, k))
        for m, n, new, sign in ((i + 1, j, 0, 1), (i - 1, j, 0, -1), (i, j + 1, 1, 1), (i, j - 1, 1, -1)):
            if not (0 <= m < wide and 0 <= n < tall) or (m, n, new) in came:
                continue
            if new == way and sign == -toward:      # never straight back into the part
                continue
            total = so_far + step(i, j, m, n) + (BEND if new != way else 0)
            order += 1
            heapq.heappush(heap, (total + ahead(m, n), -total, order, (m, n, new), here, sign, k))
    here = next(p for p in came if p[2] == 2)
    (back, goal), k = came[here]
    points = [goals[goal][:2]]
    while back:
        points.append((xs[back[0]], ys[back[1]]))
        back = came[back][0]
    points.append(starts[k][:2])
    return tidy(points[::-1])


def tidy(points):
    """The same path without repeated points or points in the middle of a straight piece."""
    out = []
    for p in points:
        if out and abs(p[0] - out[-1][0]) < 1e-6 and abs(p[1] - out[-1][1]) < 1e-6:
            continue
        while len(out) > 1 and (abs(out[-2][0] - out[-1][0]) < 1e-6 and abs(out[-1][0] - p[0]) < 1e-6
                                or abs(out[-2][1] - out[-1][1]) < 1e-6 and abs(out[-1][1] - p[1]) < 1e-6):
            out.pop()
        out.append((p[0], p[1]))
    return out


class Lanes:
    """Remembers where the pieces of every wire run, and slides new ones beside them."""

    def __init__(self):
        self.runs = defaultdict(dict)       # (way, lane) -> {(wire, piece): (place, low, high)}
        self.where = {}

    def drop(self, key):
        for lane, piece in self.where.pop(key, ()):
            self.runs[lane].pop((key, piece), None)

    def add(self, key, points):
        self.drop(key)
        kept = self.where[key] = []
        for i, (a, b) in enumerate(zip(points, points[1:])):
            way = 0 if abs(a[1] - b[1]) < 1e-6 else 1 if abs(a[0] - b[0]) < 1e-6 else None
            if way is None:
                continue
            place, low, high = a[1 - way], *sorted((a[way], b[way]))
            lane = way, round(place / LANE)
            self.runs[lane][key, i] = place, low, high
            kept.append((lane, i))

    def _taken(self, way, place, low, high):
        middle = round(place / LANE)
        for lane in (middle - 1, middle, middle + 1):
            for at, lo, hi in self.runs.get((way, lane), {}).values():
                if abs(at - place) < LANE - 1 and lo < high - 1 and hi > low + 1:
                    return True
        return False

    def slide(self, points, blocks, fixed=(False, False)):
        """Move each piece sideways to the nearest free lane. Ends move only a little."""
        points = [list(p) for p in points]
        last = len(points) - 2
        for i in range(last + 1):
            a, b = points[i], points[i + 1]
            way = 0 if abs(a[1] - b[1]) < 1e-6 else 1
            place, low, high = a[1 - way], *sorted((a[way], b[way]))
            if not self._taken(way, place, low, high) or (i == 0 and fixed[0]) or (i == last and fixed[1]):
                continue
            end = i == 0 or i == last
            around = points[max(i - 1, 0):i + 3]
            near = blocks.near((min(p[0] for p in around) - 60, min(p[1] for p in around) - 60,
                                max(p[0] for p in around) + 60, max(p[1] for p in around) + 60))
            for n in range(1, 9):
                for by in (n * LANE, -n * LANE):
                    if end and abs(by) > SLIDE:
                        continue
                    new_a, new_b = list(a), list(b)
                    new_a[1 - way] = new_b[1 - way] = place + by
                    if self._taken(way, place + by, low, high) or \
                            not end and any(crosses(new_a, new_b, r, -3) for r in near):
                        continue
                    pieces = [(new_a, new_b)] + ([(points[i - 1], new_a)] if i else []) + \
                        ([(new_b, points[i + 2])] if i < last else [])
                    if any(crosses(p, q, r, 0.1) for p, q in pieces for r in near):
                        continue
                    points[i], points[i + 1] = new_a, new_b
                    break
                else:
                    continue
                break
        return [tuple(p) for p in points]
