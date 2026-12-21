# Security

Deskhand lets a language model act on a computer, so read this before you rely on it.

## What Deskhand does to keep you safe

- **No network port.** The engine listens on a private socket file only its user can open. Other machines get in only through SSH, with your SSH login. There is no Deskhand server: nobody who installs the app can reach your computer or your models unless you give them an SSH login or a guest invitation.
- **Guests are fenced in twice.** A guest's key is pinned by SSH to Deskhand's guest connection (no shell, no file transfer, no forwarding), and the engine gives that connection only chat with the models you ticked, with no tools. A guest who is removed is disconnected at once. An invitation also names the machine's key, so a guest's window cannot be tricked into talking to another machine.
- **You decide what needs a yes.** "Ask before every change" is the default. Commands, saved notes and files the system runs by itself (such as `.bashrc` or autostart entries) ask in every mode except "Never ask".
- **Protected files.** The file tools cannot read or change the places listed in Settings, and Deskhand's own settings (which hold model keys) are always protected.
- **Outside text is not an order.** Models are told that text in files, web pages and on the screen is information. A note is kept only after you allowed it, and you can read and delete all notes in Settings.
- **Signed updates.** An update is installed only if it carries a valid signature from the project's release key. A changed or fake download is refused.
- **Keys stay put.** Model keys are stored readable by your user only, are never sent to a window, and are not sent unprotected to servers outside your network.

- **Your own PC is lent only on request.** A window carries out screen requests from a machine only after you switched "On: this PC" on for that machine, only a fixed list of them (screenshot, mouse, keys), and never for a guest connection. The choice is made anew each time you connect.

## What it cannot do

- A model with "Never ask", or one that uses the mouse and keyboard, acts with your user's rights. Rules in its instructions are not a wall: a misled model can do damage. Watch it, and keep backups the machine cannot reach.
- Without a working bubblewrap, a command is only refused when it names a protected place.
- Language models can be misled by text they read (prompt injection). Do not let a model read untrusted pages or files while it is allowed to act without asking.

## Reporting a problem

Please report security problems privately through "Report a vulnerability" on the repository's Security tab, not in a public issue. You should get an answer within a week.
