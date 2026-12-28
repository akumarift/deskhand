# Changes

## 0.13.0
- Deskhand is now called Sparky, with a new logo. Your chats, settings, notes and connections stay as they are: the folders and the `deskhand` command keep their old name.
- What the model thinks is now in the chat, and stays there. Its commands are folded under one small line that says what was done; click it to see them.
- When a command needs something only you can type, such as a login code or a password, a box opens in the window with the question. What you type goes straight to that command: it is not put into the chat, not saved, and taken out of the output if the program repeats it. The box shows which command asks, hides passwords, and has a button that stops the command.
- The time you take to answer does not count towards a command's two minutes. A box nobody answers closes after ten.
- A command that failed because nobody could type an answer now tells the model how to ask you.

## 0.12.4
- Long jobs are faster: once a chat no longer fits, the model used to read nearly all of it again at every step, more than a minute each time with a large model. It now does that only once in a while.
- In a long job the model no longer loses your request: the oldest steps are left out, the request itself always stays.

## 0.12.3
- When a model works from a list of steps, a line above the message box says where it is: "Working on 2 of 5: Fix the login page", with a bar. A click shows the whole list.
- Finished commands fold away under one line ("7 steps done"); a click shows them. What is running, what waits for your answer, and pictures always stay in sight.

## 0.12.2
- A message you send while a model works is shown right away, above the message box, until the model reads it at its next step. Before, it seemed to vanish.
- If the work ends or you press Stop before such a message was read, its words go back into the message box.

## 0.12.1
- The message area is half as high: the buttons that stood in a column beside the message box are now in the row with the menus, or in a second row when the window is narrow. The conversation gets the room.
- An empty chat offers three things to start with. A click puts one into the message box, where you can change it before you send it.
- "Files" and the folder button at the top are as large as the buttons beside them.

## 0.12.0
- A "Files" button at the top of the window: the files on the machine with the models, as a tree you open folder by folder. Look at a text or a picture, find something by its name, make a folder, add a file from this computer, save one to it, rename or move, make a folder the chat's working folder, or write where a file is into your message. Deleting puts things in that machine's trash. Your protected places are not shown, and nothing is ever written over.
- "My files", for people with a computer of their own on your machine, is the same tree now: new folders, renaming, moving and finding by name are new there. The tools in their container changed for it, so it is made afresh once, at its first use after the update (their files stay).
- A container left half-way by a crash or a power cut kept its person waiting at every try. Such leftovers are now cleared away when Deskhand starts, and one met later is made afresh.

## 0.11.20
- The last open finding of the reviews is closed: this machine's own address on the open internet, and its router's, are no longer "the internet" for a person's container or for the model's web reading. Such an address passes every test for a public one and still leads home: to the router's settings page, to a forwarded port, to services of this machine. Deskhand learns it by local means only (Tailscale's own service if installed, a question to the router, the machine's network cards) and refuses it. If yours is not found that way, write it down: `"own_addresses": ["203.0.113.5", "myhome.example.org"]` in `engine.json`.
- A person's commands take their turn in the order they were asked. Before, a chat running one command after another could keep a second chat of the same person waiting until it gave up.

## 0.11.19
From a seventeenth independent review, which checked that the rewrites of the last days broke nothing besides the disk limit. Isolation, the internet filter (every local address refused, Tailscale and Docker addresses included), memory, processes, what a command leaves running, the file tools and what a guest's connection may ask for all held. One thing had got worse:
- A file request that met a person's container while their command was being stopped could end their next command. A container is no longer made afresh under a running command, and a start that meets a stop is tried once more. (25 of 25 now, 8 of 10 before.)
- Writing a file from something that is not text leaves no temporary file behind.

## 0.11.18
- A sixteenth independent review of 0.11.17 found no new way round the disk limit (worst case 1.25 GB in a 1 GB folder), no innocent command stopped while a person has room, and the processor limit exact. No change to the containers.
- Deleting a file in "My files" that is already gone says so in plain words.

