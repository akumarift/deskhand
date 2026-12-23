"""Pictures from words: asks an image server on this machine (stable-diffusion.cpp's sd-server, ComfyUI behind an
OpenAI-style address, or anything else that answers POST /v1/images/generations) and hands back a JPEG.

One picture at a time for the whole engine: the image model and the chat model share the machine's memory, and a
second picture would only make both wait. A guest gets a share per hour, so that one guest cannot keep the machine
busy for everybody."""
import base64
import io
import threading
import time

import requests

# Full HD. The image model wants sides that divide by 16, so 1088 is asked for and the 8 rows over are cut off.
# Measured with Chroma1-HD at 26 steps: 1920 x 1080 takes about five minutes and is sharp at full size.
SHAPES = {"wide": (1920, 1080), "tall": (1080, 1920), "square": (1080, 1080)}


def _asked(side: int) -> int:
    return -(-side // 16) * 16
GUEST_PER_HOUR = 12
_one = threading.Lock()
_made = {}                                   # guest name -> times of their pictures in the last hour


class ImageError(Exception):
    pass


def allowed(guest: str, per_hour: int = GUEST_PER_HOUR) -> str:
    """Why this guest has to wait, or ""."""
    now = time.time()
    mine = _made[guest] = [t for t in _made.get(guest, []) if now - t < 3600]
    if per_hour <= 0:
        return "The owner has not given this account any pictures."
    if len(mine) >= per_hour:
        return (f"That is {per_hour} pictures in the last hour, which is this account's share. "
                f"The next one is free in {int((mine[0] + 3600 - now) / 60) + 1} minutes.")
    return ""


def make(url: str, prompt: str, shape: str = "wide", stopped=lambda: False, guest: str = "", limit: float = 1500,
         per_hour: int = GUEST_PER_HOUR) -> tuple:
    """(JPEG as base64, a few words about it). Raises ImageError with words for the model and the owner."""
    prompt = " ".join(str(prompt).split())
    if len(prompt) < 3:
        raise ImageError("Say what the picture should show.")
    if guest and (why := allowed(guest, per_hour)):
        raise ImageError(why)
    w, h = SHAPES.get(str(shape).lower(), SHAPES["wide"])
    box, began = {}, time.monotonic()

    def work():
        try:
            with _one:                           # waits here while another picture is being made
                if stopped():
                    return
                box["start"] = time.monotonic()
                r = requests.post(url.rstrip("/") + "/v1/images/generations", timeout=(5, limit),
                                  json={"prompt": prompt[:4000], "n": 1, "size": f"{_asked(w)}x{_asked(h)}",
                                        "response_format": "b64_json"})
                box["status"], box["body"] = r.status_code, r.content
        except requests.RequestException as e:
            box["error"] = type(e).__name__
    t = threading.Thread(target=work, daemon=True)
    t.start()
    while t.is_alive():
        if stopped():                            # the server cannot be told to stop: its picture is thrown away
            raise ImageError("Stopped. (The image model finishes the picture it was on; it is not shown.)")
        if time.monotonic() - began > limit + 60:
            raise ImageError("The image model did not answer in time.")
        t.join(0.2)
    if box.get("error"):
        raise ImageError(f"The image model on this machine could not be reached ({box['error']}). The owner can check "
                         "the picture server's address in Settings.")
    if box.get("status") != 200:
        raise ImageError(f"The image model answered with error {box.get('status')}: "
                         + box.get("body", b"")[:200].decode("utf-8", "replace"))
    try:
        import json
        from PIL import Image
        data = json.loads(box["body"])["data"][0]
        raw = base64.b64decode(data["b64_json"])
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        if img.width >= w and img.height >= h and (img.width, img.height) != (w, h):     # cut to the exact size, from the middle
            left, top = (img.width - w) // 2, (img.height - h) // 2
            img = img.crop((left, top, left + w, top + h))
        out = io.BytesIO()
        img.save(out, "JPEG", quality=92)
    except Exception as e:
        raise ImageError(f"The image model's answer could not be read ({type(e).__name__}).") from None
    if guest:
        _made.setdefault(guest, []).append(time.time())
    secs = time.monotonic() - box.get("start", began)
    return base64.b64encode(out.getvalue()).decode(), f"{img.width} x {img.height}, {secs:.0f} s"
