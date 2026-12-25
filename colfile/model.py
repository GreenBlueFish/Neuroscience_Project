"""Pydantic data classes for the chip file format (task 2, round-2 fixes).

Strict typing: numbers are ``StrictInt``/``StrictFloat`` so ``"4"`` and ``True``
are not accepted where a number is expected, and a JSON ``4`` stays ``int`` while
``4.0``/``1.5`` stay ``float`` (requirement 2.6). Every checked object forbids
unknown fields so task 4 can report them (E03), and assignment is validated so
``chip.n = "500"`` is rejected. ``ext`` is kept verbatim and never validated.

Field aliases are strict: a file must use ``"from"`` and ``"self"`` (never the
Python-safe ``from_``/``self_``), so ``populate_by_name`` is off.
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
    field_validator,
    model_serializer,
)

# A real number: a strict int or a strict float, never a bool or a string.
# Int is listed first so a JSON ``4`` stays an ``int``.
Number = Union[StrictInt, StrictFloat]


class _Base(BaseModel):
    """Strict parsing, no unknown fields, validate on assignment, alias-only."""

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        validate_assignment=True,
        protected_namespaces=(),
    )


class _LooseBase(BaseModel):
    """Like `_Base` but keeps unknown fields (for `plugin:` models only)."""

    model_config = ConfigDict(
        strict=True,
        extra="allow",
        validate_assignment=True,
        protected_namespaces=(),
    )


class SpreadData(_Base):
    """The published values kept for **Reset to data** (4.2). Both needed."""

    mean: Number
    variance: Number


class Spread(_Base):
    """A Gaussian spread for a number field (format 1 allows only `gaussian`)."""

    dist: Literal["gaussian"] = "gaussian"
    mean: Number
    variance: Number
    min: Optional[Number] = None
    max: Optional[Number] = None
    source: Optional[StrictStr] = None
    data: Optional[SpreadData] = None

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
        data: Optional[Union[SpreadData, dict[str, Any]]] = None,
    ) -> "Spread":
        """Build a spread from a standard deviation (4.3).

        Only arguments the caller actually passed are set, so saving the result
        writes no stray nulls and `model_fields_set` stays minimal.
        """
        fields: dict[str, Any] = {"mean": mean, "variance": sd * sd}
        if min is not None:
            fields["min"] = min
        if max is not None:
            fields["max"] = max
        if source is not None:
            fields["source"] = source
        if data is not None:
            fields["data"] = data
        return cls(**fields)

    def reset_to_data(self) -> "Spread":
        """Return a new spread with the published mean/variance, keeping the range.

        Leaves this spread unchanged. Raises if there is no ``data`` (4.2).
        """
        if self.data is None:
            raise ValueError("this value has no `data` to reset to")
        return self.model_copy(
            update={"mean": self.data.mean, "variance": self.data.variance}
        )

    @model_serializer
    def _serialize(self) -> dict[str, Any]:
        """Always include `dist`; write only set, non-null fields (no nulls).

        Used both for the top-level save tree and for nested spreads, so a
        spread anywhere in the file keeps `dist` and never emits a null.
        """
        out: dict[str, Any] = {"dist": self.dist}
        for name in ("mean", "variance", "min", "max", "source", "data"):
            if name in self.model_fields_set:
                value = getattr(self, name)
                if value is None:
                    continue
                if name == "data" and isinstance(value, SpreadData):
                    out[name] = value.model_dump()
                else:
                    out[name] = value
        return out

    def dump(self) -> dict[str, Any]:
        """Serialise for saving: always include `dist`, never write a null."""
        return self._serialize()


# A number field is either a plain number or a spread (4.1).
NumberOrSpread = Union[Number, Spread]
OptNumberOrSpread = Optional[NumberOrSpread]


# ---------------------------------------------------------------------------
# Neuron models: typed settings for lif and izhikevich, loose for plugin.
# ---------------------------------------------------------------------------

class LifModel(_Base):
    name: Literal["lif"]
    C: OptNumberOrSpread = None
    tau_m: OptNumberOrSpread = None
    E_leak: OptNumberOrSpread = None
    threshold: OptNumberOrSpread = None
    reset: OptNumberOrSpread = None
    refractory: OptNumberOrSpread = None


class IzhikevichModel(_Base):
    name: Literal["izhikevich"]
    C: OptNumberOrSpread = None
    k: OptNumberOrSpread = None
    v_rest: OptNumberOrSpread = None
    v_threshold: OptNumberOrSpread = None
    a: OptNumberOrSpread = None
    b: OptNumberOrSpread = None
    c: OptNumberOrSpread = None
    d: OptNumberOrSpread = None
    v_peak: OptNumberOrSpread = None


class PluginModel(_LooseBase):
    """A plugin model (`plugin:<name>`): settings kept, checked by the plugin."""

    name: StrictStr


def _parse_neuron_model(value: Any) -> Any:
    """Pick the right neuron-model class from `name` (plugin stays loose)."""
    if isinstance(value, (LifModel, IzhikevichModel, PluginModel)):
        return value
    if not isinstance(value, dict):
        return value  # let pydantic raise a clear type error
    name = value.get("name")
    if name == "lif":
        return LifModel.model_validate(value)
    if name == "izhikevich":
        return IzhikevichModel.model_validate(value)
    if isinstance(name, str) and name.startswith("plugin:"):
        return PluginModel.model_validate(value)
    # Unknown name: validate loosely now; task 4 reports E09 on the name.
    return PluginModel.model_validate(value)


NeuronModel = Union[LifModel, IzhikevichModel, PluginModel]


class Dendrite(_Base):
    length: OptNumberOrSpread = None
    diameter: OptNumberOrSpread = None
    membrane_resistance: OptNumberOrSpread = None
    inner_resistance: OptNumberOrSpread = None
    membrane_capacitance: OptNumberOrSpread = None
    rest: OptNumberOrSpread = None
    coupling: Union[Literal["auto"], Number, Spread, None] = None


class Population(_Base):
    id: StrictStr
    kind: StrictStr
    layer: StrictStr
    share: Optional[Number] = None
    cells: Optional[StrictInt] = None
    model: Optional[NeuronModel] = None
    solver: Optional[StrictStr] = None
    parts: Optional[StrictInt] = None
    dendrite: Optional[Dendrite] = None
    start_voltage: OptNumberOrSpread = None
    sub: Optional[dict[str, Any]] = None

    @field_validator("model", mode="before")
    @classmethod
    def _dispatch_model(cls, value: Any) -> Any:
        if value is None:
            return None
        return _parse_neuron_model(value)


class Wire(_Base):
    id: StrictStr
    # `from` is a Python keyword; store as `from_`, but a file must say "from".
    from_: StrictStr = Field(alias="from")
    to: StrictStr
    cells: Optional[StrictStr] = None
    p: Optional[Number] = None
    count: Optional[StrictInt] = None
    weight: OptNumberOrSpread = None
    delay: OptNumberOrSpread = None
    synapse: Union[StrictStr, dict[str, Any], None] = None
    site: Union[StrictStr, dict[str, Any], None] = None
    short_term: Union[StrictStr, dict[str, Any], None] = None
    learning: Union[StrictStr, dict[str, Any], None] = None
    self_: Optional[StrictBool] = Field(default=None, alias="self")
    p_scale: Optional[Number] = None
    chips: Any = None  # reserved: any JSON value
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


# ---------------------------------------------------------------------------
# Devices: typed settings per kind. Unknown settings are rejected.
# ---------------------------------------------------------------------------

class Background(_Base):
    id: StrictStr
    kind: Literal["background"]
    rate: OptNumberOrSpread = None
    inputs: Optional[StrictInt] = None


class Stimulator(_Base):
    id: StrictStr
    kind: Literal["stimulator"]
    pattern: Optional[Literal["pulse", "current", "spikes"]] = None
    start: OptNumberOrSpread = None
    length: OptNumberOrSpread = None
    size: OptNumberOrSpread = None


class Recorder(_Base):
    id: StrictStr
    kind: Literal["recorder"]
    on: Optional[list[StrictStr]] = None
    what: Optional[Literal["spikes", "rate"]] = None


class Probe(_Base):
    id: StrictStr
    kind: Literal["probe"]
    on: Optional[StrictStr] = None
    cell: Optional[StrictInt] = None


Device = Annotated[
    Union[Background, Stimulator, Recorder, Probe],
    Field(discriminator="kind"),
]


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
