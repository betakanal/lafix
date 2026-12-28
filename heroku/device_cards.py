"""On-device Telegram cards. Only bundled assets and local OS counters are used."""

import html as html_lib
import io
import os
import platform
import re
import time
from functools import lru_cache
from pathlib import Path

import psutil
from PIL import Image, ImageDraw, ImageFont


ASSETS = Path(__file__).resolve().parent.parent / "assets"
W = 1080
# Dark palette and normalized SVG contours from the local login page.
BG = "#1f1f25"
INK = "#e4e1e9"
MUTED = "#c7c5d0"
LILAC = "#c1c5ff"
MINT = "#9fdbcb"
PINK = "#ffd7ef"
LINE = "#46464f"
FIELD = "#16161c"
SELECTED = "#3c4279"
ON_SELECTED = "#e0e0ff"


def dashboard_caption(translator, emoji, version, git_hash):
    """Both info and lafix use the caption owned by the settings module."""
    template = translator.getkey("heroku.modules.settings.ratko") if translator else None
    build = (
        f'<a href="{version.REPO_URL}/commit/{git_hash}">#{git_hash[:7]}</a>'
        if git_hash else "—"
    )
    if not template:
        template = '{} <b>{}.{}.{}</b>\n\n{}  ·  <a href="https://t.me/zewilar">@zewilar</a>'
    return template.format(emoji, *version.__version__, build)


@lru_cache(maxsize=3)
def _contour(name):
    raw = (ASSETS / f"{name}.points").read_text("ascii")
    return tuple(tuple(map(float, p.split(","))) for p in raw.split())


def _decor(image, x, y, size):
    """Place the three login motifs around a common center, with smooth edges."""
    for name, dx, dy, scale, fill in (
        ("stamp", 0, 0, 1, SELECTED),
        ("flower", -.74, .24, .41, "#5e3c53"),
        ("gear", .67, -.24, .26, "#444559"),
    ):
        side = round(size * scale)
        mask = Image.new("L", (side*3, side*3))
        points = [(a * side*.03, b * side*.03) for a, b in _contour(name)]
        ImageDraw.Draw(mask).polygon(points, fill=255)
        mask = mask.resize((side, side), Image.Resampling.LANCZOS)
        left, top = round(x+size*dx-side/2), round(y+size*dy-side/2)
        image.paste(fill, (left, top, left+side, top+side), mask)


def _face(size, weight):
    face = ImageFont.truetype(str(ASSETS / "manrope/Manrope.ttf"), size)
    if hasattr(face, "set_variation_by_axes"):
        _read(lambda: face.set_variation_by_axes([min(weight, 700)]))
    return face


def _logo(image, x, y, side):
    with Image.open(ASSETS / "logo-circle.png") as logo:
        logo = logo.convert("RGBA").resize((side, side), Image.Resampling.LANCZOS)
        image.paste(logo, (x, y), logo)


def _read(fn, default=None):
    try:
        return fn()
    except (OSError, ValueError, IndexError, AttributeError, NotImplementedError, psutil.Error):
        return default


def _host_uptime():
    # Android may restrict /proc/stat and /proc/uptime independently.
    for source in (
        lambda: time.clock_gettime(time.CLOCK_BOOTTIME),
        lambda: float(Path("/proc/uptime").read_text().split()[0]),
        lambda: time.time() - psutil.boot_time(),
    ):
        value = _read(source)
        if value is not None and 0 <= value < float("inf"):
            return value
    return None


def _cpu_ticks():
    before = psutil.cpu_times()._asdict()
    time.sleep(1)
    after = psutil.cpu_times()._asdict()
    # Guest ticks are included in user/nice. Windows interrupt time is in system.
    fields = ("user", "nice", "system", "idle", "iowait", "irq", "softirq", "steal")
    ticks = {k: max(0, after.get(k, 0) - before.get(k, 0)) for k in fields}
    total = sum(ticks.values())
    if total > 0:
        busy = sum(t for k, t in ticks.items() if k not in ("idle", "iowait"))
        return 100 * busy / total


def _cpu_load(meta=None):
    value = _read(_cpu_ticks)
    if value is not None:
        return value
    # A one-minute run queue estimate is not instantaneous utilization.
    # Fall back to the 1-minute load average normalized by core count.
    load = _read(lambda: os.getloadavg())
    cores = _read(psutil.cpu_count) or 1
    if load is not None:
        if meta is not None:
            meta["cpu_average"] = True
        return min(100.0, 100 * load[0] / cores)
    return None


