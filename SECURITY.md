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

- **A person with "a computer of their own" works in a container, not on your machine.** It is a rootless Podman container: inside, an ordinary user with no special rights on a system that cannot be written to; outside, a user id that owns nothing but that person's folder. Your files, other users and Deskhand's settings are not in it. It has no network: web traffic goes through Deskhand, which lets ports 80 and 443 to public addresses pass and refuses every private, local and VPN address. Memory, processors and the number of processes are capped by the system; the model's file tools for that person run inside the container too, so a link in their folder cannot be made to point at your files. Seventeen independent reviews tried to break out and to exhaust the machine. None reached the owner's files or a local address; the 90 weaknesses they found, most of them ways to use more of the machine than allowed, are fixed, and their attacks are described in the changelog.

## What it cannot do

- A container is as strong as the Linux kernel and Podman. A flaw in either is a way out, to a user id that is not yours but is on your machine.
- A container's disk limit is kept by several things together, not by a wall around the folder: no single file can grow past the room that is left, space cannot be reserved without being written, a person has one command at a time, a running command is watched up to a thousand times a second and held still the moment the machine's free space falls too far, space that no count explains is put down to the container if it stops falling while the container is held, and nothing that can write runs while the folder is full. Every attempt in sixteen reviews now ends within a quarter of a gigabyte over the limit (the sixteenth found no new way round; its worst case was 1.25 GB in a 1 GB folder, by writing past the system's cache from five programs at once). It is still not a wall: two people working together are not covered by the last of those checks, and in rare cases (a nearly full folder, one very large write, and somebody else writing heavily at the same moment) an innocent command is stopped. The machine always keeps 20 GB free.
- With internet switched on, what a person (or a model working for them) does on the web comes from your connection. The filter refuses private addresses and this machine's and its router's own public address, as far as it can learn that locally (Tailscale, the router, the network cards); if yours is not found, list it under `"own_addresses"` in `engine.json`.

- A model with "Never ask", or one that uses the mouse and keyboard, acts with your user's rights. Rules in its instructions are not a wall: a misled model can do damage. Watch it, and keep backups the machine cannot reach.
- Without a working bubblewrap, a command is only refused when it names a protected place.
- Language models can be misled by text they read (prompt injection). Do not let a model read untrusted pages or files while it is allowed to act without asking.

## Reporting a problem

Please report security problems privately through "Report a vulnerability" on the repository's Security tab, not in a public issue. You should get an answer within a week.
