# Measuring screen control

These scripts measure how well a model points and whether it finishes whole tasks, so that a change to the
screen agent can be judged by numbers and not by feel. They move the real mouse: run them on a desktop nobody is using.

- `prod.py`: pointing on a made-up desktop picture with known button places (`ui.py`), through Deskhand's own prompt. No clicks.
- `e2e.py <deskhand folder> <label> [setting=value ...]`: whole tasks on the real GNOME Calculator. It reads the
  Calculator's display back through the accessibility service (`calc_text.py`, system Python) to know whether the result is right.
  Give it an older copy of Deskhand as the folder to compare versions.
- `wm.py`: raises and closes windows by title (X11).

They expect the model `http://127.0.0.1:8082|slot-b`; change that line for another machine.

## Results on the Spark (Qwen 4 35B-A3B uncensored with its vision file, 2560x1440 screen), 21 December 2026

Each run is four Calculator tasks with a limit of 14 steps per task.

| Version | Tasks finished | Runs | Time per step |
|---|---|---|---|
| 0.8.1 | 4 of 8 | 2 | about 6 s |
| 0.8.2 way of asking, screenshot 1280 | 11 of 16 | 4 | 3.2 s |
| 0.8.2 way of asking, screenshot 1600 (the new default) | 11 of 12 | 3 | 3.7 s |
| the same, screenshot 1920 | 0 of 8 | 2 | 4.8 s |
| 0.8.2 with a second look at the whole screen | 0 of 4 | 1 | 4.5 s |
| 0.8.2 with a magnified second look | 2 of 8 | 2 | 4.7 s |

The way of asking in 0.8.2: the model names its target in words, its memory of earlier steps holds those words and
not the old coordinates, it does not think at length before each step, and the wait after a step ends as soon as the
screen stops changing. A screenshot of 1920 failed every task; bigger is not better here.

Pointing alone was never the problem: asked once where a button is, the model hits 11 or 12 of 12 small buttons in both versions.
In the middle of a task it worked positions out from the numbers of its earlier clicks and landed a button off.