def _gpu_load(root=Path("/sys")):
    """Read driver utilization, never substitute clock speed or memory use."""
    sources = (
        ("kernel/ged/hal/gpu_utilization", "MediaTek"),
        ("class/kgsl/kgsl-3d0/gpu_busy_percentage", "Adreno"),
        ("class/kgsl/kgsl-3d0/gpubusy", "Adreno"),
        ("class/misc/mali0/device/utilization", "Mali"),
        ("class/misc/mali0/device/gpu_utilization", "Mali"),
        ("devices/platform/*.mali/utilization", "Mali"),
        ("devices/platform/*.gpu/utilization", "GPU"),
        ("class/devfreq/*gpu*/load", "GPU"),
        ("class/devfreq/*mali*/load", "Mali"),
        ("class/devfreq/*kgsl*/load", "Adreno"),
        ("devices/platform/*gpu*/gpu_utilization", "GPU"),
        ("class/drm/card[0-9]*/device/gpu_busy_percent", "DRM"),
    )
    for pattern, driver in sources:
        paths = _read(lambda: sorted(root.glob(pattern)), []) if "*" in pattern else [root / pattern]
        for path in paths:
            try:
                raw = path.read_text(encoding="ascii").strip()
                if path.name == "gpubusy":
                    busy, total = map(int, raw.split())
                    if total <= 0:
                        continue
                    value = 100 * busy / total
                elif driver == "MediaTek":
                    value = float(raw.split()[0].rstrip("%"))
                elif path.name == "load":
                    # devfreq reports either "33% @ 800MHz" or a bare "33"
                    value = float(raw.split("%", 1)[0].split()[0])
                else:
                    value = float(raw.rstrip("%"))
                if 0 <= value <= 100:
                    return value, driver
            except (OSError, ValueError, IndexError, OverflowError):
                continue
    return None, None


def _percent(value):
    if value is None:
        return "—"
    if 0 < value < 0.1:
        return "<0.1%"
    return f"{value:.1f}".removesuffix(".0") + "%"


def snapshot(data_root, uptime, modules):
    """Measure the machine hosting the userbot, not the Telegram client."""
    os_name = _read(lambda: platform.freedesktop_os_release().get("NAME", platform.system()), platform.system())
    if os_name.lower() == "arch linux arm":
        os_name = "Arch Linux"
    vm = _read(psutil.virtual_memory)
    meta = {}
    cpu = _cpu_load(meta)
    gpu, driver = _gpu_load()
    disk = _read(lambda: psutil.disk_usage(str(data_root))) if gpu is None else None
    return dict(
        os=os_name, arch=platform.machine() or "—",
        kernel=platform.release().split("-")[0], python=platform.python_version(),
        cpu=cpu, cpu_average=meta.get("cpu_average", False), gpu=gpu, gpu_driver=driver,
        threads=_read(psutil.cpu_count), ram=vm, disk=disk,
        uptime=uptime, modules=modules,
        host_uptime=_host_uptime(),
    )


