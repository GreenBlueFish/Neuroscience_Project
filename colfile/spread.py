"""A value with a mean and a variance."""

import math


class Spread(dict):
    """A spread from a chip file. It is an ordinary dict with a few extras.

    Wrap one that was read from a file with `Spread(wire["weight"])`.
    """

    @classmethod
    def from_sd(cls, mean, sd, **others):
        if sd < 0:
            raise ValueError("a standard deviation cannot be negative")
        return cls(dist="gaussian", mean=mean, variance=sd * sd, **others)

    @property
    def sd(self):
        return math.sqrt(self["variance"])

    def reset_to_data(self):
        """A new spread with the published mean and variance. The range stays."""
        if "data" not in self:
            raise ValueError("this spread has no published data to go back to")
        return Spread(self, mean=self["data"]["mean"], variance=self["data"]["variance"])


def chance_in_range(mean, variance, low=None, high=None):
    """The chance that one draw lands between low and high."""
    if variance == 0:
        return float((low is None or mean >= low) and (high is None or mean <= high))
    scale = math.sqrt(variance) * math.sqrt(2)
    a = -math.inf if low is None else (low - mean) / scale
    b = math.inf if high is None else (high - mean) / scale
    if a > 0:           # both ends above the mean: mirror, so small chances stay accurate
        a, b = -b, -a
    return max(0.0, (math.erfc(-b) - math.erfc(-a)) / 2)
