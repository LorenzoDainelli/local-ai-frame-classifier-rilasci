# Privacy

[← Back](../../README.md) · [Italiano](../it/privacy.md)

**Short version:** your photos, videos, labels, categories and the names of
the people in them stay on your devices. They are never sent to the author,
to GitHub, to the model makers or to anyone else.

## What stays on your computer

- your photos and videos. When importing and browsing, the program only reads
  them. If you approve an enhanced photo or video, the new version takes the
  place of the original, which is moved to an `Originali` folder next to it;
- the library: thumbnails, fingerprints, labels, the category tree, faces,
  bodies and names, the writing read in your photos and their descriptions;
- the AI models, once downloaded;
- your Hugging Face key, if you give one. It is kept in the Windows
  *Credential Manager*, not in a file.

There are no accounts, no analytics, no crash reports sent anywhere and no
advertising.

## When the program connects to the internet

| When | Where | What is sent | What for |
|---|---|---|---|
| first start, and when it prepares a library | `pypi.org`, `files.pythonhosted.org`, `download.pytorch.org` | a normal download request | download the AI engines |
| when you download a model | `huggingface.co`; for two body models also `drive.google.com` and `download.openmmlab.com` | a download request, plus your key to Hugging Face if the model needs one | download the AI models |
| when you set up enhancement | `raw.githubusercontent.com` | a download request | download the model's code |
| at start-up, then every five minutes | `api.github.com` | a request for the list of versions | check for a new version |
| when updating | `github.com` | a download request | download the new version |

Beta versions also have the **Banco prove** (test bench): if you start a
contest between models there, it downloads public photos and videos from
public sites. Yours are never used.

As with any download, these services can see your IP address and that
someone downloaded their files. None of these requests contains anything
about your photos.

Once the engines and models are in place, you can work with the network
cable unplugged.

## The encrypted vault

The vault (*forziere*) is optional. If you turn it on, the database and
the thumbnails are encrypted on the disk with your password, **even while the
program is open**. The original photos stay outside the vault, where they were.
The ones that came from the laptop live in the library and are encrypted.

A few files are unencrypted only for as long as they are needed: files from the
laptop while a job is changing them, files you upload from the browser and files
you prepare for printing. If a job is interrupted, they are encrypted again the
next time you open the program.

If you leave the program alone for a while it locks (after 10 minutes), and
after an hour of being locked it closes the vault again, unless some work is
running. You can
change both times in Impostazioni (Settings). You reopen it with the password,
or with Windows Hello if you have linked it. If the program is shut down
abruptly (a power cut, for example), the library stays encrypted.

Without the vault, the library is an ordinary folder. With the vault on, if
BitLocker (Windows disk encryption) is off on the library's disk, the program
warns you.

**If you lose the password, nobody can recover the library.** Not even the
author: there is no "forgot password", because any way back in would also be
a way in for someone else. Write the password down on paper and keep it
somewhere safe. The original photos in your folders are outside the vault,
so they are not lost. The ones that came from the laptop are inside it: keep a
copy of them.

## The two computers and the phone

- **Other computer**: your work travels in a folder that you copy, for example
  on a USB stick. Nothing travels over the network.
- **Laptop as a screen for the desktop**: photos and pages travel only on your
  home network, over an encrypted link that you pair with a six-digit code.
- **iPhone**: the package for the iPhone app is encrypted file by file and copied over
  the cable. Outside the encrypted part there is no phone name, no count of
  shots and no dates. The iPhone app does not use the internet. It only asks for your
  location, for a diary of when and where you open it: the diary stays
  encrypted on the phone and returns only to your computer, over the cable.
  You can refuse the permission.

## Access from your home network

The window talks to a small server running inside the program, which answers
**only to your own computer**: no other device on your home network can open
the library from a browser. The only other computer that sees it is the
laptop linked through the program, over the encrypted link you approve on the
desktop.