def _duration(seconds, ru):
    if seconds is None:
        return "—"
    days, rem = divmod(max(0, int(seconds)), 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    d, h, m, s = ("д", "ч", "м", "с") if ru else ("d", "h", "m", "s")
    if days:
        return f"{days}{d} {hours}{h}"
    if hours:
        return f"{hours}{h} {mins}{m}"
    return f"{mins}{m} {rem % 60}{s}"


def _capacity(device):
    if not device:
        return "—"
    used = device.total - device.available if hasattr(device, "available") else device.used
    return f"{used / 2**30:.1f} / {device.total / 2**30:.1f} GiB"


def _gauges(stats, ru):
    """Three resource rings: CPU, memory, then GPU or disk when GPU has no counter."""
    missing = "Нет данных" if ru else "Unavailable"
    threads = stats["threads"]
    detail = (("Потоков  " if ru else "Threads  ") + str(threads)) if threads else missing
    if stats.get("cpu_average"):
        detail = "Нагрузка · 1 мин" if ru else "Load · 1 min"
    gauges = [
        ("Процессор" if ru else "CPU", stats["cpu"], detail),
        ("Память" if ru else "Memory", stats["ram"].percent if stats["ram"] else None,
         _capacity(stats["ram"])),
    ]
    if stats.get("gpu") is not None:
        gauges.append(("GPU", stats["gpu"], stats.get("gpu_driver") or missing))
    else:
        disk = stats.get("disk")
        gauges.append((
            "Диск" if ru else "Disk",
            disk.percent if disk else None,
            _capacity(disk) if disk else missing,
        ))
    return gauges


def _module_count(n, ru):
    if not ru:
        return f"{n} {'module' if n == 1 else 'modules'} loaded"
    mod10, mod100 = n % 10, n % 100
    if mod10 == 1 and mod100 != 11:
        word = "модуль"
    elif 2 <= mod10 <= 4 and not 12 <= mod100 <= 14:
        word = "модуля"
    else:
        word = "модулей"
    return f"{n} {word} загружено"


def _image(name, image):
    # Wide previews get center-cropped on mobile. Extend the panel colors
    # without stretching the artwork or introducing a black frame.
    height = (image.width * 4 + 8) // 9
    if image.height < height:
        top = (height - image.height) // 2
        padded = Image.new("RGB", (image.width, height), image.getpixel((0, 0)))
        padded.paste(image, (0, top))
        padded.paste(image.getpixel((0, image.height-1)),
                     (0, top + image.height, image.width, height))
        image = padded
    out = io.BytesIO()
    image.save(out, "PNG")
    out.seek(0)
    out.name = name + ".png"
    return out


def ping_card(ms, uptime, ru=True):
    """Render one Telegram round trip with a decorative pulse."""
    im = Image.new("RGB", (1120, 464), BG)
    pen = ImageDraw.Draw(im)

    def text(x, y, value, size, color, weight=700, anchor="lm"):
        face = _face(size, weight)
        pen.text((x, y), value, font=face, fill=color, anchor=anchor)

    pen.rectangle((0, 334, 1119, 463), fill=FIELD)
    _logo(im, 67, 47, 70)
    text(155, 80, "lafix   /   Telegram", 36, INK)
    value = f"{ms:.1f}".removesuffix(".0")
    size = min(146, 640 // len(value))
    text(62, 212, value, size, INK, 800)
    unit_x = 62 + pen.textlength(value, font=_face(size, 700)) + 22
    text(unit_x, 239, "мс" if ru else "ms", 46, LILAC)
    _decor(im, 863, 167, 288)
    path = [(777, 168), (811, 168), (829, 147), (845, 191), (866, 110),
            (889, 216), (907, 168), (947, 168)]
    pen.line(path, MINT, width=9, joint="curve")
    pen.ellipse((939, 160, 955, 176), fill=MINT)
    text(70, 394, "Время работы" if ru else "Uptime", 34, MUTED)
    text(1050, 394, uptime, min(40, 900 // max(1, len(uptime))), INK, anchor="rm")
    return _image("lafix-ping", im)


def render(stats, ru=True, split=False, *, bot=False, info=False, update=False, help_mode=False):
    """Compose the same three panels as a dashboard or standalone images."""
    font = lru_cache(maxsize=48)(_face)

    def label(x, y, text, size, color=INK, weight=600, anchor="lm", limit=0):
        text = str(text)
        face = font(size, weight)
        if limit and draw.textlength(text, font=face) > limit:
            while text and draw.textlength(text + "…", font=face) > limit:
                text = text[:-1]
            text += "…"
        draw.text((x, y), text, fill=color, font=face, anchor=anchor)

    def panel(height, color):
        im = Image.new("RGB", (W, height), color)
        pen = ImageDraw.Draw(im)
        return im, pen

    hero, draw = panel(266, BG)
    _decor(hero, 843, 133, 238)
    _logo(hero, 47, 57, 152)
    if not update and not help_mode and not (info or bot):
        label(843, 132, stats["arch"], 29, ON_SELECTED, 600, "mm", 178)
    elif not update and not help_mode:
        from .version import __version__
        release = stats.get("version") or ".".join(map(str, __version__))
        label(843, 132, f"v{release}", 34, ON_SELECTED, 600, "mm", 166)
    if update:
        if stats["current"] == stats["upcoming"]:
            draw.line([(795, 131), (830, 166), (893, 99)], ON_SELECTED, 16, joint="curve")
        else:
            draw.line([(843, 79), (843, 155)], ON_SELECTED, 14)
            draw.line([(801, 117), (843, 159), (885, 117)], ON_SELECTED, 14, joint="curve")
            draw.rounded_rectangle((792, 181, 894, 193), 6, fill=ON_SELECTED)
        label(237, 76, "lafix", 64, weight=700)
        label(240, 150, "Обновление" if ru else "Update", 43, INK, 750)
        label(240, 209, stats["branch"], 29, MINT, limit=345)
        return [_image("lafix-update", hero)]
    if help_mode:
        for idx, y in enumerate((84, 118, 152)):
            draw.rounded_rectangle((785 + idx*6, y, 899 + idx*6, y+23), 7, fill=ON_SELECTED)
            draw.ellipse((795 + idx*6, y+7, 805 + idx*6, y+17), fill=SELECTED)
        label(237, 76, "lafix", 64, weight=700)
        label(240, 150, "Помощь" if ru else "Help", 43, INK, 750)
        label(240, 209, _module_count(stats["modules"], ru), 29, MINT, limit=345)
        return [_image("lafix-help", hero)]
    if bot:
        label(236, 80, "lafix", 72, weight=700)
        label(240, 157, "Юзербот" if ru else "Userbot", 36, LILAC)
        label(240, 209, "@zewilar", 28, MUTED)
        panels = [hero]
        for color, metrics in (
            (FIELD, (
                ("Время работы" if ru else "Uptime", _duration(stats["uptime"], ru)),
                ("Модули" if ru else "Modules", stats["modules"]),
                ("Команды" if ru else "Commands", stats["commands"]),
            )),
            (BG, (
                ("Префикс" if ru else "Prefix", stats["prefix"]),
                ("Сборка" if ru else "Build", stats["build"]),
                ("Ветка" if ru else "Branch", stats["branch"]),
            )),
        ):
            strip, draw = panel(194, color)
            for i, (title, value) in enumerate(metrics):
                x = 180 + 360*i
                if i:
                    draw.line((x-180, 40, x-180, 154), LINE, 2)
                label(x, 59, title, 29, MUTED, 600, "mm")
                label(x, 123, value, 41, (MINT, LILAC, PINK)[i], 700, "mm", 314)
            panels.append(strip)
        return _compose(panels, split, ("lafix", "activity", "build"), "lafix")
    label(236, 86, "lafix" if info else ("Устройство" if ru else "Device"),
          83 if info else 57, weight=700)
    if info:
        label(240, 166, "Информация" if ru else "Information", 38, INK, weight=600)
        label(241, 215, "@zewilar", 27, MUTED)
        strip, draw = panel(164, FIELD)
        metrics = (
            ("Отклик" if ru else "Latency", stats["ping"], MINT),
            ("Время работы" if ru else "Uptime", _duration(stats["uptime"], ru), LILAC),
            ("Модули" if ru else "Modules", stats["modules"], PINK),
        )
        for i, (title, value, color) in enumerate(metrics):
            x = 180 + i * 360
            if i:
                draw.line((x-180, 38, x-180, 126), LINE, width=2)
            label(x, 49, title, 29, MUTED, anchor="mm")
            label(x, 105, value, 44, color, 800, "mm", 332)
        image = Image.new("RGB", (W, hero.height + strip.height), BG)
        image.paste(hero, (0, 0))
        image.paste(strip, (0, hero.height))
        return [_image("lafix-info", image)]
    label(240, 167, stats["os"], 37, INK, limit=370)
    label(241, 213, ("Ядро " if ru else "Kernel ") + stats["kernel"], 27, MUTED, limit=375)

    resources, draw = panel(414, FIELD)
    _decor(resources, 808, 55, 60)
    label(48, 59, "Ресурсы" if ru else "Resources", 40, weight=700)
    label(W-48, 59, "Сейчас" if ru else "Now", 27, MUTED, anchor="rm")
    colors = [LILAC, MINT, PINK]
    for i, (title, pct, detail) in enumerate(_gauges(stats, ru)):
        x = 188 + i*352
        color = colors[i]
        ring = (x-101, 114, x+101, 316)
        draw.arc(ring, 145, 395, LINE, width=17)
        if pct is not None and pct > 0:
            draw.arc(ring, 145, 145+2.5*min(pct, 100), color, width=17)
        value = _percent(pct)
        label(x, 211, value, 41 if len(value) >= 5 else 46, color, 800, "mm")
        label(x, 307, title, 32, anchor="mm")
        label(x, 357, detail, 25, MUTED, 520, "mm", 320)

    runtime, draw = panel(306, BG)
    _decor(runtime, 947, 57, 78)
    label(48, 56, "Система" if ru else "System", 40, weight=700)
    titles = ("Время работы", "Потоки CPU", "Архитектура") if ru else ("Uptime", "CPU threads", "Architecture")
    values = (_duration(stats["host_uptime"], ru), stats["threads"] or "—", stats["arch"])
    for i, (title, value) in enumerate(zip(titles, values)):
        x = 48 + i*350
        label(x, 122, title, 27, MUTED, 550)
        label(x, 175, value, 42, INK, 700, limit=292)
    draw.line((48, 222, W-48, 222), LINE, 2)
    label(48, 260, stats["os"], 26, LILAC, limit=540)
    label(W-48, 260, "Python  "+stats["python"], 26, LILAC, anchor="rm")
    return _compose([hero, resources, runtime], split, ("device", "resources", "runtime"), "info")


def _compose(panels, split, names, filename):
    if split:
        return [_image(name, im) for name, im in zip(names, panels)]
    canvas = Image.new("RGB", (W, sum(im.height for im in panels)), BG)
    y = 0
    for im in panels:
        canvas.paste(im, (0, y))
        y += im.height
    return [_image(filename, canvas)]


def device_cards(data_root, uptime, modules, ru, split):
    return render(snapshot(data_root, uptime, modules), ru, split)


def _plain(value) -> str:
    text = re.sub(r"<[^>]+>", "", str(value if value is not None else ""))
    return html_lib.unescape(text).strip() or "—"


def system_card(data, ru=True):
    """Dark system-info banner with the full 8info summary."""
    font = lru_cache(maxsize=48)(_face)

    inner_h = 624
    im = Image.new("RGB", (W, inner_h), BG)
    draw = ImageDraw.Draw(im)

    def label(x, y, text, size, color=INK, weight=600, anchor="lm", limit=0):
        text = str(text)
        face = font(size, weight)
        if limit and draw.textlength(text, font=face) > limit:
            while text and draw.textlength(text + "…", font=face) > limit:
                text = text[:-1]
            text += "…"
        draw.text((x, y), text, fill=color, font=face, anchor=anchor)

    def value(x, y, text, limit):
        text = str(text)
        for size in range(25, 14, -1):
            face = font(size, 760)
            if draw.textlength(text, font=face) <= limit:
                draw.text((x, y), text, fill=INK, font=face, anchor="lm")
                return
        label(x, y, text, 15, INK, 760, "lm", limit)

    _decor(im, 891, 91, 164)
    _logo(im, 40, 30, 124)
    label(190, 68, "lafix", 58, weight=700)
    label(192, 121, "данные о системе" if ru else "system info", 31, INK, 750)
    label(192, 155, "@zewilar", 21, MUTED, 600)
    label(891, 91, "v" + _plain(data.get("version", "—")).lstrip("v"), 24, ON_SELECTED, 600, "mm", 115)

    cpu = _plain(data.get("cpu_usage", "—"))
    try:
        float(cpu.rstrip("%"))
        cpu = cpu.rstrip("%") + "%"
    except ValueError:
        pass
    swap = _plain(data.get("swap_usage", "—"))
    if swap.lower().startswith("swap is not configured"):
        swap = "не настроен" if ru else "not configured"
    arch = _plain(data.get("arch", ""))
    arch = "" if arch == "—" else arch.upper()
    os_title = ("ОС" if ru else "OS") + (f" · {arch}" if arch else "")
    cards = [
        ("Владелец" if ru else "Owner", _plain(data.get("me", "—"))),
        ("Версия" if ru else "Version", _plain(data.get("version", "—"))),
        ("Префикс" if ru else "Prefix", _plain(data.get("prefix", "—"))),
        ("Время работы" if ru else "Uptime", _plain(data.get("uptime", "—"))),
        (os_title, _plain(data.get("os", "—"))),
        ("Ядро" if ru else "Kernel", _plain(data.get("kernel", "—"))),
        ("Python", _plain(data.get("python_ver", "—"))),
        ("HerokuTL", _plain(data.get("htl_ver", "—"))),
        ("CPU", cpu),
        ("RAM", _plain(data.get("ram_usage", "—"))),
        ("Своп" if ru else "Swap", swap),
        ("Модули" if ru else "Modules", _plain(data.get("modules", "—"))),
        ("Платформа" if ru else "Platform", _plain(data.get("platform", "—"))),
        ("Ветка" if ru else "Branch", _plain(data.get("branch", "—"))),
        ("Сборка" if ru else "Build", _plain(data.get("build", "—"))),
        ("Обновление" if ru else "Update", _plain(data.get("upd", "—"))),
    ]
    margin, gap, card_w, card_h = 34, 12, 244, 94
    for index, (title, text) in enumerate(cards):
        col, row = index % 4, index // 4
        x, y = margin + col*(card_w+gap), 182 + row*(card_h+gap)
        draw.rounded_rectangle((x, y, x+card_w, y+card_h), 22, fill=FIELD)
        label(x+18, y+25, title, 18, LILAC, 600, limit=card_w-36)
        value(x+18, y+62, text, card_w-36)

    return _image("lafix-system", im)
