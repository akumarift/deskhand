"""Makes a pretend desktop with buttons whose places are known, to measure how well a model points."""
import random
from PIL import Image, ImageDraw, ImageFont

def font(size):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/ubuntu/Ubuntu-R.ttf"):
        try: return ImageFont.truetype(f, size)
        except OSError: pass
    return ImageFont.load_default()

def scene(seed, size=(2560, 1440)):
    """A desktop picture and its targets: [(name to ask for, (x0, y0, x1, y1))]."""
    r = random.Random(seed)
    img = Image.new("RGB", size, (28, 42, 58)); d = ImageDraw.Draw(img); targets = []
    # a top bar and a dock, like a real desktop
    d.rectangle([0, 0, size[0], 36], fill=(20, 20, 24)); d.text((size[0] // 2 - 60, 8), "Mon 21 Dec 22:10", fill="white", font=font(18))
    d.rectangle([size[0] // 2 - 400, size[1] - 84, size[0] // 2 + 400, size[1] - 8], fill=(40, 40, 48))
    for i, name in enumerate(["Files", "Mail", "Music", "Help", "Shop", "Term", "Notes", "Web"]):
        x = size[0] // 2 - 380 + i * 96; box = (x, size[1] - 78, x + 64, size[1] - 14)
        d.rounded_rectangle(box, 12, fill=(60 + i * 20, 120, 200 - i * 15)); d.text((x + 8, size[1] - 56), name, fill="white", font=font(16))
        targets.append((f'the dock icon labelled "{name}"', box))
    # a calculator window with small buttons
    wx, wy = r.randint(200, size[0] - 900), r.randint(120, size[1] - 900)
    d.rectangle([wx, wy, wx + 420, wy + 640], fill=(246, 246, 246)); d.rectangle([wx, wy, wx + 420, wy + 44], fill=(222, 222, 222))
    d.text((wx + 160, wy + 10), "Calculator", fill="black", font=font(20)); d.rectangle([wx + 16, wy + 60, wx + 404, wy + 130], fill="white", outline=(180, 180, 180))
    d.text((wx + 370, wy + 78), "0", fill="black", font=font(32))
    keys = ["C", "(", ")", "mod", "pi", "7", "8", "9", "/", "sqrt", "4", "5", "6", "*", "x2", "1", "2", "3", "-", "=", "0", ".", "%", "+", "ans"]
    for i, k in enumerate(keys):
        x, y = wx + 16 + (i % 5) * 78, wy + 150 + (i // 5) * 96; box = (x, y, x + 70, y + 86)
        d.rounded_rectangle(box, 8, fill=(232, 232, 236), outline=(190, 190, 190)); d.text((x + 24, y + 28), k, fill="black", font=font(26))
        targets.append((f'the calculator button "{k}"', box))
    # a dialog with ordinary buttons and a small close cross
    dx, dy = r.randint(1300, size[0] - 760), r.randint(160, size[1] - 560)
    if abs(dx - wx) < 460: dx = min(size[0] - 760, wx + 520)
    d.rectangle([dx, dy, dx + 700, dy + 380], fill=(252, 252, 252), outline=(120, 120, 120)); d.rectangle([dx, dy, dx + 700, dy + 44], fill=(60, 90, 160))
    d.text((dx + 16, dy + 10), "Save changes?", fill="white", font=font(20)); box = (dx + 660, dy + 8, dx + 690, dy + 36)
    d.rectangle(box, fill=(200, 60, 60)); d.text((dx + 668, dy + 9), "x", fill="white", font=font(20)); targets.append(("the small close cross of the dialog", box))
    d.text((dx + 30, dy + 110), "Your document has changes that are not saved.", fill="black", font=font(22))
    for i, k in enumerate(["Cancel", "Discard", "Save"]):
        box = (dx + 220 + i * 160, dy + 300, dx + 360 + i * 160, dy + 350)
        d.rounded_rectangle(box, 8, fill=(225, 230, 240) if k != "Save" else (60, 120, 220), outline=(150, 150, 150)); d.text((box[0] + 26, box[1] + 12), k, fill="black" if k != "Save" else "white", font=font(22))
        targets.append((f'the "{k}" button of the dialog', box))
    box = (dx + 30, dy + 180, dx + 56, dy + 206); d.rectangle(box, fill="white", outline=(90, 90, 90)); d.text((dx + 70, dy + 180), "Do not ask again", fill="black", font=font(20))
    targets.append(('the checkbox next to "Do not ask again"', box))
    return img, targets
