"""Automatic wire paths on random drawings."""

import random
import time

from workbench.route import Blocks, Lanes, crosses, find, tidy

SIDES = ((1, 0), (-1, 0), (0, -1))


def ports(rect):
    x0, y0, x1, y1 = rect
    return [(x1, (y0 + y1) / 2, 1, 0), (x0, (y0 + y1) / 2, -1, 0), ((x0 + x1) / 2, y0, 0, -1)]


def drawing(rnd, n, spread):
    blocks = Blocks()
    while len(blocks.rects) < n:
        x, y = rnd.uniform(0, spread), rnd.uniform(0, spread)
        rect = (x, y, x + rnd.uniform(40, 180), y + rnd.uniform(40, 120))
        if not blocks.near((rect[0] - 32, rect[1] - 32, rect[2] + 32, rect[3] + 32)):
            blocks.set(len(blocks.rects), rect)
    return blocks


def test_thousands_of_paths_cross_no_part():
    rnd = random.Random(1)
    for case in range(60):
        n = rnd.choice([2, 8, 30, 80])
        blocks, lanes = drawing(rnd, n, 260 * n ** 0.5), Lanes()
        for i in range(50):
            a, b = rnd.randrange(n), rnd.randrange(n)
            here, there = ports(blocks.rects[a]), ports(blocks.rects[b])
            points = find(here[:1], here[1:], blocks) if a == b else find(here, there, blocks)
            moved = lanes.slide(points, blocks)
            lanes.add(i, moved)
            assert len(points) >= 2 and points == tidy(points) and len(moved) == len(points)
            for path in (points, moved):
                for p, q in zip(path, path[1:]):
                    assert abs(p[0] - q[0]) < 1e-6 or abs(p[1] - q[1]) < 1e-6
                    assert not any(crosses(p, q, r, 0.5) for r in blocks.rects.values()), (case, i, name, path)


def test_the_simple_cases_are_simple():
    blocks = Blocks()
    a, b = (0, 0, 40, 40), (200, 0, 240, 40)
    blocks.set("a", a), blocks.set("b", b)
    assert find(ports(a), ports(b), blocks) == [(40, 20), (200, 20)]
    blocks.set("wall", (100, 0, 140, 40))
    assert len(find(ports(a), ports(b), blocks)) == 4       # two bends, from the top or over the wall
    loop = find([(40, 20, 1, 0)], [(20, 0, 0, -1)], blocks)
    assert loop[0] == (40, 20) and loop[-1] == (20, 0) and len(loop) == 5
    blocks.set("wall", None)
    assert find(ports(a), ports(b), blocks) == [(40, 20), (200, 20)]


def test_wires_side_by_side_keep_apart():
    blocks, lanes = Blocks(), Lanes()
    a, b = (0, 0, 40, 40), (200, 300, 240, 340)
    blocks.set("a", a), blocks.set("b", b)
    found = []
    for i in range(3):
        path = lanes.slide(find([(40, 20, 1, 0)], [(200, 320, -1, 0)], blocks), blocks)
        lanes.add(i, path)
        found.append(path)
    assert len({p[1][0] for p in found}) == 3 and len({p[0][1] for p in found}) == 3


def test_boxed_in_still_gives_a_path():
    blocks = Blocks()
    blocks.set("a", (0, 0, 40, 40)), blocks.set("over", (-100, -100, 200, 200)), blocks.set("b", (400, 0, 440, 40))
    assert find([(40, 20, 1, 0)], [(400, 20, -1, 0)], blocks) == [(40, 20), (400, 20)]


def test_quick_enough_to_follow_the_mouse():
    rnd = random.Random(3)
    blocks = drawing(rnd, 100, 2600)
    times = []
    for _ in range(100):
        a, b = rnd.sample(range(100), 2)
        start = time.perf_counter()
        find(ports(blocks.rects[a]), ports(blocks.rects[b]), blocks)
        times.append(time.perf_counter() - start)
    print("typical", sorted(times)[50], "slowest", max(times))
    assert sorted(times)[50] < 0.05
