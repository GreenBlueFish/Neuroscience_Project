"""The light and dark colours, for the canvas and for the rest of the window."""

from dataclasses import dataclass

from PySide6.QtGui import QColor, QPalette


@dataclass(frozen=True)
class Theme:
    name: str
    window: str
    panel: str
    canvas: str
    band: str
    rule: str
    ink: str
    faded: str
    wire: str
    excite: str
    inhibit: str
    device: str
    accent: str
    bad: str

    def color(self, name, alpha=255):
        out = QColor(getattr(self, name))
        out.setAlpha(alpha)
        return out

    def palette(self):
        p = QPalette()
        roles = {"Window": "window", "Base": "panel", "AlternateBase": "window", "Button": "window",
                 "ToolTipBase": "panel", "WindowText": "ink", "Text": "ink", "ButtonText": "ink",
                 "ToolTipText": "ink", "Highlight": "accent", "Mid": "rule", "Link": "accent",
                 "PlaceholderText": "faded", "Accent": "accent"}
        for role, name in roles.items():
            p.setColor(getattr(QPalette.ColorRole, role), self.color(name))
        p.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
        for role in ("WindowText", "Text", "ButtonText"):
            p.setColor(QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, role), self.color("faded"))
        return p


# Colours to give to parts and wires, for a light and for a dark canvas. The order is the one
# used when every part gets its own, so neighbours in it are easy to tell apart.
PAINTS = {"blue": ("#2468b4", "#6fb1f5"), "orange": ("#c2600a", "#f0a050"), "green": ("#2f7d32", "#76c679"),
          "purple": ("#7b3fb0", "#c194ee"), "red": ("#c0312f", "#f07f7a"), "teal": ("#0b7f86", "#52c4c9"),
          "pink": ("#b83280", "#f08cc4"), "yellow": ("#8f7500", "#dcc24a")}


def paint(name, theme):
    """A named colour as it looks in a theme, or None for a name that is not known."""
    pair = PAINTS.get(name)
    return QColor(pair[theme.name == "dark"]) if pair else None


LIGHT = Theme("light", "#f6f6f4", "#ffffff", "#ffffff", "#f3f3f0", "#dcdbd5", "#1c1c1a", "#77756e",
              "#8b897f", "#2a6a9e", "#b0452c", "#6a6860", "#1f6fd6", "#c22a2a")
DARK = Theme("dark", "#232322", "#1b1b1a", "#191918", "#222221", "#3c3b38", "#eeede8", "#9b998f",
             "#8d8b82", "#7db8e8", "#ee8f73", "#b9b7ad", "#5b9df0", "#f07070")