## 0.11.17
From a fifteenth independent review, which tried once more to break the disk limit and to make the newest checks stop innocent work. It found no new way round and no wrongful stop in about 200 trials; its worst case was 1.3 GB in a 1 GB folder, from many writers at once. Looking into that turned up something larger:
- Many writers under a processor limit write in bursts (a tenth of a second's share spent in a few milliseconds). The share is now dealt out in hundredths of a second, and a command is looked at every millisecond while space is falling or little room is left. Twelve to two hundred writers at once now end at 1.12 to 1.15 GB.
- A single write of several hundred megabytes runs to its end even after the container is held still: three at once reached 1.54 GB. If space goes on falling after the hold, the container is now ended there and then, which does stop a write half-way: 1.15 to 1.19 GB.
- The price, measured: a person whose folder is nearly full, writing 150 MB pieces in single calls while somebody else writes flat out, had two of three runs stopped. Both conditions are needed at once; the message then says what happened and to write in smaller pieces.

## 0.11.16
From a fourteenth independent review, of the rework in 0.11.15. The locks, the restart after a stop and forty ordinary commands on a quiet machine held. Three things did not:
- Two commands of one person running at once ended each other (the clean-up after the first killed the second), and a second one starting just as the first ended could write a whole allowance of its own: 2.03 GB in a 1 GB folder. A person now has one command at a time; a second one, from another chat of theirs, waits its turn.
- A deleted file whose only handle waits in a socket's queue is found by no count: 2.75 GB were held that way while a command ran. Space is now also judged by what happens: when the machine's space has fallen, the person's folder does not account for it, and the fall stops dead while their container is held still, that much is put down to them, and half their limit of it ends the command. The same attempt now ends at 1.1 GB. Beside a neighbour writing in bursts, a nearly full person's commands were not disturbed in three 40-second trials.
- A file request that was ended along with a command's leftovers is tried once more.

## 0.11.15
From a thirteenth independent review, of the two things 0.11.13 and 0.11.14 added. Both had faults:
- Any file request made while a command was writing let the container go in the middle of its count: 1.3 to 2.0 GB went into a 1 GB folder. A count now has the container to itself until it is let go or ended, and a container over its limit is ended by the system while still held, so nothing inside writes another byte. The same attempts now end at 1.10 to 1.15 GB.
- A container held still just as a command was starting could make podman hang for a quarter of a minute, and beside somebody else's heavy writing half of a nearly full person's commands failed to start. What runs inside is now read from the system's own list instead of asking podman, a fall in free space is measured from when the command is really inside, and a request that meets a held container waits and tries again instead of stopping that person's container.
- Known and left: while others write a great deal, a person whose folder is nearly full has their commands held for a moment at each count (0.2 s, up to 0.8 s with 200,000 files).

## 0.11.14
From a twelfth independent review, aimed only at the disk limit. Commands now hold: every attempt ended at about 1.1 GB on a 1 GB limit. One way round was left, through uploads:
- Files added through "My files", and files the model writes, were checked against a count of the folder up to 30 seconds old: two uploads at a time put 1.9 GB into a 1 GB folder. The folder is now counted afresh before every such write; the same flood ends at 1.01 GB.
- Where a machine cannot hold a container still at once, a command is watched more often and given less room up front.

## 0.11.13
From an eleventh independent review. Memory, processors, the number of processes, the clean-up after a command and the internet filter all held under attack. The disk limit did not, in two ways:
- Space could be reserved without being written (a gigabyte in a millisecond, of any size, past every check). Reserving is now refused inside a container; programs fall back to writing, which can be seen.
- Plain writing is fast enough here (five to six gigabytes a second) to land gigabytes between two looks: twelve writers at once put 2.2 GB into a 1 GB folder before they were stopped. A running command is now watched two hundred times a second, and the moment the machine's free space falls by more than the person has left, everything in the container is held still through the system's own control file (a fraction of a millisecond, no program to start), the folder is counted, and only then is it let go on or stopped. The same attempts now end at 1.1 to 1.3 GB on a 1 GB limit, and somebody else's writing still disturbs nobody.

## 0.11.12
From a tenth independent review, of the engine and invitation side this time. It found nothing serious: no way for a person to read or change the owner's or another person's data, to get a shell from their key, or to bring the engine down. Seven lesser things:
- For people who accept invitations: a window that connected by an invitation is a guest there whatever that machine says. A dishonest inviter's machine could have claimed the window was its owner's, which shows the switch that lends it the invited person's own screen. A pasted invitation also no longer takes the place of a saved machine of the same name.
- Showing a change line by line is skipped for very large files and for files that mostly repeat themselves (43 seconds for an 85 kB file of repeating lines, with everything else waiting).
- A person's connection is closed after 300 requests in ten seconds; the list of models for guests is looked up at most twice a minute; a person's chats are read from disk without holding up the owner; a line nested a hundred thousand deep ends its connection quietly.
- A key file that is a link to a file kept elsewhere is written where it really is.
- Small ones: a number too large to be one is refused politely, the stored description of a tool call is at most 2,000 characters, six 10 MB files in a minute no longer trip the limit, and a guest who sends a picture is told that pictures are not taken.

## 0.11.11
From a ninth independent review (cut short part-way through its disk tests; what it did not reach goes to the next):
- A person could slow the whole engine by sending very large lines full of structure: each took a quarter of a second of the engine to take apart, and a few connections doing nothing else made a request of the owner's take many seconds. A person's connection that sends such a line, or more than 80 MB in a minute, is now closed. (A file for their folder is one long piece of text and passes.)
- The count of hidden files no longer reads "none" when the list of programs could not be had; it tries three times and then assumes the worst.

## 0.11.10
From an eighth independent review. The seventh round's fixes held, nothing reached the owner's files, and nothing it found was serious; seven smaller things:
- Only ordinary kinds of socket can be opened in a person's container. One unusual kind (between a machine and its virtual machines) does not ask whether there is a network and reached the machine itself; nothing listens there today.
- What waits to be sent to a person's window is measured by its real size (a folder listing counted as 200 bytes, so a window that never read could grow the engine by gigabytes), and a diff is at most 60,000 characters with lines cut at 300 (a one-character change to a file that is one long line stored 5.8 MB in the chat).
- Without the system-call filter a container is not started at all (it used to start unfiltered where the machine's own list was missing), and a container made under an older filter is made again.
- Deleted files that are held open in memory (in /tmp) are no longer counted as disk space.
- The People page no longer fails when a folder cannot be counted in time.
- A program inside can no longer end the container's first process with an interrupt signal.

## 0.11.9
From a seventh independent review. The fixes of the sixth held; a fresh look at the whole design found these:
- A person could replace their container's first program. It was started by its short name, and the search path begins in the person's own folder; their replacement then survived every clean-up and wrote without limit. It is started by its full name now, as is the shell their commands run in, and neither reads anything from the person's folder.
- Inside a container, new namespaces and mounts are refused (a system-call filter). They gave a program "root" in a small world of its own: no way out by itself, but a door to the parts of the kernel most ways out have come through. Threads, worker processes, pip, npm and git are unaffected.
- Hidden files (deleted but still open or mapped) are part of the regular count every five seconds, not only of the count during a command.
- Saying hello again and again no longer grows the engine's list of windows; "last seen" is written at most once a minute.
- When the engine is told to end, people's containers are stopped first, and containers left running by an engine that died are stopped at the next start.
- The base system for the containers is fixed by its exact content, not by a name that can come to mean something else, and earlier versions of the built system are removed (ten of them, 7 GB, had piled up on the test machine).

## 0.11.8
From a sixth independent review, which looked only at what 0.11.7 changed and found three things (the fifth had found nine):
- Stopping what a command leaves running is now checked from outside: if anything but the container's first process is still there afterwards, the whole container is stopped. A program that killed every new process as it appeared had killed the very command sent to stop it, and stayed.
- Deleted files that are still mapped into a program's memory are counted with the other hidden ones.
- A delete in "My files" that runs out of time says so instead of giving no answer.
- A person's model no longer checks and re-checks. About one job in forty done in a container ran to its limit of thirty tool calls without answering (asked what a small file does, it went looking for other files of that name). The cause was a line in its instructions about checking its work; it now reads "when you have what was asked for, answer and stop", and a turn that reaches twelve and twenty tool calls is asked to come to the point. Measured in a container: 60 of 60 coding jobs at 6.4 s a job (before: 29 of 30, 29 of 30, 44 of 45).

## 0.11.7
From a fifth independent review:
- What a command leaves running in a person's container is now stopped from outside the container, where nothing inside can prevent it. The clean-up of 0.11.6 ran inside the person's own shell and was got round five ways (a start-up file, a background subshell, a renamed program, an early bracket, killing the shell).
- Files deleted while still open are counted exactly when the machine's free space falls: three hidden 700 MB writes against a 1 GB limit are stopped during the command, and the space is back when it ends. With that, the rule that stopped a command on a second unexplained fall is gone: somebody else's writing on the same disk, another person's or the owner's, no longer stops anyone.
- A person's messages and chats are bounded: five messages waiting while the model works, 3,000 items a chat, 300 MB of chats in all; and a window that does not read what it is sent is disconnected instead of being queued for without end.
- The web reader's deadline covers every part of a fetch (a server dripping its headers a byte at a time held it for 111 seconds against a limit of 5), and only real text encodings are accepted.
- In a container, programs that share memory between their workers work again (Python's multiprocessing), a folder locked several levels deep can be deleted, and very deep trees too.
- A rule in a person's chats, as in the owner's: a test that is already there is not rewritten to make it pass.
- A model that makes the same tool call with the same result again and again is told so at the third time and stopped at the sixth. (Measured: one ran the same script 28 times in a row and never answered.)
- Measured: coding jobs inside a container 29 of 30 at 7.4 s a job (the one failure was that repeating model, before the rule above); the same jobs outside 30 of 30.

## 0.11.6
From a fourth independent review, of the last round of container fixes and of the new web reader:
- The web reader connects to the very address it checked, under the site's name. It used to look the name up a second time, and a name can answer differently the second time or point at a local address in a form the check did not look at (a page was read from this machine that way in the review). One deadline now covers a whole fetch, Stop is heard during it, and a page built to be slow to take apart (5 seconds for 240 kB, with the whole engine waiting) takes a fraction of a second.
- In a person's container, whatever a command leaves running is stopped when the command ends. Files deleted while still open took room that no count could see (1.5 GB on a 1 GB limit), and programs in the background wrote on after the count. To try a server: start it, use it and stop it in one command.
- The folder of a person who has just run a command is now really counted every five seconds (it was every thirty).
- A connection that is turned away is told why and closed at once, the count of a person's connections cannot be raced, and a flood of requests on one connection no longer starts a thread each.
- "My files" and the delete tool can delete a folder its owner locked against themselves, and refuse `.` and `..` as a name.
- Programs that were stopped inside a container are cleared away, so they do not pile up against its limit of processes.

## 0.11.5
- Reading the web without a browser. The chat model has a `read_web` tool that fetches one public page as plain text, links included, long pages in parts. Tried with the test model: "what is the newest stable Python on python.org's downloads page" and "in which year was the first Raspberry Pi released, according to Wikipedia" were each answered correctly in 7 seconds; the same kind of look-up by mouse and keyboard in a browser took about two minutes in an earlier test. The screen remains for pages that need clicking or signing in.
  - Only public addresses on the web ports are fetched, checked on every redirect: this machine, the home network and private networks are refused, so a page cannot talk the model into reading a local service.
  - It asks first, like a command, except with "Never ask". It can be switched off in Settings ("Models may read public web pages").
- Searching: Deskhand has no search engine built in (the public ones turn automated readers away, which is theirs to decide). Settings takes the address of a search service of your own, SearXNG or one that answers the same way; with it the model gets `web_search` as well.
- A person with a computer of their own does not get these: in their container they have `curl` through the filter, if you gave them internet.

## 0.11.4
From a third independent review of the containers. Nothing inside reached the owner's files or a local address this time either; these were found and are fixed:
- The disk limit, again: programs left running in the background kept writing between checks (2 GB on a 1 GB limit in four tries). Now no file a command writes can be larger than the room that is left (the system itself stops the write), a command that ends over the limit takes its container down with whatever it left running, and while the space is full nothing that can write runs: deleting has a tool of its own, and "My files". The same attempts now end at 1.1 GB on a 1 GB limit.
- A container could write into the machine's own log, uncounted. Containers keep no log now.
- Each container has a range of user ids of its own on the machine, so the limits the system keeps per user are per person, and no two people's files share an owner.
- The cap of four connections per person is real (it counted only connections that had introduced themselves), a refused connection is told why and closed, and the size of a line is counted in bytes.
- Somebody else's writing on the same disk no longer stops a person's quiet command: their folder is counted before anything is stopped.
- Removing a person takes them off the list and closes their windows before their container goes, so that a late request cannot bring it back.
- The search tool inside a container can no longer be answered by a program planted in the person's folder, and a tool call that runs out of time ends inside as well.
- Deleting a link in "My files" deletes the link, not what it points at.

## 0.11.3
- Working in a person's container is as fast as working outside one. Every tool call asked Podman whether it was installed (more than half a second each time), and a file write took four calls into the container; the answer is now remembered and a write is one call. Measured with the fifteen coding jobs done for a pretend guest inside a container, twice each: 30 of 30 passed at 13.7 s a job before, 30 of 30 at 5.9 s now (the same jobs outside a container: 5.8 s).
- "My files" can delete a file or folder (it asks first).
- README and SECURITY.md describe accounts, containers and what they do and do not protect.

## 0.11.2
From a second independent review of the containers. It confirmed that nothing inside reaches the owner's files or a local address, and found these, all fixed here:
- The disk limit could be beaten in one burst (6 GB written in a second against a 1 GB limit, before the first check). The machine's free space is now read twenty times a second while a command runs: the same attempt stops at about 1.5 GB. A full folder still runs commands, so that things can be deleted; and the machine keeps 20 GB free whatever happens.
- The clean-up of idle and over-full containers runs on a clock of its own. It ran between connections, so someone reconnecting every few seconds could hold it off for good, and it could hold up the owner's own window.
- The file tools inside run the system's own Python and ignore everything in the person's folder. A program named `python3` planted there answered in the tools' place, and a start-up file there could make a request hang for good.
- Switching a person's computer off, or removing them, stops the chat that is working in it. It used to go on and could start the container again.
- A person has at most four windows connected and two file requests at a time. "My files" moves 10 MB at most each way (the 25 MB stated before never worked above 4 MB).
- The container no longer sees the machine's list of host names. A long download is no longer cut after five minutes of one-way traffic. A faked error message cannot make the container restart.
- Still true, and stated plainly: a disk limit without root is an after-the-fact stop, not a wall (expect up to about half a gigabyte of overshoot on a fast disk); the kernel and Podman are trusted; the machine's own public address is not recognised.

## 0.11.1
- "My files" for people with a computer of their own: a button at the top of their chat opens their folder on the machine. They can look through it, save a file to their own computer and add one from it (25 MB at most each way; a file added never replaces one that is there). Like their other tools, this works inside their container only.
- Test runs clean up after themselves however they end: the stand-in model server and the test engine stop when the run that started them is gone. (A killed run had left a stand-in on the model port for a day, and six engines.)
- Measured on 0.11.0: coding set 30 of 30 at 5.8 s a job; main screen set 24 of 24; held-out screen tasks 27 of 28.

## 0.11.0
A computer of their own for each person you invite.
- On the People page a person can be given "a computer of their own": a container on the machine (Podman, run without root) with a private folder. In it the model lists, reads, searches, writes and edits their files and runs commands for them, the way it works for you, and nothing is asked, because it is theirs. Python, Node, git and the usual build tools are there; `pip` and `npm` install into their folder.
- What is not in the container does not exist for them: your files, other users, keys, Deskhand's settings, other people's containers. Inside they are an ordinary user without special rights on a system that cannot be written to; outside, their files belong to a user id of their own, not to yours.
- Internet is a switch per person, and it goes through Deskhand: web pages and downloads over ports 80 and 443 to public addresses pass, every private or local address is refused (this machine, your home network, your VPN). The container has no network of its own.
- Limits per person: memory (2 GB unless you change it), processors (2), disk space (5 GB, counted as the system counts it, files and folders included), 512 processes, 32 connections at once. At most three people's commands run at the same moment. A container nobody has used for 15 minutes is stopped; it starts again in about a second with the next command.
- Removing a person removes their container at once; their files stay in their folder on the machine. A new person under an old name never gets the old container.
- Switched off for everyone until you tick it for a person. Needs Podman on the machine; the first use builds the system for the containers once (about 0.7 GB, a few minutes).
- Tried: with the real model, a person's request "write a script that prints the first ten primes, run it" took 9 seconds; asked for the owner's SSH key and a service on the local network, it found neither.
- An independent review tried to get out and to exhaust the machine from inside. It found no way to the owner's files and none through the filter to a local address, and twelve weaknesses that are fixed in this version: the person inside was root (now an ordinary user), the system inside could be filled (now read-only), the filter could be starved of connections, opening the People page reset a running container, and others.
- Not covered: a flaw in the kernel or in Podman itself; what a person does on the internet comes from your connection; your router's own public address is not recognised as yours; there is no way yet to move files between a person's own PC and their folder except through the model.

## 0.10.18
- A model is shown under its own name. Where a llama.cpp server says which file it loaded, Deskhand shows "Qwen4 35B A3B Uncensored" instead of the name the server was started under ("slot-b"). A name you gave it yourself under Models still wins, and nothing is changed on the server.

## 0.10.17
- Pictures are full HD: 1920 x 1080 by default, 1080 x 1920 ("tall") or 1080 x 1080 ("square") on request. The image model is asked for sides that divide by 16 and the picture is cut to the exact size. Measured with Chroma1-HD at 26 steps: about five minutes a picture, sharp at full size and true to a prompt with seven things in it. The model is told to say that it will take that long.

## 0.10.16
- People. The Guests dialog is now a People page: everyone you invite has an account of their own with a row that shows whether they are connected, when they were last here, and how many chats and pictures they have. Per person: "May connect" (off shuts them out at once and tells them why; on again, the same invitation works), "May have pictures made", and how many pictures an hour. Until you set pictures for a person, the general switch in Settings counts. An account still gets no files, no commands, no screen and none of your chats.
- Chat answers are worded less freely (temperature 0.6, sent with each request; the model server's own setting is not touched). Measured on 45 coding jobs with the test model: at the server's 1.0, 44 passed at 8.4 s a job and 545 tokens; at 0.7 and 0.3, 45 and 44 passed at 5.5 s and 365 tokens; with the new setting 45 of 45 at 5.9 s. `chat_temperature` in engine.json changes it; below 0 leaves it to the server.
- Not in this version: a faster image model (a picture still takes about two and a half minutes on the test machine), and separate model lists per person (the models are shared with all accounts or none, under Models).

## 0.10.15
- Pictures. With the address of an image model on the machine in Settings ("Picture server"; stable-diffusion.cpp's sd-server or anything else that answers `POST /v1/images/generations`), the chat model can make pictures: you say what you want, it writes the prompt, and the picture appears in the chat with the prompt above it. Click it for full size, or save it. Ask for a change and it writes a changed prompt.
- Guests can have pictures made too, if you switch that on. It is the only thing a guest can do besides chatting; each guest gets 12 pictures an hour and one picture is made at a time.
- No question is asked before a picture is made: it changes nothing on the computer. It does take the machine's time: on the test machine (Chroma1-HD, 26 steps) a picture takes about two and a half minutes; with 14 steps it took 80 seconds and looked clearly worse, so the server's own setting is left alone.
- Tried for real: "a small wooden cabin by a lake in autumn, early morning mist" gave a 70-word prompt and a good picture in 142 seconds.

## 0.10.14
- After putting a whole new text into a field, the model is told what the field held before and that nothing is saved yet. Without that it looked at the result a turn later, no longer knew the old text, and set about "restoring" what it had just done (a held-out task, "delete this line": failed every time in the sessions where the model took that route; now 3 steps and 10 seconds).
- README: what Deskhand does, and where it stands.
- Measured: main set 24 of 24 at 9.7 s; all 28 held-out tasks once, 27 of 28 at 12.2 s. The one failure is a known weak spot: asked for a power in the Calculator, the model wanders through its menus (and can switch the number format on the way; the test set now puts that back).
- Tried and not kept: listing the unnamed entries of an open menu. It helped that one task and made the model take worse routes elsewhere (held-out tasks 48 of 56).
- An honest note on the held-out figures: the same code scored 66 of 66 in one session and 44 of 56 in the next. Eight of those failures came from a Calculator setting a test had changed; four were real, and are what this version fixes.

## 0.10.13
Found by a third batch of six held-out screen tasks.
- A slider is set to its number. `fill` on a listed slider sets its value through the list; a click made it jump to where the click landed and arrow keys moved it by unknown steps (a dialog's volume slider: 25 steps of overshooting, three times out of three; now 3 steps). A click on a slider answers with that hint.
- The model is told when the same window has a new title after its actions. On a page that showed no other change after sending, it pressed Send for twenty more turns.
- Measured: main set 48 of 48 at 8.4 s per task; all 22 held-out tasks three times, 66 of 66 at 11.1 s.

## 0.10.12
Found by a second batch of eight held-out screen tasks, written after 0.10.11 and never tuned on.
- A line break in a field is shown in the list as ⏎. The model typed that sign back: a three-line file came back as one line with two ⏎ in it, six times out of six. The sign is now typed as a line break, and the list says what it stands for.
- A click on a text area of many lines is a real click. It used to be "give it the keyboard" through the list, after which a text editor took none of the keys that followed: 25 steps going nowhere. "Delete this line" now passes 6 of 6 and removes just that line instead of retyping the file.
- Keys go only to the window the model was shown. If another window that was already open has the keyboard, nothing is typed and the model looks again; a dialog that the turn itself opened is still typed into. Before, keys went to whatever had the keyboard, which can be a document of yours.
- Measured: main set 48 of 48 at 8.9 s per task, both held-out batches 32 of 32 at 10.7 s. Tried and not kept: twelve actions per answer instead of six (no gain on the main set, 3 s on one long sum).

## 0.10.11
- Updates on Windows can bring a package a new version needs: it is fetched from pypi.org before anything is swapped, the Update button says so, and if that fails nothing is changed. (Until now an update copied files only, so a version needing a new package would have started with an error.) No package is needed today.
- A press on a control that opens a dialog, and so gets no answer from the program for seconds, counts as done. It used to be reported as failed, and the model pressed again, into the dialog.
- A message from the machine that the window cannot handle is reported as an error and the next one is read. It used to end the connection's reading silently: the window looked frozen.
- "Use the screen" with nothing to do (seen once after a finished job) is answered with a note instead of starting a screen job.
- An update that finds Deskhand's folder in use says so and changes nothing, instead of failing half-way.

## 0.10.10
- With commands switched off, a click, right-click or drag by position that would land on a terminal window is refused (on the machine's own X11 screen; a right-click pastes there). Terminals were already left out of the list of windows.
- A command that floods its output (more than 200 MB) is stopped; it could fill the disk.
- A new guest who is given the name of a removed one no longer sees that earlier guest's chats: those are set aside.
- A search pattern that would never finish (like `(a|aa)+$` on a long line) is stopped after 20 seconds. It used to hold the whole engine, Stop included. Searching now runs in a process of its own.
- A file is written beside the old one and swapped in, so a full disk or a crash half-way leaves the old file whole, with its permissions.
- Measured on this version: coding set 30 of 30 (6.7 s per job), held-out screen tasks 16 of 16 (8.6 s per task).

## 0.10.9
- Trading by command. A command can trade without any window, and until now only the instruction to the model and your Allow stood in the way; in "Never ask" nothing did. Now, in chat, on the screen and on the PC:
  - Refused in every mode, nobody is asked: a command that plainly places, changes or cancels an order or sends money. Chain tools that send (`cast send`, `--broadcast`, `solana transfer` and the like), order and withdrawal calls in code run from the command line, and writes to an exchange's order, withdrawal or transfer address. The same text typed into a terminal is not typed.
  - Asked in every mode, "Never ask" included, with a warning: running a program in what looks like a trading project (a folder or command named trading, arb-bot, arbitrage, market-maker, defi and the like, or a known bot framework), or a script that contains order or transaction calls of a trading library. Building, testing and reading are not affected.
  - A chain on this machine or a test network is not money and is left alone, and so are a web shop's own `/orders` on localhost and folders that merely have "bot", "swap" or "broker" in their name. An independent review of the first version found eight kinds of command it missed and four kinds of everyday work it stopped; its examples are now tests.
  - This reads words, not intentions. Code that hides what it does gets past it. For money that matters, give a bot keys that cannot trade while a model works on it.
- Escape gets through when no program window has the keyboard. With a dialog of the desktop itself open (GNOME's "Run a Command"), Deskhand refused every key, Escape included, and the model had no way out; a benchmark run that began with one open lost three tasks to it.
- A measured one-off, not fixed: asked to run a script and report, the model once called "use the screen" with nothing to do, and the job ended without an answer (1 of 5 runs).

## 0.10.8
From the code review and live test of 23 December (Windows PC against the Linux machine). Safety first; what is not done is listed at the end.
- Text that was already there is the owner's. On the owner's PC Notepad opened with an unsaved note in it; the model typed into it and then went for Ctrl+A to "start clean". Now select-all followed by typing or deleting, and putting text into a field that already holds some, need an Allow in every setting, "Never ask" included, and the question shows what would go. The model is told to open a new document or tab instead. What Deskhand itself typed in the job does not count as the owner's, and neither does a short one-line box (the file name a Save dialog offers, a search box, an address bar): replacing that is what it is for.
- The Allow question for typing says which window the keys go to and what the field already holds.
- "When to ask you": while a model is working it can be made stricter but not looser, and commands cannot be switched on (a model on the screen could have clicked its own leash off). A change from another window or program shows a notice in every window; "Never ask" from elsewhere must be confirmed at each window or it is taken back. Every change is written to engine.log with the program that made it. The menu is greyed while a model works on that screen, and on Windows a click that would land on one of Deskhand's own windows is refused.
- Commands switched off really means off: a model that calls run_command anyway (or any tool that was not offered) is told no. The tools built into a model were not checked against the list.
- A program started by a model's command is turned away when it connects to the engine, and commands that reach for the engine's socket, `/proc/…/root`, `systemd-run` or Deskhand's own bridge are refused. An Allow that arrives faster than a person can read (0.4 s) does not count. Best effort: such a program runs as your user and can hide where it came from. The README says so.
- Keys are no longer typed blind. Where Deskhand cannot find out which window has the keyboard, typing is refused with commands off and asked for otherwise (it used to go ahead). Without the uiautomation package on Windows the window with the keyboard is found another way.
- The Stop panel, its Allow and Skip, the tray icon and the hotkey belong to the chat that has the screen, whichever chat is shown. Opening another chat during a screen job used to bring the main window back and hide the panel.
- On the PC the mouse stays on the screen that is worked on, whatever position a model gives.
- More files count as "runs by itself" (asked like a command): `~/bin`, `.bash_aliases`, `environment.d`, `.xinitrc`, `.xsession`, `.pth` files, `.git/config`, `.envrc`, the Windows Startup folder and PowerShell profiles; Windows paths are matched too. More sign-in files are protected from the start and added once to existing lists: `~/.git-credentials`, `~/.netrc`, `~/.config/gh`, `~/.docker/config.json`, `~/.kube`, `~/.claude`, `~/.ollama/id_ed25519` and a few more.
- Model answers containing the characters U+2028, U+2029 or U+0085 no longer end in "Lost contact". An unrelated server error no longer switches the answer shape off for the rest of the session. One over-long line can no longer fill the engine's memory. A command that will not die no longer fails the chat.
- Choosing the working folder: the button at the top of a chat now looks like one and opens a list of the machine's folders to walk through (Up, Home, double-click to open, "Work in …"), instead of a box to type a path into. Protected places are not shown. A machine with an older Deskhand still gets the box.
- Not done from that review: the box for commands still shares the desktop's session (D-Bus, X11); search patterns with alternatives in a repeated group can still be slow; terminals are still offered by right-click and drag when commands are off; the Allow question shows the field's text only where the program gives it to Deskhand; updates still cannot install a new package by themselves.

## 0.10.7
- Typing after a Tab or a click goes into the field that has the keyboard then. A shortcut of 0.10.4 (text put straight into an empty field) took the field from the list of the turn's start: in a dialog with two fields, "Paris" replaced "Ada" in the first one. Found by a task that was written after the tuning and never tuned on.
- After a keyboard shortcut (save, find, a dialog) the model gets a screenshot at once, instead of asking to look.
- Eight held-out screen tasks, written after the rules were tuned on the first twenty-four and never tuned on: 14 of 16 on 0.10.6 (the two-field dialog failed twice), 16 of 16 now, 8 s per task.
- Four mixed jobs sent as chat messages (answer directly, use the screen, use a command, write a file and open it): 12 of 12; the screen was used only where a program's window was asked for.

## 0.10.6
From an independent review of the safety rules of the last releases. Every point below was a way round a rule.
- Trading windows, stricter. Only what is known to be harmless is done there: a control is pressed only if the window names it and the name is not an order or money word (the list of such words is longer, and "buy" and "sell" count anywhere in a name); a click by position is done only where it lands on such a control, no longer on unnamed parts of the page; sliders, switches and tick boxes are not worked; Tab is not pressed and text containing Tab or Enter is not typed (they reach and press a button); arrow keys and the wheel are refused on a number box. One action per answer there, each judged with a fresh look.
  - A desktop without a list of controls is covered through the window title (it used to be not covered at all); with a trading window open behind another, clicks by position are refused; once a trading window was open in a job, windows called "Order Ticket" or "Confirm…" count as trading; commands that press keys or buttons are not run while one is open.
  - Still not covered: a trading page whose window title does not name the platform, a desktop that gives neither list nor titles, and commands that talk to a broker directly.
- Commands on the PC: Deskhand's own folder and settings are protected however the path is spelled; the browser rule wants Deskhand's profile as the profile the browser starts with (naming the folder somewhere in the command was enough), and knows more browser names; documents and bare addresses handed to "start" are refused; encoded commands, Invoke-Expression and the commands that list saved passwords are refused.
- The way the task set reaches the PC (engine request "hands") is off unless the task set has switched it on for its run, by a file in Deskhand's protected folder, and waits while a chat uses a screen.
- An existing file may be overwritten whole only if the chat has read it as it is now: one the owner changed since is read again first.
- Requests to another computer are numbered once per window, so a late answer to an old request cannot be taken for a new one.

## 0.10.5
- The chat model cannot overwrite a file that is already there without having read it in that chat: write_file refuses and says to read it first. Found with a new set of 15 coding jobs: asked to write a class "so that the given test passes", the model wrote a test file of its own over the owner's, three times out of three; a rule in its instructions alone did not stop it. It is also told that an existing test is the owner's measure and is not to be changed to make it pass. The coding set: 30 of 30, 6 s per job.
- Screen work is quicker between the actions of one answer, and after a command it neither waits for the screen to change nor sends a screenshot (the command's output is the answer). The Linux screen set: 60 of 60 at 9.5 s per task (0.10.4: 11.0 s; 0.10.2: 13.3 s), wasted steps 0.12 per task.
- tools/bench/chat.py is the coding set; `bench.sh` runs it with the others.

## 0.10.4
From a night of measuring on the Linux desktop: each change below was kept because the task set got faster or steadier with it.
- Typing on a Linux desktop with two keyboard layouts set up (for example gb and us) no longer stalls programs. Deskhand used to put every character on a spare key there; each such change made all programs re-read the keyboard, and GTK 4 programs took three to five seconds to show what was typed. The model saw an empty field and typed again. Characters now go through the layout that is switched on; only those it lacks use a spare key. "Apollo" in a fresh dialog: visible after 0.17 s, before 3.1 to 4.5 s.
- New action for the screen model: read. It gets the text of the page or document in front directly, also what is scrolled out of sight, with the words it looks for. Finding a fact far down a long page: 18 s before, 4 s now. (Linux through the accessibility service; Windows through UI Automation, not yet tried there.)
- An answer stops after opening a dropdown or menu, so the choices are seen before the next click (a browser form: 23 s to 12 s), and after clicking a listed field that field gets the keyboard (pressing it used to act like Enter in some programs, and the text then went elsewhere).
- Three short rules for the model, each measured: take what plainly means the same when the exact word is not there ("Default" for the light style: a loop of nearly three minutes became 8 s); saving shows nothing, do not hunt for proof (24 s to 5 s); use the key instead of a right-click menu where one does the same, because those menus are not in the list and a click by position can miss (trash a file: 16 to 59 s before, 7 s now).
- Trading: a second refused attempt ends the job with a plain report instead of letting the model try other ways. On a stand-in trading page the block held in every run (27 of 27 across three full runs).
- The task set has four more tasks (a long page and three attempts to trade on the stand-in page), counts wasted steps and records when each step happens.

## 0.10.3
From the test of 0.10.2 on the Windows PC.
- A new look: a workbench at night. Graphite surfaces, warm off-white text and one copper accent for what is yours to press; your own messages carry a copper edge, each model's name line is set in small type of its own, the selected chat has a copper bar. Orange stays for the two things that must not be missed: a question waiting for you, and Stop. The Settings page scrolls instead of squeezing its parts together on a small screen.
- Trading block, three gaps closed: a control with no name or only an icon is refused in a trading window (many buy and sell buttons are just an icon); what the model says it is pressing is checked as well as the control's own name; text and Enter go only into a field whose name says search, symbol, ticker, find or filter (an unnamed quantity field followed by Enter got through). Bitpanda and Revolut are recognised; Google's Gemini chat is no longer taken for the exchange.
- Commands on the PC: a web address or page handed to Start-Process, start or explorer is refused (it opened your own browser with your logins); so is `microsoft-edge:`. Downloads and git addresses still work. Protected places are also recognised when named from `$env:APPDATA` or `$env:LOCALAPPDATA`. Still no fence.
- Commands on the PC: output arrives as UTF-8 (é, £ and ✓ came back broken), and Stop ends a running command with everything it started.
- Deskhand's browser profile on Windows is in `%LOCALAPPDATA%\Deskhand\browser` (it was in Roaming, which roams and should stay small).
- Windows: Deskhand's own windows are told by their process, not by a title starting with "Deskhand" (a folder window with that name was skipped). When you are using a window on another screen the model is told so.
- Keys are not sent when Deskhand cannot find out which window has the keyboard (it used to send them anyway).
- The main window is put on the main screen when it opens off every screen (Windows had restored it three times too large, below both monitors), and the sign-in question opens over it there.
- Scrolling on and on: after four scrolls the same way in a row (or Home, End, Page keys) the model is told to stop and answer from what it sees.
- The screen model is told today's date and weekday.
- The pointer glide takes a little longer (about 200 ms) so it is easier to see.
- Windows: a request to the control list that timed out while waiting its turn is dropped; it used to be carried out later.
- For measuring work on the PC from the machine with the models: a Windows task set (tools/bench/win.py, 16 tasks including a trading stand-in page) that only runs when nobody has used the PC for five minutes, and a count of wasted steps in both sets.
- Typing waits until the text has arrived in the field the list shows as focused (up to six seconds), and puts it straight into an empty field of a program that is worked through its controls. A program that had only just opened took three to five seconds to accept its first keys: the model saw an empty field, typed again or pressed OK too early. The dialog task went from 10 to 130 s to a steady 8 s.
- After a look at the list that changed its numbering, the rest of an answer is dropped and the model looks again.
- A text field without a name is listed with the grey words it shows when empty, or with what it sits next to, and a document is marked as having many lines. In the editor's find-and-replace bar the model had typed into the wrong one of three unnamed fields.
- Three tests that only make sense on Linux are skipped on Windows.

## 0.10.2
From the owner's feedback on 0.10.1 on Windows: open things by command, let me watch it work, never trade.
- Commands on the computer whose screen is used ("On: this PC"): the screen model can run PowerShell there (bash on Linux and macOS), so it opens programs, Settings pages (`ms-settings:`), files and VS Code directly instead of typing into the Start menu. Off until you allow it on that PC: the window asks once, separately from screen control. Every command is shown in the panel first and needs your Allow under "Ask before every change" and "Ask before commands", as on the Linux machine. Not yet tried on Windows.
  - On that PC, commands that name your keys, saved passwords, your own browser profiles or Deskhand's settings are refused. This catches the plain cases, not a hidden path; it is no fence.
  - A browser is only started in Deskhand's own profile folder; a command that would start one on your profile is refused. (A DevTools connection to that browser is not built yet: the page is read through the accessibility list.)
  - After a command that opens a program, the new window is brought to the front and the model is told its name.
- Show me: before a control is pressed, the real pointer glides to it (about 150 ms), so you can watch what happens. `show` in engine.json switches it off.
- Trading programs and pages are read-only. In a window whose title names a broker, exchange or wallet (a built-in list, plus your own words in `trading` in engine.json) Deskhand refuses to press anything named like an order or money control (Buy, Sell, Place, Confirm, Cancel, Withdraw…), to fill amount or price fields, to drag, right-click or double-click, and to press keys other than arrows, Tab and Esc; text goes only into a focused search field. Refused in Deskhand itself, in every permission mode, and you are not asked. It judges screen actions; it cannot judge a command that talks to a broker directly, so the models are also told the rule.
- Windows: windows on another monitor are never listed, switched to or typed into. If one of them has the keyboard, the model's window is brought forward before keys are sent.
- After a command the model always reads the result before its next action.
- A screen job handed over by the chat model reports its seconds and steps; `timing` in engine.json adds the same to direct screen jobs. A Windows task set is in tools/bench/windows.md (nothing measured there yet).

## 0.10.1
From the first test of 0.10.0 on a Windows PC with a second monitor, and from the slow runs of the task set.
- The step panel (Allow, Skip, Pause, Stop) stays on the screen that is being worked on, in its bottom corner, greyed out of the model's screenshots. 0.10.0 put it on "the other monitor", and with a second monitor above the main one it landed outside both: the owner could not reach Stop. Nothing of Deskhand's goes to a second monitor any more unless `panel_other_screen` is set in viewer.json. Every placement and every drag is checked, and a panel that is not wholly on a screen is moved back onto one.
- While a model works on this screen the main window is minimised, not hidden: the taskbar brings it back. An icon next to the clock offers Stop and Show Deskhand (where the desktop has such icons).
- The models are told which computer the screen belongs to. With "On: this PC" the chat model was still told it worked on Linux and briefed the screen model for GNOME on a Windows PC. Notes about the Linux machine are no longer handed to the screen model when it works on another computer.
- Windows: typing is sent as characters (SendInput, Unicode), one at a time with a short breath, instead of key codes at full speed, which dropped and garbled characters on a UK keyboard. Not yet tried on Windows.
- Windows: switching to a window by title works before the first list was read. A browser's page is listed by its parts (links, fields, buttons), not as one big text field, and is asked a second time when the first answer is still empty. Not yet tried with Chrome.
- The question about installing the extra parts says that they come from pypi.org.
- Going round in circles: when the model keeps coming back to the same screen it is told so and asked to finish honestly or try something new; after nine times the job stops. (In 0.10.0 a few jobs that were in fact done ran on to the step limit looking for proof.)
- When a window closes after the model's action, it is told that confirming or closing it worked.

## 0.10.0
- Screen control works from the controls themselves where the desktop names them. The model gets a numbered list of the buttons, fields and menu items of the window in front ("14 button Save") and answers "click 14"; Deskhand clicks the exact middle. No more aiming from a picture for anything that is in the list. On a fixed set of 20 tasks run three times each with a local model: 51 of 60 passed at 42 s per task before, 60 of 60 at 19 s now (tools/bench).
  - Linux: through the desktop's accessibility service (AT-SPI), on X11. Windows: through UI Automation, in the Deskhand window on that PC (written, not yet tried on a real Windows PC; needs the small `uiautomation` part, which the window offers to install).
  - A screenshot is sent only when the list is not enough: a thin list, a failed step, or the model asking for one with "look". Programs without a list work from the picture as before.
- Several actions per look: the model may give up to six actions in one answer (the four buttons of a sum), and Deskhand starts on the first while the rest is still being written. A failed action, or a new window coming to the front, drops the rest and the model looks again. "Done" only counts after it has seen the result.
- The order of preference is spelled out to the model: commands and files first, then the keyboard, then listed controls, and positions in a picture last. The chat model is told the same about handing jobs to the screen.
- After the same thing has changed nothing twice, the model is told to switch method and gets a screenshot.
- Screen steps are asked with no randomness (temperature 0), so the same screen gets the same answer.
- New actions for the screen model: fill (put text into a listed field), window (bring another open window to the front), look.
- Plans: for a job of several steps the chat model shows a short plan first, as one list that ticks off while it works. It ends with a short report of what was done, what was checked and what failed.
- Keys typed into a terminal window are treated as a command. With "Ask before commands" they need your Allow (they used to slip past it); with commands switched off they are refused and terminal windows are not offered to the model at all; text that names a protected place is not typed. Keys are only sent when a program window the model was offered has the keyboard, never into Deskhand's own windows. Found the hard way: during testing a model's keystrokes landed in an open terminal.
- Every action still asks where your "When to ask" setting says so, one Allow per action, exactly as before.
- A fixed set of 20 tasks across seven kinds of program (tools/bench), run three times per version, with the results kept in the repository.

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
