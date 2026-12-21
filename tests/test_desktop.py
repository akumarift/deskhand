"""Types into a real terminal on a real (virtual) X screen."""
import os
import shutil
import subprocess
import time

import pytest

pytestmark = pytest.mark.skipif(not all(map(shutil.which, ("Xvfb", "xterm", "openbox", "setxkbmap"))), reason="needs Xvfb, xterm, openbox")


@pytest.fixture(scope="module")
def desk():
    os.environ.pop("WAYLAND_DISPLAY", None)
    os.environ["DISPLAY"] = ":93"
    ps = [subprocess.Popen(["Xvfb", ":93", "-screen", "0", "1000x700x24"], stderr=subprocess.DEVNULL)]
    time.sleep(1)
    ps.append(subprocess.Popen(["openbox"], stderr=subprocess.DEVNULL)); time.sleep(.7)
    from deskhand.desktop import Desktop
    yield Desktop()
    for p in reversed(ps): p.kill()


@pytest.mark.parametrize("layout", ["us", "hu", "de", "us,ru"])
def test_typing_and_mouse(desk, layout, tmp_path):
    subprocess.run(["setxkbmap", layout], check=True); time.sleep(.5)
    f = tmp_path / "f"
    p = subprocess.Popen(["xterm", "-u8", "-geometry", "80x20+50+50", "-e", "bash", "-c", f"cat > {f}"], env={**os.environ, "LC_ALL": "C.UTF-8"})
    time.sleep(1.2)
    text = "Hello, zY {}[]\\|@#$ ~/x 'q' \"árvíztűrő TÜKÖRFÚRÓGÉP\" привет € yz\nsecond line"
    desk.click(200, 150); time.sleep(.3)
    assert desk.position() == (200, 150)
    desk.type(text + "\n"); time.sleep(.6)
    desk.press("ctrl+d"); p.wait(5)
    assert f.read_text() == text + "\n"
