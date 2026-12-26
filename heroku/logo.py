import os
import shutil
import sys
from pathlib import Path


LAFIX_ART = (
    Path(__file__).resolve().parents[1] / "assets" / "banner.txt"
).read_text(encoding="utf-8").splitlines()


def _supports_truecolor() -> bool:
    if os.environ.get("NO_COLOR"):
        return False

    term = os.environ.get("COLORTERM", "").lower()
    if term in {"truecolor", "24bit"}:
        return True

    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


def _terminal_width() -> int:
    return shutil.get_terminal_size((100, 20)).columns


def _center_fit_plain(line: str) -> str:
    width = max(_terminal_width() - 1, 1)
    if len(line) <= width:
        return line.center(width).rstrip()

    if width <= 3:
        return line[:width]

    return line[: width - 3] + "..."


def _interpolate(start: tuple[int, int, int], end: tuple[int, int, int], ratio: float):
    return tuple(
        int(start[channel] + (end[channel] - start[channel]) * ratio)
        for channel in range(3)
    )


def _paint(text: str, rgb: tuple[int, int, int], enabled: bool) -> str:
    if not enabled:
        return text

    r, g, b = rgb
    return f"\033[38;2;{r};{g};{b}m{text}\033[0m"


COMPACT_ART = """▄▄▌   ▄▄▄· ·▄▄▄▪  ▐▄• ▄
██•  ▐█ ▀█ ▐▄▄·██  █▌█▌▪
██▪  ▄█▀▀█ ██▪ ▐█· ·██·
▐█▌▐▌▐█ ▪▐▌██▌.▐█▌▪▐█·█▌
.▀▀▀  ▀  ▀ ▀▀▀ ▀▀▀•▀▀ ▀▀""".splitlines()


def _render_art(lines: list[str], enabled: bool) -> str:
    available = _terminal_width()
    if max(map(len, lines)) >= available:
        lines = COMPACT_ART
    if max(map(len, lines)) >= available:
        lines = ["✦  lafix  ✦"] if available >= 12 else ["lafix"[:max(1, available - 1)]]
    width = max(map(len, lines))
    margin = " " * max(0, (available - width) // 2)
    rendered = []
    for y, line in enumerate(lines):
        row = []
        for x, char in enumerate(line):
            if char == " ":
                row.append(char)
                continue
            # Light falls across the letter faces, leaving a darker extruded edge.
            t = .75 * x / max(width - 1, 1) + .25 * y / max(len(lines) - 1, 1)
            if char in "╔╗╚╝║═":
                color = _interpolate((91, 61, 173), (184, 100, 213), t)
            else:
                color = _interpolate((142, 159, 255), (243, 168, 255), t)
                color = _interpolate(color, (253, 243, 255), max(0, 1 - abs(t - .48) * 4))
            row.append(_paint(char, color, enabled))
        rendered.append(margin + "".join(row))
    return "\n".join(rendered)


def _render_info(lines: list[str], enabled: bool) -> str:
    start = (239, 217, 255)
    end = (174, 139, 255)
    rendered = []

    for line in lines:
        line = _center_fit_plain(line)
        if not enabled:
            rendered.append(line)
            continue

        pieces = []
        for index, char in enumerate(line):
            ratio = index / max(len(line) - 1, 1)
            pieces.append(_paint(char, _interpolate(start, end, ratio), True))

        rendered.append("".join(pieces))

    return "\n".join(rendered)


def build_startup_logo(build: str, version: str, update: str) -> str:
    enabled = _supports_truecolor()
    info = [f"{version}  ·  @zewilar"] if _terminal_width() >= 20 else [version, "@zewilar"]
    if _terminal_width() >= 36:
        info = [f"───  {version}   ✦   @zewilar  ───"]
    return (
        "\n"
        + _render_art(LAFIX_ART, enabled)
        + "\n\n"
        + _render_info(info, enabled)
        + "\n\n"
    )
