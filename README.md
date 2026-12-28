# Sparky

(Called Deskhand until version 0.13. Folders and commands keep that name.)

Chat with your own local models and let them work on the computer they run on: read and edit files, run commands, and use the mouse and keyboard while you watch.

- **Linux** runs on the machine with the models. It holds the chats and does the work.
- **Windows** is the window: it connects to those machines over SSH. Linux can do this too.

## What it does

**Chat and code**
- Chat with models that run on your own machine: Ollama, LM Studio, llama.cpp, or any server that speaks the same protocol. Nothing leaves your network unless you pick a model that runs elsewhere.
- The model reads, searches and edits files in a working folder you choose (there is a folder browser), and shows every change as a diff. The "Files" button shows the files on that machine as a tree: look, find, add, save, rename, move, or put in the trash (protected places are left out). An existing file has to be read before it can be overwritten.
- It runs terminal commands, with a time limit, a Stop that works, and your protected places kept out.
- When a command needs a login code or a password, a box asks you for it. What you type goes to that command, not into the chat.
- Several chats can work at the same time, and a "round table" lets two or more models discuss one question.
- It reads public web pages as plain text when it needs to look something up (seconds, where a browser on the screen takes minutes), and searches if you give it a search service of your own.
- Attach a picture to a message for models that can see.
- Have pictures made: with an image model on the same machine (stable-diffusion.cpp's `sd-server`, for example) the chat model writes the prompt from what you describe and the picture appears in the chat. Set its address under Settings, "Picture server".
- Notes: the model can remember things about you, the machine and your projects between chats. You see every note before it is kept and can edit them all.

**Using the screen**
- The model can work the mouse and keyboard of the machine it runs on, or of the Windows PC you are sitting at ("On: this PC").
- It works from a numbered list of the window's real buttons, fields and menus (accessibility on Linux, UI Automation on Windows) and takes a screenshot only when the list is not enough. That is both faster and more exact than clicking by picture alone.
- It can read a page's text directly, including what is scrolled out of view, fill fields and set sliders through the list, and switch between windows.
- You can watch the screen live in the window, or shrink Sparky to a small panel with a Stop button. While a model works on the screen you are looking at, a panel shows each step before it happens.

**Staying in charge**
- Three settings for when to ask you: before every change, before commands only, or never. While a model is working the setting can be made stricter but not looser.
- Stop from the window, the panel, the tray icon or Ctrl+Shift+F12.
- Protected files and folders that no tool or command may touch; the usual places for keys and saved sign-ins are on the list from the start.
- Text that was already in a note or document is yours: replacing or deleting it asks first, in every setting.
- Keys go only to the window the model was shown, never typed blind.
- Trading is read-only: in a broker's, exchange's or wallet's window the model may look and read but not press order or money controls, and commands that place orders or send money are refused. See "Staying in control" for what this can and cannot catch.

**Sharing and upkeep**
- A computer of their own, if you allow it: a container on your machine with a private folder, where the model works on their files and runs commands for them. Your files do not exist in it, it has no network of its own (internet passes through a filter that refuses every local address), and memory, processors and disk space are capped per person.
- People: give friends or family an account of their own by invitation. They chat with the models you choose and, if you allow it, have pictures made; each account has its own on/off switch and picture limit, and you see when they were last there. They get no files, no commands, no screen and none of your chats.
- Updates are offered in the window and installed only if signed with the project's release key.
- No central server, no account, no telemetry.

## Status

Version 0.10 is a working tool for one person and their own machines, not a finished product. Development is paused for now.

- The Linux side is measured on every release with the task sets in [tools/bench](tools/bench/README.md): 24 screen tasks, 28 further screen tasks that were never used for tuning, and 15 coding jobs, all with a local 35-billion-parameter model. Typical figures on the last releases: the 24 screen tasks pass every time at about 9 seconds each, the coding jobs pass at about 6 seconds each. The held-out tasks pass most of the time, not always: the same code scored 66 of 66 in one session and 44 of 56 in another (eight of those failures came from a changed Calculator setting, four were real).
- The Windows side (the window, and working on the PC's own screen) has been tried by hand only, and less often than it was changed. Expect rough edges there.
- The safety rules are word and window checks. They stop mistakes and the cheap ways round; they are not a sandbox. A model runs with your user's rights. Keep "Ask before every change" for anything you care about, and keep backups.
- Tested on Ubuntu 24.04 (X11) and Windows 11. Wayland needs an extra step and is less tested.

## Install

**Linux, on the machine with the models**

Download and unpack the zip from the [latest release](https://github.com/akumarift/deskhand/releases/latest), then in its folder:

    sh install.sh

Then open Sparky from your programs, or run `~/.local/bin/deskhand` in a terminal on that machine's own desktop. Over SSH there is no screen for the window: use the window on your own PC instead. Needs Python 3.10 or newer (`sudo apt install python3-venv` if it asks).
On Debian and Ubuntu the window may also need `sudo apt install libxcb-cursor0`.

**Windows**

Download `Sparky-<version>.zip` from the [latest release](https://github.com/akumarift/deskhand/releases/latest). Unpack the zip to a folder you keep and double-click `start-windows.bat`. The first start sets everything up and puts a shortcut on your desktop. Needs Python 3.10 or newer from python.org.

Choose "Add a machine" and enter the address and user name you use for SSH. If Sparky is not on that machine yet, the window offers to install it there. The machine needs an SSH server (`sudo apt install openssh-server`).

## Models

Ollama, LM Studio and llama.cpp are found by themselves when they run on their usual port (11434, 1234, 8080) without a key. A server on another port, or one that wants an API key, is added under "From a server". Pick a model in the menu under the message box; you can switch in the middle of a chat. "Add a model" offers three ways:

- **Download:** paste a name, a Hugging Face link or a whole `ollama run ...` line.
- **From a file:** a GGUF file on that machine, plus its vision file (`mmproj`) if it has one. Needs Ollama.
- **From a server:** any address with an OpenAI-style API, such as vLLM or a llama.cpp server with a key. Fill in the key if it wants one.

Only models that can see pictures can use the screen. The second menu lets a different model do the screen work, so a text-only model can still chat and hand over screen jobs.

**How it works a program.** Where the desktop names a window's controls (most programs on Linux under X11, and on Windows), the model gets them as a numbered list and picks by number, which cannot miss; it gets a screenshot only when the list is not enough. It is told to prefer, in this order: a command, the keyboard, a listed control, and a position in a screenshot last. It may give a few actions at once and sees the screen again afterwards.

**Watching.** "Watch screen" shows the machine's screen live next to the chat, with its mouse pointer and the name of the model that is using it. Double-click the picture to make it fill the window. Each answer shows how fast the model wrote it, in tokens per second.

**Your own PC.** By default a model works on the screen of the machine it runs on. The button under "Use the screen" (shown when you are connected from another computer) switches to "On: this PC": then the model sees and controls the computer your Sparky window is on, such as your Windows PC. You are asked once per machine before this is allowed. While a model works there, a small panel with Allow, Skip, Pause and Stop stays on top, and Ctrl+Shift+F12 stops it from anywhere. Terminal commands are not offered to the model in this mode, because they would run on the other machine. Screenshots of your PC go to the machine with the models. The window also asks, once and separately, whether models may run commands on that PC (PowerShell on Windows): with a yes they open programs, Settings pages and files directly instead of typing into the Start menu; each command is shown first and asks where your mode says so. Commands naming your keys, saved passwords or your own browser profiles are refused there, and a model browses in a separate Sparky profile. Windows on a second monitor are left alone.

**Trading is read-only.** In a broker's, exchange's or wallet's program or page a model may look and read, but Sparky refuses to press order or money controls, fill amounts, drag, or press keys other than arrows, Tab and Esc, in every permission mode. Add your own program's name under `trading` in engine.json if its window title is not recognised. Commands are covered by words: a command that plainly places, changes or cancels an order or sends money (a chain tool that sends, an order call run from the command line, a write to an exchange's order address) is refused in every mode, and running a program in what looks like a trading project, or a script that holds order calls, needs your Allow in every mode with a warning. Code that hides what it does gets past that, so give a bot keys that cannot trade while a model works on it.

**Small panel.** "Small panel" shrinks Sparky to a little window that stays on top of everything, with the live screen, what the model is doing and a Stop button, so you can do something else and keep half an eye on it. It also appears when you minimise Sparky while a model is using the screen. It sits in the corner of the screen Sparky is on; a panel never goes to a second monitor by itself. "Open Sparky" or a double-click on the picture brings the window back.

**While it works** you can go on writing. Your message waits above the message box and is read at the next step; press Stop first, and you get the words back.

**Pictures.** Paste or drop a picture into the message box, or use the "Picture" button, to send it with your message to a model that can see.

If clicks land in the wrong place, open Models and change "Click positions". The same place lets you rename a model, say whether it can see pictures, and hide one from the menus (for example an image generator that a server lists as a model).

## Staying in control

| Setting | Files in the working folder | Commands | Clicks and typing |
|---|---|---|---|
| Ask before every change | asks | asks | asks |
| Ask before commands | goes ahead | asks | goes ahead |
| Never ask | goes ahead | goes ahead | goes ahead |

- Keys a model types into a terminal window count as a command: with "Ask before commands" each one needs your Allow, with commands switched off they are refused, and text naming a protected place is not typed. Sparky recognises the usual terminal programs by their window; an unusual one may not be recognised, so keep "Ask before every change" if that matters.
- Outside the working folder, reading and writing ask in the first two settings.
- **Stop** ends the work at once: nothing further is clicked or typed, and a running command is ended with what it started. On the machine itself, Ctrl+Shift+F12 does the same (not on Wayland; on Windows not while a window run as administrator has the keyboard).
- Text that was already in a window is yours. Select-all followed by typing or deleting, and putting text into a field that already holds some, in a note or document need your Allow in every setting, "Never ask" included, and the question shows what would go.
- While a model is working, "When to ask you" can be made stricter but not looser, and commands cannot be switched on. A change made from another window shows a notice in every window, and "Never ask" from elsewhere must be confirmed at each window or it is taken back.
- Moving the mouse on that machine pauses work that is running without asking.
- When no window is connected, work waits after the current step.
- A model runs with your user's rights. There is no undo, so keep important folders in git or backed up.

## Protected files

Settings has a list of protected files and folders. It lives in `engine.json` in Sparky's folder (`~/.local/share/deskhand`) and starts with the usual places for keys and passwords (`~/.ssh`, `~/.gnupg`, `~/.aws`, `~/.password-store`, the keyring) and for saved sign-ins (`~/.git-credentials`, `~/.netrc`, `~/.config/gh`, `~/.docker/config.json`, `~/.kube`, `~/.claude`, and a few more); add your own, one per line. Sparky's own settings, which hold model keys, are always protected.

- The file tools refuse to read, list, search or change anything in a protected place, also through a link.
- Commands: where bubblewrap works, a command runs in a box in which the protected places are empty. Where it does not (Ubuntu 24.04 blocks it by default), a command that names a protected place is refused. That stops mistakes, not a determined model. The same goes for the engine itself: a program started by a model's command is turned away when it tries to talk to the engine (to press Allow for itself, say), but it runs as your user, and a program that sets out to hide where it came from can get past that. For work you do not trust, use "Ask before every change" and read each command.
- A model that uses the mouse and keyboard is told to leave these places alone. Nothing can enforce that for clicks, so watch the screen and use Stop.
- For files that must be safe whatever happens, keep a backup the machine cannot reach.

## Several chats and several models

- **Several chats at once.** Start a new chat while another is still working. The list marks chats that are working (●) or waiting for you (?). Only one chat at a time can use the screen.
- **Round table.** The "Round table" button lets other models join a chat. They answer each other in turn, without tools, and you can write in between. Settings sets how many turns each model gets.
- **Second opinions.** A working model can ask another model a question. If that model runs outside your network, you are asked first.
- **Claude Code.** If the Claude Code command line is installed on the machine with the models, Settings can offer it as one more model. It runs at Anthropic under that machine's Claude login, so what you send it leaves your network. Inside Sparky it has no tools of its own: it reads, edits and runs things only through Sparky, with the same questions and protected places as every other model. Guests never get it.

## Notes: what the models learn

Models keep short notes between chats: what you prefer, what you corrected, and how things are done on your machine. That is how Sparky gets better at working for you. The model itself is not changed.

- A note is kept only after you allowed it (except in "Never ask"). Models are told to save only what would still matter in a month, in another chat.
- Each chat gets the notes that fit it: your preferences, and whatever matches what the chat is about. The rest stay out of the way.
- Settings shows all notes, grouped as "About you", "About this machine" and "About projects". Change, move or delete any of them, or write your own. Notes that no chat has needed for a month are marked "(unused)".
- "Tidy up" lets the chat model propose a cleaner list, with doubles merged and outdated notes gone. Nothing changes until you save it.
- Notes stay on the machine with the models.

## Speed and memory figures

Under each answer you see how fast the model wrote (tokens per second; a ~ marks an estimate where the server gives no figure) and how long the first word took. Hover over the line to see how fast it read your message. The thin bar under the message box shows how full the model's memory for this chat is; when it turns orange, the oldest messages are about to be, or already are, left out.

## Updates

The window looks for a new release when it starts and once a day, and shows an "Update" button when there is one. An update is installed only if it is signed with the project's release key. After the window has updated, each machine you connect to is offered the same version.

## Sharing Sparky

Anyone can install Sparky; it then works with their own computer and their own models. There is no central server and nothing in the app points at your machine.

## People: accounts for friends and family

Settings → "People and what they may do…" lets you give others an account on your machine.

1. Under Models, tick "Guests may chat with this model" for each model you want to share. Until you do, they see none.
2. On the People page, type a name and press Invite. Send the invitation text to that person privately.
3. They install Sparky, choose "Add a machine" and paste the invitation.

Each person has a row that shows whether they are connected, when they were last there, and how many chats and pictures they have. Per person you set:

- **May connect.** Off shuts them out at once and tells them why; on again, the same invitation works.
- **May have pictures made**, and how many an hour (needs a picture server, see Settings).
- **Has a computer of their own.** A private container on your machine with a folder of their own (needs Podman on the machine; the first use sets it up once, about 0.7 GB). In it the model reads and writes their files and runs commands for them: Python, Node, git and the usual build tools are there, and `pip` and `npm` install into their folder. A "My files" button in their window shows the folder as a tree: they can look at files, find, rename, move and delete them, make folders, save a file to their own computer and add one from it (10 MB each way).
- **Internet in it**, and its **memory, processors and disk space** (2 GB, 2 processors and 5 GB unless you change them).

There is a page to send along with the invitation: [docs/for-guests.md](docs/for-guests.md).

What an account never gets: your files, commands on your machine, your screen, your settings, your chats and notes, other people's containers. Without a computer of their own the model has no tools in their chats except pictures, if you allowed those.

- Each invitation is a key that can only start Sparky's own connection on your machine: no terminal, no file transfer, no forwarding.
- Remove a person in the same place: they are disconnected and their container is removed at once. Their chats and files stay on your machine until you delete them.
- Their chats and files are stored on your machine, where you could read them. Tell them.
- Their computer must be able to reach your machine by SSH, for example in your home network or a VPN such as Tailscale.
- With internet switched on, what they do on the web comes from your connection.
- Everyone shares the same models, so several people working at once slow each other down. At most three people's commands run at the same moment, and one per person: a second one from another chat of theirs waits its turn.
- The disk limit is kept by watching, not by a wall: a command that would take a person past it is stopped, typically within a tenth to a quarter of a gigabyte over. The details and what remains are in [SECURITY.md](SECURITY.md).
- You, the owner, connect with your normal SSH login and can do everything.

See [SECURITY.md](SECURITY.md).

## Privacy

The engine opens no network port; other machines get in only through SSH. Chats are stored in `~/.local/share/deskhand`. Screenshots are kept in memory and never written to disk. Pictures you attach to a message yourself are stored with that chat. If a chosen model runs on someone else's servers, the window says so.

## Wayland

Most current Linux desktops use Wayland, which blocks programs from using the mouse and keyboard. Run this once on the machine itself, then restart it:

    deskhand allow-wayland

It lets programs started by your user act as a mouse and keyboard. Typing also needs the `wl-clipboard` package and replaces what is in the clipboard. The first screenshot may ask for permission. This part is new and not tested on a real Wayland desktop yet; an X11 session is the safe choice.

## Known problem

If you switch the keyboard layout on the model machine while Sparky is running, the model's typing can come out with wrong characters. Run `deskhand quit` there and connect again. (`tests/test_desktop.py` fails for this reason on two of its four layouts.)

## Tests

    python -m pip install pytest
    python -m pytest tests

Use the Python of Sparky's own environment (`venv/bin/python`, on Windows `venv\Scripts\python`). The engine tests use port 11434, so stop Ollama first. Most tests are for the machine with the models and are skipped on Windows.

## Licence

GPL-3.0. See [LICENSE](LICENSE). Sparky comes with no warranty.
