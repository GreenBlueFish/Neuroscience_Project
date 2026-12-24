"""Pydantic data classes for the chip file format (task 2).

Strict typing: numbers are ``StrictInt``/``StrictFloat`` so ``"4"`` and ``True``
are not accepted where a number is expected, and a JSON ``4`` stays ``int`` while
``4.0``/``1.5`` stay ``float`` (requirement 2.6). Every checked object forbids
unknown fields so task 4 can report them (E03). ``ext`` is kept verbatim and is
never validated.

Only the surface needed to load ``pair`` is fleshed out here; later tasks extend
checking and behaviour. Fields that later tasks use (``layers``, ``sub``,
reserved lists) are accepted now so no file has to change.
"""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
)

# A real number: a strict int or a strict float, never a bool or a string.
# Int is listed first so a JSON ``4`` stays an ``int``.
Number = Union[StrictInt, StrictFloat]


class _Base(BaseModel):
    """Shared config: strict parsing and no unknown fields on checked objects."""

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        populate_by_name=True,
    )


class Spread(_Base):
    """A Gaussian spread for a number field (format 1 allows only `gaussian`)."""

    dist: Literal["gaussian"] = "gaussian"
    mean: Number
    variance: Number
    min: Optional[Number] = None
    max: Optional[Number] = None
    source: Optional[StrictStr] = None
    data: Optional[dict[str, Any]] = None

    @property
    def sd(self) -> float:
        """Standard deviation, the square root of the variance (4.3)."""
        return math.sqrt(self.variance)

    @classmethod
    def from_sd(
        cls,
        mean: Number,
        sd: float,
        *,
        min: Optional[Number] = None,
        max: Optional[Number] = None,
        source: Optional[str] = None,
        data: Optional[dict[str, Any]] = None,
    ) -> "Spread":
        """Build a spread from a standard deviation (4.3)."""
        return cls(
            mean=mean,
            variance=sd * sd,
            min=min,
            max=max,
            source=source,
            data=data,
        )

    def reset_to_data(self) -> "Spread":
        """Return a new spread with the published mean/variance, keeping the range.

        Leaves this spread unchanged. Raises if there is no ``data`` (4.2).
        """
        if not self.data:
            raise ValueError("this value has no `data` to reset to")
        return self.model_copy(
            update={
                "mean": self.data["mean"],
                "variance": self.data["variance"],
            }
        )


# A number field is either a plain number or a spread (4.1).
NumberOrSpread = Union[Number, Spread]


class NeuronModel(_Base):
    """A neuron model: name plus its settings.

    Settings are stored loosely at task 2 (checked in task 4). ``name`` may be
    ``lif``, ``izhikevich`` or ``plugin:<name>``.
    """

    model_config = ConfigDict(strict=True, extra="allow", populate_by_name=True)

    name: StrictStr


class Dendrite(_Base):
    length: Optional[NumberOrSpread] = None
    diameter: Optional[NumberOrSpread] = None
    membrane_resistance: Optional[NumberOrSpread] = None
    inner_resistance: Optional[NumberOrSpread] = None
    membrane_capacitance: Optional[NumberOrSpread] = None
    rest: Optional[NumberOrSpread] = None
    coupling: Union[Literal["auto"], Number, None] = None


class Population(_Base):
    id: StrictStr
    kind: StrictStr
    layer: StrictStr
    share: Optional[Number] = None
    cells: Optional[StrictInt] = None
    model: Union[NeuronModel, None] = None
    solver: Optional[StrictStr] = None
    parts: Optional[StrictInt] = None
    dendrite: Optional[Dendrite] = None
    start_voltage: Optional[NumberOrSpread] = None
    sub: Optional[dict[str, Any]] = None


