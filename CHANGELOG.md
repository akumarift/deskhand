# Changes

## 0.9.1
- When commands in a chat leave programs running (a command ending in &), the chat says which, and the model is told too. Found the hard way: a model's experiment had left six input recorders running for hours.
- Settings written by a newer Deskhand are kept if an older one ever opens the same file.

## 0.9.0
- Models can work on the computer the window runs on, for example your Windows PC, not only on the machine with the models. A new button under "Use the screen" switches between the two ("On: this PC"). It is off until you allow it for that machine; a panel with Stop stays on top while a model works, and Ctrl+Shift+F12 stops it.
  - Tested on Linux, where the window lent its own desktop and a model finished a task through it. Not yet tried on a real Windows PC.
  - On Windows this needs two small extra parts (mss, pynput); the window offers to install them the first time.

## 0.8.3
- "Small panel": Deskhand shrinks to a small window that stays on top, with the live screen, what the model is doing and a Stop button. It also appears by itself when you minimise Deskhand while a model is using the screen.
- With two monitors, the small panel and the step panel go to the monitor the model is not working on.

## 0.8.2
- Screen control is about twice as fast and finishes more tasks. Measured on real Calculator tasks with a local vision model: 4 of 8 tasks at about 6 s per step before, 11 of 12 at 3.7 s per step now (see tools/aim).
  - The model names what it aims at; its memory of earlier steps keeps those words, not old coordinates, which used to pull later clicks a button off.
  - No long thinking before each step (the model's "Think before answering" option switches it back on).
  - After a step it waits only until the screen stops changing.
  - The screenshot sent to the model is 1600 px by default.
- Step cards and the pointer say what is being clicked ("Click the Save button").

## 0.8.1
- "Look again" now also re-asks each server what its models can do, so a model that was restarted with a vision file is recognised without restarting Deskhand.
- A chat model is no longer offered the screen tool when the screen model cannot see.

## 0.8.0
- Notes: each chat gets only the notes that fit it (your preferences, plus what matches the subject), not all of them. Notes have a kind (about you, this machine, projects), near-doubles are caught, and notes no chat has needed for a month are marked. A "Tidy up" button lets a model propose a cleaner list for you to approve.
- Figures: time to the first word and how fast the model read your message, next to tokens per second; estimated speeds are marked with ~. A thin bar shows how full the model's memory for the chat is and warns before old messages are left out.
- An older Deskhand can no longer be installed over a newer one, whatever version the window is that tries.
- "Use the screen" is greyed out, with the reason, when the screen model cannot see. The menus under the message box no longer cut off their text when the live screen is open.
- The model list is remembered for a short time, so a server that is down no longer slows every menu.
- Deskhand always runs from its own folder, never from a "deskhand" folder that happens to be where you start it.
- Tests that need Linux are skipped on Windows.

## 0.7.3
- Found by testing the real window on a Linux desktop and by a code review done with a local model through Deskhand itself:
  - A model that reads a long file in parts keeps the earlier parts in view while there is room (it used to re-read them in a loop).
  - When a server refuses a picture, Deskhand remembers that the model cannot see and stops sending it pictures.
  - Stop-everything (hotkey, quitting) now also stops guests' chats.
  - Search refuses patterns that could run for hours; a damaged stored picture no longer breaks a chat.
  - The chat list no longer flickers while several chats work; smaller fixes to invitations, downloads and error handling.
- The launcher and dock on Linux use Deskhand's own icon.

## 0.7.2
- A window that loses its connection (for example because Deskhand was updated on the machine) connects again by itself.
- The window title shows the version.

## 0.7.1
- A window that is older than the machine it connects to now asks to be updated itself, instead of offering to put its older version on the machine.

## 0.7.0
- Watch screen: sharper and faster, shows the mouse pointer with the name of the model that holds it, and double-click makes it fill the window.
- The click marker on the machine itself carries the model's name too.
- Tokens per second: live while a model writes, and with each finished answer.
- Pictures: paste, drop or choose a picture to send with a message to a model that can see.
- An app icon.

## 0.6.0
- Several chats can work at the same time; the chat list shows which are working or waiting for you.
- Round table: let other models join a chat. They answer each other in turn and you can join in.
- A model can ask another model for a second opinion (ask_model).
- Claude Code on the machine can be offered as a model (off until you switch it on in Settings). It gets no tools of its own and works through Deskhand's tools and rules.

## 0.5.0
- Guests: invite friends and family to chat with the models you choose. They get no files, commands, screen or settings.

## 0.4.0
- Notes: models remember your preferences and what they learned about the machine. You allow each note, and can read and edit them all in Settings.
- Updates: the window finds new releases and installs them after checking their signature; your machines are offered the same version when you connect.
- Safer: files the system runs by itself ask before they are changed; keys are not sent unprotected to far servers.

## 0.3.0
- Protected files and folders (Settings).
- Servers that want a key say so; models can be hidden from the menus; a clear message when a model cannot see the screen.
- Starting the window from an SSH terminal explains where to open it instead of crashing.

## 0.2.0
- First version.
