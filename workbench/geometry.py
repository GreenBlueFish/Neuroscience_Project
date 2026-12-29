"""Small sums about points and lines. No window code."""

import math

from PySide6.QtGui import QPainterPath

from .route import SLIDE, corner, find

CLEAR = 8                   # how close to a part a stretch can be pushed


def middle(points):
    """The point halfway along a path."""
    lengths = [math.dist(a, b) for a, b in zip(points, points[1:])]
    left = sum(lengths) / 2
    for (a, b), length in zip(zip(points, points[1:]), lengths):
        if left <= length and length:
            return a[0] + (b[0] - a[0]) * left / length, a[1] + (b[1] - a[1]) * left / length
        left -= length
    return points[0]


def rounded(points, radius=8):
    path = QPainterPath()
    if not points:
        return path
    path.moveTo(*points[0])
    for a, b, c in zip(points, points[1:], points[2:]):
        before, after = math.dist(a, b), math.dist(b, c)
        r = min(radius, before / 2, after / 2)
        if r < 0.5:
            path.lineTo(*b)
            continue
        path.lineTo(b[0] + (a[0] - b[0]) * r / before, b[1] + (a[1] - b[1]) * r / before)
        path.quadTo(b[0], b[1], b[0] + (c[0] - b[0]) * r / after, b[1] + (c[1] - b[1]) * r / after)
    path.lineTo(*points[-1])
    return path


def nearest(where, a, b):
    """The point of a piece closest to the mouse."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    size = dx * dx + dy * dy
    t = 0 if not size else max(0, min(1, ((where.x() - a[0]) * dx + (where.y() - a[1]) * dy) / size))
    return a[0] + t * dx, a[1] + t * dy


def gap(where, a, b):
    return math.dist(nearest(where, a, b), (where.x(), where.y()))


def aim(ports, toward, fixed=None):
    """The port that faces a point best, slid along its side to line up with it."""
    fixed = len(ports) == 1 if fixed is None else fixed

    def turn(p):
        dx, dy = toward[0] - p[0], toward[1] - p[1]
        return (dx * p[2] + dy * p[3]) / (math.hypot(dx, dy) or 1)

    x, y, dx, dy = max(ports, key=turn)
    if fixed:
        return x, y
    if dx:
        return x, max(y - SLIDE, min(y + SLIDE, toward[1]))
    return max(x - SLIDE, min(x + SLIDE, toward[0])), y


def line_up(starts, goals):
    """Move a side goal a little if that puts it level with the start, for one straight line."""
    y = starts[0][1]
    return [(g[0], y, g[2], g[3]) if g[2] and len(goals) > 1 and abs(g[1] - y) <= SLIDE else g for g in goals]


def through(starts, bends, goals, blocks):
    """A path shaped by hand: from a start, through every bend, to a goal.

    The bends stay exactly where they are. Only the way from each part to its nearest bend is
    found for you, when a straight line would be slanted or would cut through the part.
    """
    bends = [tuple(b) for b in bends]
    ends = [*bends, bends[-1]]
    first = leg(starts, bends[0], ends[1] if len(bends) > 1 else None, blocks)
    if len(bends) == 1:
        away = first[-2]
        last = leg(goals, bends[0], away, blocks)
    else:
        last = leg(goals, bends[-1], bends[-2], blocks)
    return [*first, *bends[1:], *last[::-1][1:]]


def leg(ports, bend, beyond, blocks):
    """From a part to a bend. `beyond` is where the path goes after it."""
    straight = [p for p in ports for q in [aim([p], bend, len(ports) == 1)]
                if level(q, bend) and (bend[0] - q[0]) * p[2] > 0 or upright(q, bend) and (bend[1] - q[1]) * p[3] > 0]
    if straight:
        port = min(straight, key=lambda p: math.dist(p[:2], bend))
        spot = aim([port], bend, len(ports) == 1)
        return [(spot[0], bend[1]) if port[2] else (bend[0], spot[1]), bend]
    return find(ports, corner(bend, beyond) if beyond else corner(bend), blocks)


def clear(bends, ports, middle):
    """Keep the first bend, and the stretch it is on, just outside the part it is joined to."""
    for way in (0, 1):                  # a port on the side, then one on top
        across = [p for p in ports if p[2 + way] and abs(bends[0][1 - way] - p[1 - way]) <= (SLIDE if len(ports) > 1 else 1)]
        inside = [p for p in across if min(p[way] + p[2 + way] * CLEAR, middle[way]) - 0.01
                  < bends[0][way] < max(p[way] + p[2 + way] * CLEAR, middle[way]) + 0.01]
        if inside:
            port = inside[0]
            old, new = bends[0][way], port[way] + port[2 + way] * CLEAR
            kept = list(bends)
            for i, bend in enumerate(bends):
                if abs(bend[way] - old) > 0.01:
                    break
                kept[i] = (new, bend[1]) if way == 0 else (bend[0], new)
            return kept
    return bends


def level(a, b):
    return abs(a[1] - b[1]) < 1


def upright(a, b):
    return abs(a[0] - b[0]) < 1
