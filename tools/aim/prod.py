"""Measures pointing through Deskhand's own screen-agent prompt: the first action for 'click X' on a known picture."""
import io, json, random, re, sys, time
sys.path.insert(0, "/home/akuma/deskhand")
from PIL import Image
from deskhand.actions import parse, schema, to_pixels
from deskhand.agent import Agent, Hooks
from deskhand.library import Library
from deskhand.model import Client
from deskhand.settings import Settings
from ui import scene

cfg = Settings.load(); lib = Library(cfg); lib.refresh(fresh=True)
model = lib.get("http://127.0.0.1:8082|slot-b")
class Screen:
    size, left, top = (2560, 1440), 0, 0
    def capture(self): return Image.new("RGB", self.size)
    def position(self): return (0, 0)
POINT = 'The image is {w} pixels wide and {h} pixels high. Give the centre of {what} as JSON {{"x": ..., "y": ...}} in pixels. JSON only.'
def measure(label, think, mode="pixels", refine=False, n=12, side=1280, seeds=(1, 2, 3)):
    hits, secs, miss = 0, [], []
    model.coords = mode
    for seed in seeds:
        img, targets = scene(seed); sent = img.copy(); sent.thumbnail((side, side), Image.LANCZOS)
        buf = io.BytesIO(); sent.save(buf, "JPEG", quality=88)
        r = random.Random(seed * 7)
        for name, box in r.sample(targets, n // len(seeds)):
            c = Client(model); a = Agent(f"Click {name}.", c, Screen(), cfg, Hooks())
            t = time.time()
            try:
                raw = c.ask(a._system(sent.size), a._prompt(False), buf.getvalue(), a.schema, lambda: False, lambda t: None, think=think)
                act = parse(raw, cfg.commands)
                if refine and act.points():
                    what = act.args.get("target") or name
                    raw2 = c.ask("", POINT.format(w=sent.size[0], h=sent.size[1], what=what), buf.getvalue(), None, lambda: False, lambda t: None, think=False)
                    x, y = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", raw2)[:2]]
                    X, Y = x * img.size[0] / sent.size[0], y * img.size[1] / sent.size[1]
                else:
                    act = to_pixels(act, a.mode, sent.size, img.size); X, Y = act.points()[0]
            except Exception as e:
                secs.append(time.time() - t); miss.append(9999); continue
            secs.append(time.time() - t)
            hits += box[0] <= X <= box[2] and box[1] <= Y <= box[3]
            miss.append((((X - (box[0] + box[2]) / 2) ** 2 + (Y - (box[1] + box[3]) / 2) ** 2) ** .5))
    print("%-46s %2d of %d hit | median miss %4d px | %.1f s per step" % (label, hits, n, sorted(miss)[len(miss) // 2], sum(secs) / len(secs)), flush=True)
if __name__ == "__main__":
    measure("as shipped (0.8.1): thinking on, pixels", None)
    measure("thinking on, 0-1000 grid", None, "grid")
    measure("thinking off, pixels", False)
    measure("thinking off, 0-1000 grid", False, "grid")
    measure("thinking on + second look to point", None, refine=True)
    measure("thinking off + second look to point", False, refine=True)
