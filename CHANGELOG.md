# Changes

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