class Wire(_Base):
    id: StrictStr
    # `from` is a Python keyword, so store it as `from_` aliased to "from".
    from_: StrictStr = Field(alias="from")
    to: StrictStr
    cells: Optional[StrictStr] = None
    p: Optional[Number] = None
    count: Optional[StrictInt] = None
    weight: Optional[NumberOrSpread] = None
    delay: Optional[NumberOrSpread] = None
    synapse: Optional[dict[str, Any]] = None
    site: Union[StrictStr, dict[str, Any], None] = None
    short_term: Union[StrictStr, dict[str, Any], None] = None
    learning: Union[StrictStr, dict[str, Any], None] = None
    self_: Optional[StrictBool] = Field(default=None, alias="self")
    p_scale: Optional[Number] = None
    chips: Optional[list[Any]] = None  # reserved
    sub: Optional[list[dict[str, Any]]] = None


class Landing(_Base):
    on: StrictStr
    site: Union[StrictStr, dict[str, Any], None] = None
    p: Optional[Number] = None
    sub: Optional[list[dict[str, Any]]] = None


class Pin(_Base):
    id: StrictStr
    label: Optional[StrictStr] = None
    dir: Literal["in", "out"]
    lands: Optional[list[Landing]] = None
    from_: Optional[StrictStr] = Field(default=None, alias="from")


class Device(_Base):
    model_config = ConfigDict(strict=True, extra="allow", populate_by_name=True)

    id: StrictStr
    kind: StrictStr


class Sublayer(_Base):
    id: StrictStr
    label: Optional[StrictStr] = None
    share: Number


class Layer(_Base):
    id: StrictStr
    label: Optional[StrictStr] = None
    mode: Literal["together", "apart"] = "together"
    sublayers: Optional[list[Sublayer]] = None


class ChipRef(_Base):
    """An inner chip placed inside this one."""

    id: StrictStr
    use: StrictStr
    n: Optional[StrictInt] = None
    array: Optional[list[StrictInt]] = None  # reserved
    overrides: Optional[list[dict[str, Any]]] = None


class Run(_Base):
    step: Optional[Number] = None
    seed: Optional[StrictInt] = None
    length: Optional[Number] = None


class Chip(_Base):
    """A chip file: one JSON object. Top-level fields in document order."""

    format: StrictInt
    name: StrictStr
    label: Optional[StrictStr] = None
    notes: Optional[StrictStr] = None
    n: Optional[StrictInt] = None
    defaults: Optional[dict[str, Any]] = None
    layers: Optional[list[Layer]] = None
    populations: Optional[list[Population]] = None
    devices: Optional[list[Device]] = None
    chips: Optional[list[ChipRef]] = None
    wires: Optional[list[Wire]] = None
    pins: Optional[list[Pin]] = None
    run: Optional[Run] = None
    references: Optional[dict[str, StrictStr]] = None
    sources: Optional[list[Any]] = None    # reserved
    readouts: Optional[list[Any]] = None   # reserved
    tasks: Optional[list[Any]] = None      # reserved
    ext: Optional[dict[str, Any]] = None   # kept verbatim, never validated


# ---------------------------------------------------------------------------
# Built-in defaults (precedence step 1). One table, easy to change. Flattening
# (task 9) fills these in; they are never written into a saved chip file.
# Capacitance in pF, times in ms, voltages in mV.
# ---------------------------------------------------------------------------

BUILTIN_DEFAULTS: dict[str, dict[str, Any]] = {
    "lif": {
        "C": 250,
        "tau_m": 10,
        "E_leak": -65,
        "threshold": -50,
        "reset": -65,
        "refractory": 2,
    },
    "izhikevich": {
        "C": 100,
        "k": 0.7,
        "v_rest": -60,
        "v_threshold": -40,
        "a": 0.03,
        "b": -2,
        "c": -50,
        "d": 100,
        "v_peak": 35,
    },
    "dendrite": {
        "length": 500,
        "diameter": 2,
        "membrane_resistance": 12500,
        "inner_resistance": 50,
        "membrane_capacitance": 0.8,
        "coupling": "auto",
        # `rest` defaults to the cell's own resting voltage, filled at flatten.
    },
}


def resting_voltage_key(model_name: str) -> str:
    """Which model setting is the resting voltage, by model name."""
    return "v_rest" if model_name == "izhikevich" else "E_leak"
