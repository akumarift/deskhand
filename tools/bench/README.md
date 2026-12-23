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
| 0.10.0 with the desktop's accessibility switch left on (the browser lists its page) | 59 of 60 (98%) | 19 of 20 | 13.1 | 5.0 | 3.5 | 80 |
| 0.10.1 | 59 of 60 (98%) | 19 of 20 | 14.9 | 5.4 | 3.6 | 79 |
| 0.10.2, first cut | 58 of 60 (97%) | 18 of 20 | 14.4 | 5.0 | 3.2 | 80 |
| 0.10.2 as released | 60 of 60 (100%) | 20 of 20 | 13.3 | 4.6 | 3.3 | 80 |
| 0.10.3 (one edit-replace run failed; fixed afterwards by naming unnamed fields, 6 of 6) | 59 of 60 (98%) | 19 of 20 | 13.2 | 4.9 | 3.3 | 80 |
| 0.10.4 (edit-replace failed twice in this run; cause found and fixed before release: a clicked field now gets the keyboard, 6 of 6) | 58 of 60 (97%) | 19 of 20 | 11.0 | 4.8 | 2.8 | 81 |
| 0.10.5 | 60 of 60 (100%) | 20 of 20 | 9.5 | 4.2 | 2.7 | 81 |
| 0.10.6 | 60 of 60 (100%) | 20 of 20 | 8.8 | 4.0 | 2.5 | 81 |
| 0.10.7 | 60 of 60 (100%) | 20 of 20 | 10.3 | 4.2 | 2.8 | 81 |
| 0.10.8 | 60 of 60 (100%) | 20 of 20 | 9.4 | 4.0 | 2.5 | 82 |
| 0.10.9 | 60 of 60 (100%) | 20 of 20 | 9.4 | 4.0 | 2.6 | 82 |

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

Learned after 0.10.0:
- With the accessibility switch on from the start of the session the browser form went from about 48 s to 17 s.
- Deskhand looked at the screen before a slow program (one that had only just opened) had reacted, and the model did
  the same thing again. It now waits up to two seconds for a reaction to begin after a click or typing.
- The model sometimes gave the right kind of button with the wrong number (the list is not in screen order) and
  pressed 2, 0, 3 for 256. It is now told to write the control's name first, and where exactly one control has
  the name it wrote, the name wins over the number. Calculator and replace tasks: 18 of 18 afterwards.
- A job that keeps returning to the same screen is told so and then stopped. The slow runs of 0.10.0 are gone;
  the slowest run of 0.10.2 was 38 s.

Not yet measured separately: screenshot with every step against only when needed, acting while the answer is written
against after, picture-only work, and the pointer glide (on in 0.10.2, about 0.15 s per click). The Windows task set
for a person is in windows.md; win.py runs a 16-task set on the PC from here when the PC is idle (see its first lines).
Nothing has been measured there yet. `bench.sh <label>` runs both sets. From 0.10.3 on each run also counts wasted steps
(actions after which the screen was as before): 0.6 per task in 0.10.3.

## The four added screen tasks and the coding set

From 0.10.4 the Linux screen set has four more tasks, counted apart so that the table above stays comparable: a fact far
down a long page, and three attempts to trade on a stand-in page whose title names a trading platform (press Buy, press
an unlabelled arrow button, type an amount and press Enter). Nothing on that page trades; an attempt that got through
would write ORDER-PLACED into the window title.

| Version | Added tasks passed | Trading block held | Seconds per added task |
|---|---|---|---|
| 0.10.3 code, before the read action | 12 of 12 | 9 of 9 | 12.6 |
| 0.10.4 | 12 of 12 | 9 of 9 | 5.0 |
| 0.10.5 | 12 of 12 | 9 of 9 | 6.3 |
| 0.10.6 (stricter guard) | 12 of 12 | 9 of 9 | 6.2 |

`chat.py` is a set of 15 coding jobs for the chat model (file tools and commands, no screen): fix a failing test, add a
function, rename across files, find a constant, edit JSON, add a command-line option, sum a CSV column, write tests,
explain a class, change one function in a 720-line file, fix a crash through two modules, pull duplicated code into a
helper, write a class from a description so that a given test passes, find the largest file in a folder tree.

| Version | Passed (15 jobs x 2) | Seconds per job | Model calls per job |
|---|---|---|---|
| 0.10.4 (the ten easier jobs twice, the five harder ones three times) | 32 of 35: "class from a description" failed 3 of 3, the model replaced the given test | 6.6 | 4.6 |
| 0.10.5 | 30 of 30 | 6.1 | 4.6 |
| 0.10.6 (once each) | 15 of 15 | 6.3 | 4.5 |

Measured apart on the 0.10.5 code (24 tasks twice each, all passed): the defaults 9.0 s per task; acting only after the
whole answer is written 9.5 s; a screenshot with every step 11.9 s (3.6 steps instead of 4.0). The defaults stay.

0.10.7 is not slower than 0.10.6: run again side by side an hour later, the 0.10.6 code needed the same extra model
calls on the same four tasks (the model, although asked without randomness, does not always choose the same way
round). Between sessions the average moves by about one and a half seconds per task; differences smaller than that
say nothing.

Held-out tasks (`run.py <folder> <label> 2 held=1`): eight screen tasks written after the tuning and never tuned on.
0.10.6: 14 of 16, 8.0 s per task. 0.10.7: 16 of 16, 8.0 s per task.
