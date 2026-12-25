"""How problems are reported."""

from dataclasses import dataclass
from difflib import get_close_matches


@dataclass(frozen=True)
class Problem:
    code: str       # E01 to E28, listed in docs/stage-1.md
    file: str
    path: str       # the item, such as wires/w1/to
    message: str
    fix: str = ""

    def __str__(self):
        lines = [f"{self.code}  {self.file}  {self.path}".rstrip(), self.message, self.fix]
        return "\n     ".join(line for line in lines if line)


class ChipError(ValueError):
    """A file could not be used. `problems` holds every reason."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("\n".join(map(str, self.problems)))


def did_you_mean(name, known):
    near = get_close_matches(name, [k for k in known if isinstance(k, str)], n=1)
    return f'Did you mean "{near[0]}"?' if near else ""
