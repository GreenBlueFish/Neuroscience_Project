"""How many cells and how many synapses."""

import math
from fractions import Fraction


def split_sizes(n, shares, minimum=1):
    """Split n cells by share, exactly, without looping over cells.

    Every entry starts at `minimum`. Each further cell goes to the entry furthest
    below its ideal, n * share / total, and ties go to the first one.
    """
    if n <= minimum * len(shares):
        return [minimum] * len(shares)
    exact = [Fraction(str(share)) for share in shares]
    scale = math.lcm(*(share.denominator for share in exact))
    parts = [int(share * scale) for share in exact]
    total = sum(parts)

    # Giving out cells one at a time is the same as taking them in order of how far
    # below ideal the entry is. So find the lowest whole level where every cell above
    # that level has been given out, then hand out the few that are left in order.
    def sizes_at(level):
        return [max(minimum, (n * part - level * total) // total + 1) for part in parts]

    low, high = 0, len(parts) + 1
    while low < high:
        middle = (low + high) // 2
        if sum(sizes_at(middle)) <= n:
            high = middle
        else:
            low = middle + 1
    sizes = sizes_at(low)
    neediest = sorted(range(len(parts)), key=lambda i: (sizes[i] * total - n * parts[i], i))
    for i in neediest[: n - sum(sizes)]:
        sizes[i] += 1
    return sizes


def synapse_count(p, n_from, n_to, times=1):
    """Total synapses that the `random_multi` rule makes. A calmed column makes `times` as many."""
    pairs = n_from * n_to
    if pairs <= 1:
        return 0
    return round(times * (math.log1p(-p) / math.log1p(-1 / pairs)))
