"""On-device Telegram cards. Only bundled assets and local OS counters are used."""

import html as html_lib
import io
import math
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
BG = "#100e19"
INK = "#f5efff"
MUTED = "#c3bad8"
LILAC = "#d2b6ff"


def _read(fn, default=None):
    try:
        return fn()
    except (OSError, ValueError, AttributeError, NotImplementedError, psutil.Error):
        return default


def _cpu_load():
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
    # Proot and some ARM kernels expose frozen /proc/stat ticks.
    # Fall back to the 1-minute load average normalized by core count.
    load = _read(os.getloadavg)
    cores = _read(psutil.cpu_count) or 1
    if load is not None:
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
    cpu = _read(_cpu_load)
    gpu, driver = _gpu_load()
    disk = _read(lambda: psutil.disk_usage(str(data_root))) if gpu is None else None
    return dict(
        os=os_name, arch=platform.machine() or "—",
        kernel=platform.release().split("-")[0], python=platform.python_version(),
        cpu=cpu, gpu=gpu, gpu_driver=driver,
        threads=_read(psutil.cpu_count), ram=vm, disk=disk,
        uptime=uptime, modules=modules,
        host_uptime=_read(lambda: time.time() - psutil.boot_time()),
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
    gauges = [
        ("Процессор" if ru else "CPU", stats["cpu"],
         (("Потоков  " if ru else "Threads  ") + str(threads)) if threads else missing),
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
        face = ImageFont.truetype(str(ASSETS / "manrope/Manrope.ttf"), size)
        if hasattr(face, "set_variation_by_axes"):
            _read(lambda: face.set_variation_by_axes([weight]))
        pen.text((x, y), value, font=face, fill=color, anchor=anchor)

    pen.rounded_rectangle((20, 20, 1100, 324), 52, fill="#39265c")
    pen.rounded_rectangle((20, 344, 1100, 444), 46, fill="#252035")
    text(70, 88, "lafix   /   Telegram", 36, "#e5d5ff")
    value = f"{ms:.1f}".removesuffix(".0")
    size = min(146, 640 // len(value))
    text(62, 212, value, size, INK, 800)
    text(595, 239, "мс" if ru else "ms", 46, LILAC, anchor="rm")
    mint = "#97e7d6"
    for radius in (72, 110, 144):
        pen.ellipse((859-radius, 172-radius, 859+radius, 172+radius),
                    outline="#604583", width=2)
    path = [(645, 176), (752, 176), (785, 138), (824, 222), (868, 80),
            (910, 257), (945, 176), (1034, 176)]
    pen.line(path, mint, width=10, joint="curve")
    pen.ellipse((1021, 163, 1047, 189), fill=mint)
    text(70, 394, "Время работы" if ru else "Uptime", 34, MUTED)
    text(1050, 394, uptime, min(40, 900 // max(1, len(uptime))), INK, anchor="rm")
    return _image("lafix-ping", im)


def render(stats, ru=True, split=False, *, info=False, update=False, help_mode=False):
    """Compose the same three panels as a dashboard or standalone images."""
    @lru_cache(maxsize=32)
    def font(size, weight):
        face = ImageFont.truetype(str(ASSETS / "manrope/Manrope.ttf"), size)
        if hasattr(face, "set_variation_by_axes"):
            _read(lambda: face.set_variation_by_axes([weight]))
        return face

    def label(x, y, text, size, color=INK, weight=650, anchor="lm", limit=0):
        text = str(text)
        face = font(size, weight)
        if limit and draw.textlength(text, font=face) > limit:
            while text and draw.textlength(text + "…", font=face) > limit:
                text = text[:-1]
            text += "…"
        draw.text((x, y), text, fill=color, font=face, anchor=anchor)

    def panel(height, color):
        im = Image.new("RGB", (W, height), BG)
        pen = ImageDraw.Draw(im)
        pen.rounded_rectangle((0, 0, W-1, height-1), 50, fill=color)
        return im, pen

    def sparkle(x, y, r, color):
        points = []
        for i in range(96):
            t = math.tau*i/96
            points.append((x+r*math.cos(t)**3, y+r*math.sin(t)**3))
        draw.polygon(points, fill=color)

    hero, draw = panel(266, "#39265c")
    for i in range(16):
        points = [(x, 132 + (i-7)*8 + 48*math.sin((x-600)/88 + i*.09))
                  for x in range(601, 1079, 2)]
        draw.line(points, "#73539f", width=2)
    sparkle(844, 128, 90, "#eddaff")
    sparkle(967, 77, 24, "#b9bcff")
    sparkle(720, 182, 18, "#f8c7eb")
    with Image.open(ASSETS / "logo.png") as avatar:
        avatar.thumbnail((152, 152), Image.Resampling.LANCZOS)
        mask = Image.new("L", avatar.size)
        ImageDraw.Draw(mask).ellipse((0, 0, avatar.width-1, avatar.height-1), fill=255)
        hero.paste(avatar, (47, 57), mask)
    if update:
        draw.rounded_rectangle((540, 0, 1079, 265), 50, fill="#39265c")
        for i in range(13):
            points = [(x, 170 + i*7 - 0.00085*(x-650)**2 + 24*math.sin(x/56+i*.1))
                      for x in range(600, 1080)]
            draw.line(points, "#705099", width=2)
        draw.ellipse((749, 39, 937, 227), fill="#d9c2ff")
        if stats["current"] == stats["upcoming"]:
            draw.line([(795, 131), (830, 166), (893, 99)], "#39265c", 16, joint="curve")
        else:
            draw.line([(843, 79), (843, 155)], "#39265c", 14)
            draw.line([(801, 117), (843, 159), (885, 117)], "#39265c", 14, joint="curve")
            draw.rounded_rectangle((792, 181, 894, 193), 6, fill="#39265c")
        sparkle(711, 85, 24, "#ffbcda")
        sparkle(976, 185, 32, "#9be6d3")
        label(237, 76, "lafix", 64, weight=800)
        label(240, 150, "Обновление" if ru else "Update", 43, "#ecdbff", 750)
        label(240, 209, stats["branch"], 29, "#9be6d3", limit=345)
        image = Image.new("RGB", (1120, 306), BG)
        image.paste(hero, (20, 20))
        return [_image("lafix-update", image)]
    if help_mode:
        draw.rounded_rectangle((540, 0, 1079, 265), 50, fill="#39265c")
        for i in range(13):
            points = [(x, 170 + i*7 - 0.00085*(x-650)**2 + 24*math.sin(x/56+i*.1))
                      for x in range(600, 1080)]
            draw.line(points, "#705099", width=2)
        draw.ellipse((749, 39, 937, 227), fill="#d9c2ff")
        for idx, y in enumerate((84, 118, 152)):
            draw.rounded_rectangle((785 + idx*6, y, 899 + idx*6, y+23), 7, fill="#39265c")
            draw.ellipse((795 + idx*6, y+8, 803 + idx*6, y+16), fill="#9be6d3")
        sparkle(711, 85, 24, "#ffbcda")
        sparkle(976, 185, 32, "#9be6d3")
        label(237, 76, "lafix", 64, weight=800)
        label(240, 150, "Помощь" if ru else "Help", 43, "#ecdbff", 750)
        label(240, 209, _module_count(stats["modules"], ru), 29, "#9be6d3", limit=345)
        image = Image.new("RGB", (1120, 306), BG)
        image.paste(hero, (20, 20))
        return [_image("lafix-help", image)]
    label(236, 86, "lafix", 83, weight=800)
    if info:
        label(240, 166, stats["version"], 39, "#ecdbff", weight=800)
        label(241, 215, "@zewilar", 27, MUTED)
        strip, draw = panel(164, "#252035")
        metrics = (
            ("Отклик" if ru else "Latency", stats["ping"], "#9be6d3"),
            ("Время работы" if ru else "Uptime", _duration(stats["uptime"], ru), LILAC),
            ("Модули" if ru else "Modules", stats["modules"], "#ffbcda"),
        )
        for i, (title, value, color) in enumerate(metrics):
            x = 180 + i * 360
            if i:
                draw.line((x-180, 38, x-180, 126), "#514762", width=2)
            label(x, 49, title, 29, MUTED, anchor="mm")
            label(x, 105, value, 44, color, 800, "mm", 332)
        image = Image.new("RGB", (1120, 490), BG)
        image.paste(hero, (20, 20))
        image.paste(strip, (20, 306))
        return [_image("lafix-info", image)]
    label(240, 167, stats["os"], 37, "#ecdbff", limit=370)
    label(241, 213, stats["arch"], 27, MUTED, limit=360)

    resources, draw = panel(414, "#221e30")
    label(48, 59, "Ресурсы" if ru else "Resources", 40, weight=760)
    label(W-48, 59, "Сейчас" if ru else "Now", 27, MUTED, anchor="rm")
    colors = [LILAC, "#9be6d3", "#ffbcda"]
    for i, (title, pct, detail) in enumerate(_gauges(stats, ru)):
        x = 188 + i*352
        color = colors[i]
        ring = (x-101, 114, x+101, 316)
        draw.arc(ring, 145, 395, "#413951", width=17)
        if pct is not None and pct > 0:
            draw.arc(ring, 145, 145+2.5*min(pct, 100), color, width=17)
        value = _percent(pct)
        label(x, 211, value, 41 if len(value) >= 5 else 46, color, 800, "mm")
        label(x, 307, title, 32, anchor="mm")
        label(x, 357, detail, 25, MUTED, 520, "mm", 320)

    runtime, draw = panel(306, "#262039")
    label(48, 56, "Время работы" if ru else "Uptime", 40, weight=760)
    titles = ("Устройство", "Юзербот", "Модули") if ru else ("Device", "Userbot", "Modules")
    values = (_duration(stats["host_uptime"], ru), _duration(stats["uptime"], ru), stats["modules"])
    for i, (title, value) in enumerate(zip(titles, values)):
        x = 48 + i*350
        label(x, 122, title, 27, MUTED, 550)
        label(x, 175, value, 42, INK, 760, limit=292)
    draw.line((48, 222, W-48, 222), "#544666", 2)
    label(48, 260, ("Ядро  " if ru else "Kernel  ") + stats["kernel"], 26, LILAC, limit=540)
    label(W-48, 260, "Python  "+stats["python"], 26, LILAC, anchor="rm")
    panels = [hero, resources, runtime]
    if split:
        return [_image(name, im) for name, im in zip(("device", "resources", "runtime"), panels)]
    gap = 20
    canvas = Image.new("RGB", (W+2*gap, sum(im.height for im in panels)+4*gap), BG)
    y = gap
    for im in panels:
        canvas.paste(im, (gap, y))
        y += im.height+gap
    return [_image("lafix", canvas)]


def device_cards(data_root, uptime, modules, ru, split):
    return render(snapshot(data_root, uptime, modules), ru, split)


def _plain(value) -> str:
    text = re.sub(r"<[^>]+>", "", str(value if value is not None else ""))
    return html_lib.unescape(text).strip() or "—"


def system_card(data, ru=True):
    """Dark system-info banner with the full 8info summary."""
    @lru_cache(maxsize=48)
    def font(size, weight):
        face = ImageFont.truetype(str(ASSETS / "manrope/Manrope.ttf"), size)
        if hasattr(face, "set_variation_by_axes"):
            _read(lambda: face.set_variation_by_axes([weight]))
        return face

    inner_h = 624
    im = Image.new("RGB", (W, inner_h), BG)
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((0, 0, W-1, inner_h-1), 50, fill="#39265c")

    def label(x, y, text, size, color=INK, weight=650, anchor="lm", limit=0):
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

    def sparkle(x, y, r, color):
        points = []
        for i in range(96):
            t = math.tau*i/96
            points.append((x+r*math.cos(t)**3, y+r*math.sin(t)**3))
        draw.polygon(points, fill=color)

    for i in range(13):
        points = [(x, 112 + (i-6)*7 - 0.0008*(x-760)**2 + 16*math.sin(x/58 + i*.1))
                  for x in range(640, 1080, 3)]
        draw.line(points, "#705099", width=2)
    sparkle(938, 104, 58, "#eddaff")
    sparkle(1036, 58, 16, "#b9bcff")
    sparkle(838, 160, 12, "#f8c7eb")

    with Image.open(ASSETS / "logo.png") as avatar:
        avatar.thumbnail((124, 124), Image.Resampling.LANCZOS)
        mask = Image.new("L", avatar.size)
        ImageDraw.Draw(mask).ellipse((0, 0, avatar.width-1, avatar.height-1), fill=255)
        im.paste(avatar, (40, 30), mask)
    label(190, 68, "lafix", 58, weight=800)
    label(192, 121, "данные о системе" if ru else "system info", 31, "#ecdbff", 750)
    label(192, 155, "@zewilar", 20, MUTED, 650)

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
        draw.rounded_rectangle((x, y, x+card_w, y+card_h), 22, fill="#2b2145")
        label(x+18, y+25, title, 14, MUTED, 700)
        value(x+18, y+62, text, card_w-36)

    outer = Image.new("RGB", (1120, inner_h+40), BG)
    outer.paste(im, (20, 20))
    return _image("lafix-system", outer)
