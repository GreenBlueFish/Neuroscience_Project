"""Where wires meet a part: evenly spaced spots along each side, right on its outline."""

STEP = 8                # between two spots, when there is room
ROOM = {                # how far up and down the side of each shape the spots may go
    "pyramidal": (-13, 17), "stellate": (-14, 15), "pv": (-14, 14), "relay_first": (-14, 14),
    "relay_higher": (-14, 14), "reticular": (-9, 9), "sst": (-15, 15), "vip": (-15, 15), "inhibitory": (-15, 15),
}
TOP = {"stellate": (-7, 7), "pv": (-12, 12), "relay_first": (-12, 12), "relay_higher": (-12, 12),
       "reticular": (-16, 16)}


def room(kind, top=False):
    return TOP.get(kind, (-16, 16)) if top else ROOM.get(kind, (-16, 16))


def turn(points, way):
    """What a path does after leaving a part along `way` (0 level, 1 upright).

    Returns (-1, 0 or 1, how far away): it turns up or left, runs straight to its other end,
    or turns down or right.
    """
    first = before = points[0]
    for p in points[1:]:
        if abs(p[1 - way] - first[1 - way]) > 0.6:
            return (1 if p[1 - way] > first[1 - way] else -1), abs(before[way] - first[way])
        before = p
    return 0, 0


def order(groups):
    """Sort the wires on one side so they do not cross just before the part.

    `groups` maps a name to the turns of the wires that share a spot. Of those coming from above,
    the one that turns closest to the part goes on top. From below, it goes at the bottom.
    """
    above, middle, below = [], [], []
    for name, turns in groups.items():
        ways = {way for way, _ in turns}
        near = min(far for _, far in turns)
        if ways == {-1}:
            above.append((near, name))
        elif ways == {1}:
            below.append((-near, name))
        else:
            middle.append((0, name))
    return [[name for _, name in sorted(part)] for part in (above, middle, below)]


def spread(above, middle, below, low, high):
    """{name: distance from the middle of the side}, evenly spaced. Straight wires get the middle."""
    names = [*above, *middle, *below]
    if len(names) < 2:
        return dict.fromkeys(names, 0)
    step = min(STEP, (high - low) / (len(names) - 1))
    center = len(above) + (len(middle) - 1) / 2 if middle else (len(names) - 1) / 2
    start = max(low, min(high - step * (len(names) - 1), -center * step))
    return {name: start + i * step for i, name in enumerate(names)}


def shift(points, way, place):
    """Slide the first stretch of a path to `place`, keeping the rest. Gives None for a straight path."""
    first = points[0][1 - way]
    n = next((i for i, p in enumerate(points) if abs(p[1 - way] - first) > 0.6), None)
    if n is None:
        return None
    return [(p[0], place) if way == 0 else (place, p[1]) for p in points[:n]] + list(points[n:])
