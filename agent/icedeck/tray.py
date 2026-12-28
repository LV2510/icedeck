"""Notification-area icon."""

import logging
import threading

log = logging.getLogger(__name__)


def draw_icon(size: int = 64):
    """A six-armed ice crystal, #A5DCF7 on #070B11."""
    import math

    from PIL import Image, ImageDraw

    scale = 4  # draw large, then shrink for smooth edges
    big = size * scale
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, big - 1, big - 1), radius=big // 5, fill="#070B11")
    centre, arm, width = big / 2, big * 0.36, big // 14

    def line(x0, y0, angle, length):
        x1, y1 = x0 + math.cos(angle) * length, y0 + math.sin(angle) * length
        draw.line((x0, y0, x1, y1), fill="#A5DCF7", width=width)
        r = width / 2
        draw.ellipse((x1 - r, y1 - r, x1 + r, y1 + r), fill="#A5DCF7")

    for i in range(6):
        angle = math.radians(60 * i - 90)
        line(centre, centre, angle, arm)
        x, y = centre + math.cos(angle) * arm * 0.6, centre + math.sin(angle) * arm * 0.6
        for side in (-1, 1):
            line(x, y, angle + side * math.radians(50), arm * 0.36)
    return image.resize((size, size), Image.LANCZOS)


def start(on_pair, on_open, on_quit):
    """Show the icon from a background thread. Returns a function that removes it."""
    try:
        import pystray

        icon = pystray.Icon("icedeck", draw_icon(), "IceDeck", pystray.Menu(
            pystray.MenuItem("Pair a device", lambda: on_pair(), default=True),
            pystray.MenuItem("Open IceDeck", lambda: on_open()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda: on_quit()),
        ))

        def run():
            try:
                icon.run()
            except Exception as exc:
                log.warning("tray icon stopped: %s", exc)

        threading.Thread(target=run, name="icedeck-tray", daemon=True).start()
        return icon.stop
    except Exception as exc:
        log.warning("tray icon is not available: %s", exc)
        return lambda: None
