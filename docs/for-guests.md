# You were invited to someone's Deskhand

A friend who runs AI models on their own computer has given you an account there. This page is for you.

## Getting in

1. Install Deskhand on your computer.
   - **Windows:** download `Deskhand-<version>.zip` from the [latest release](https://github.com/akumarift/deskhand/releases/latest), unpack it to a folder you keep, and double-click `start-windows.bat`. It needs Python 3.10 or newer from python.org (tick "Add python.exe to PATH" when installing).
   - **Linux:** unpack the same zip and run `sh install.sh` in its folder.
2. Open Deskhand, choose **Add a machine**, and paste the invitation text your friend sent you into the box marked "Invitation". Press Save. Nothing else needs filling in.
3. Your computer must be able to reach your friend's machine. Usually that means being on the same home network, or on the same private network such as Tailscale. Your friend will tell you which.

The invitation is a key: whoever has it can use your account. Keep it to yourself.

## What you can do

- **Chat** with the models your friend shares. Pick one in the menu under the message box.
- **Have pictures made**, if your friend allowed it: describe what you want and the model writes the prompt and makes the picture. It appears in the chat; click it for full size or save it. There is a limit per hour, and a picture can take a few minutes.
- **Work in a computer of your own**, if your friend gave you one. It is a private space on their machine with a folder that is yours. There the model can write and change files and run programs for you: ask it to write a script and run it, to build a small website, to analyse a file. A **My files** button at the top of the chat shows your folder: you can save a file from it to your own computer, add one from your computer (10 MB at most), and delete what you no longer need.

## What to know

- **Your chats and files are stored on your friend's machine.** They could read them. Do not put anything there you would not show them.
- **You cannot reach your friend's own files**, and the model working for you cannot either. Your space has no view of the rest of their machine or their home network.
- **Internet in your space** is your friend's choice. If they switched it on, web pages and downloads work; what you do online comes from their connection, so behave as a guest would.
- **Space and speed are shared.** Your folder has a size limit, and a program that would go past it is stopped; when the folder is full, delete something in My files (or ask the model to) before going on. One program runs at a time, a program is stopped after two minutes, and whatever it leaves running is stopped when it ends. Everyone shares the same models, so answers are slower when several people are working.
- **Nothing on your own computer is touched.** Deskhand on your side is only the window. It will never ask to use your screen, mouse or keyboard for a machine you were invited to; if a window ever does ask that, close it and tell your friend.

## When something does not work

- *"This invitation is no longer valid"*: your friend removed the account, or made a new invitation. Ask them.
- *"The owner has switched your account off for now"*: ask them.
- *No models in the menu*: your friend has not shared one yet.
- *It cannot connect*: check that you are on the network your friend named, then try again.
