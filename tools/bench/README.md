# The task set

Twenty tasks on the real desktop, each with one clear pass check, run three times per version: Calculator (3),
Text Editor (3), Files (3), Settings (2), a browser page (3), dialog boxes (3), a menu bar (1), and two that are
best done with a command. The screen tasks run with commands switched off, so they measure screen skill.

    run.py <deskhand folder> <label> [repeats] [only=a,b] [setting=value ...]
    table.py                      # sums up results/*.jsonl

`run.py` moves the real mouse, opens and closes programs, and briefly changes two desktop settings (style, night
light), which it puts back. Everything else it touches is in `~/dh-test` and `~/dh-web`. Run it on a desktop nobody
is using. It puts a plain window under the test programs so that stray keys land on nothing. Permission mode and
step limit (25) are set in memory only. `smoke.py "<task>"` runs one task and prints each step.

## Results on the Spark (Qwen 4 35B-A3B uncensored with vision, 2560x1440, X11), 22 December 2026

| Version | Runs passed | Tasks where all 3 runs passed | Seconds per task | Steps per task | Model answers per task | Tokens per second |
|---|---|---|---|---|---|---|
| 0.9.1 | 51 of 60 (85%) | 15 of 20 | 41.9 | 10.5 | 10.5 | about 77 (not recorded) |
| 0.10.0, first cut | 56 of 60 (93%) | 18 of 20 | 25.1 | 7.6 | 5.7 | 81 |
| the same with a strict name check (dropped) | 51 of 60 (85%) | 15 of 20 | 25.0 | 7.8 | 6.3 | 81 |
| 0.10.0, third cut | 56 of 60 (93%) | 18 of 20 | 21.8 | 6.8 | 4.8 | 81 |
| 0.10.0 as released | 60 of 60 (100%) | 20 of 20 | 19.2 | 5.8 | 4.5 | 81 |

What was learned on the way, each from a failed run:
- Refusing a click whenever the name the model said differed from the control's name broke more than it fixed
  ("multiply" for ×). Kept only for the clear case: the name it said belongs, word for word, to a different control.
- GTK 4 programs only say where a control is inside its window, and for pop-ups (a rename box) even that is wrong.
  Buttons, fields and menu items of such programs are worked through the control itself; list rows are clicked.
- Right-click menus are often missing from the list, so a right-click is followed by a screenshot.
- "The screen did not change, so it did nothing" made the model redo saves. The hint now says saving shows nothing.
- Firefox describes its page only if it was started while the desktop's accessibility switch was on. Deskhand turns
  the switch on for the length of a screen job and back afterwards, which is too late for a browser that is already
  open: the three browser tasks above were done from screenshots.
- Stray keys reached an open terminal. Keys into a terminal are now treated as a command (see the changelog).

One slow run remains in each of settings-style, dialog-entry and files-newfolder (the task was done, but the
model went on looking for proof until the step limit). Not yet measured separately: screenshot with every step
against only when needed, acting while the answer is written against after, and picture-only work.
