"""Picks the image size from the prompt, and keeps it inside the GPU memory limit."""
import re
import config

PORTRAIT_SIZE = (768, 1344)
LANDSCAPE_SIZE = (1344, 768)

VERTICAL_WORDS = ["vertical", "portrait", "poster", "phone wallpaper", "mobile wallpaper",
                  "full body", "full-body", "tall", "story", "reel", "flyer", "tower", "standing"]
HORIZONTAL_WORDS = ["landscape", "wide", "panorama", "panoramic", "banner", "cinematic",
                    "horizontal", "widescreen", "desktop wallpaper", "skyline", "scenery"]


def auto_size(prompt: str):
    """Return (width, height) chosen from the prompt. Falls back to config.DEFAULT_SIZE."""
    p = prompt.lower()

    # 1) exact size, e.g. "1024x512"
    m = re.search(r"(\d{3,4})\s*[x×]\s*(\d{3,4})", p)
    if m:
        return int(m.group(1)), int(m.group(2))

    # 2) ratio, e.g. "1:2", "16:9"
    m = re.search(r"\b(\d{1,2})\s*:\s*(\d{1,2})\b", p)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if a > 0 and b > 0 and 0.25 <= a / b <= 4:
            return int(1024 * (a / b) ** 0.5), int(1024 * (b / a) ** 0.5)

    # 3) keywords
    if "panoram" in p or "banner" in p:
        return 1344, 576
    v = sum(k in p for k in VERTICAL_WORDS)
    h = sum(k in p for k in HORIZONTAL_WORDS)
    if v > h:
        return PORTRAIT_SIZE
    if h > v:
        return LANDSCAPE_SIZE
    return config.DEFAULT_SIZE


def fit_size(width: int, height: int, max_pixels: int = None):
    """Shrink to the pixel limit, keep the aspect ratio, round to a multiple of 16."""
    max_pixels = max_pixels or config.MAX_PIXELS
    scale = min(1.0, (max_pixels / (width * height)) ** 0.5)
    w = max(256, int(width * scale) // 16 * 16)
    h = max(256, int(height * scale) // 16 * 16)
    return w, h


def choose_size(prompt: str):
    """The only size function the app uses: read the prompt, then fit it to the GPU."""
    w, h = auto_size(prompt)
    return fit_size(w, h)
