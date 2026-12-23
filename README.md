# Local AI Frame Classifier

**Sort your photos and videos with AI, entirely on your own computer.**

**[⬇ Download for Windows](https://github.com/LorenzoDainelli/local-ai-frame-classifier-rilasci/releases/download/v2.0.0-beta.328/local-ai-frame-classifier-2.0.0-beta.328.exe)** · version 2.0.0-beta.328 · 91 MB ·
[all versions](https://github.com/LorenzoDainelli/local-ai-frame-classifier-rilasci/releases) · **[Italiano](README.it.md)**

> **Beta.** The program works and updates itself, but it is still being
> tested. The interface is in **Italian**; these guides explain every
> screen in English.

---

## Why

Most photo organisers upload your pictures to someone else's server before
they can recognise anything in them. This one doesn't. The AI models run on
your PC, your library stays on your disk, and nothing you label ever leaves
your computer.

## What it does

- **Imports photos and videos** (HEIC, JPEG, PNG, TIFF, MOV, MP4 and more) and
  **never touches the originals** while doing so. It spots duplicates, pairs Live Photos with their video and
  reads the real date of every shot, time zone included.
- **Learns your own categories.** You build the tree of categories; the
  program studies the shots you have confirmed and suggests labels for the
  rest, always showing *why*: "it looks like these five you already labelled".
- **Fast labelling** from the keyboard, one shot after another, without the
  page ever reloading.
- **Finds people**: it groups similar faces, and when the face is hidden it
  looks at the body and the clothes. You name them, one group at a time.
- **Searches by words**, with AI models that also run locally. It also reads
  the writing inside your photos, the file name and the places.
- **Tells you where you stand**: how much is labelled, how often the
  suggestions are right on *your* photos, and what is worth labelling next.
- **Optional encrypted vault** (*Forziere*): the library (labels, thumbnails
  and the rest of your work) is encrypted on the disk with your password, even
  while you use it. If you
  leave it idle it locks, and after an hour of being locked it closes the vault
  again.
- **Dispositivi › Altro computer** (Devices › Other computer): carry your work
  from one PC to the other on a USB stick. Nothing travels over the network.
- **Enhances photos and videos** up to 4K (you choose 4K, 2K or FHD), locally.
  The original stays untouched until you approve, comparing before and after
  side by side. It needs extra models to download and is designed for an
  NVIDIA graphics card.
- **Retouch and cut**: pixelate faces and areas, remove what you don't want,
  cut videos and join several of them.
- **Your laptop becomes a screen for your desktop**: pair it with a six-digit
  code and browse the library from another room, over an encrypted link on your
  home network.
- **Make it yours**: light or dark theme, orange or white accent, keys you can
  change one by one, and in Aspetto (Appearance) you choose how each page looks
  and moves.
- **Uses an NVIDIA graphics card** when there is one, and works without it.
- **Updates itself.**

There is also **Visore for iPhone**: an app that shows your library without a
connection. The computer prepares an encrypted package and copies it over the
cable; the app is installed with [AltStore](https://altstore.io) and a free
Apple ID, and its signature has to be renewed every seven days. It does not
label anything and runs no AI model.

## Install in three steps

1. **[Download the installer](https://github.com/LorenzoDainelli/local-ai-frame-classifier-rilasci/releases/download/v2.0.0-beta.328/local-ai-frame-classifier-2.0.0-beta.328.exe)** (91 MB).
2. Double-click it. Windows may say *"Windows protected your PC"* because the
   file is not signed yet: click **More info → Run anyway**.
3. Open **Local AI Frame Classifier** from the Start menu. On the first start
   it prepares its AI engines for your hardware (a download of about 0.5 GB,
   or 2.7 GB with an NVIDIA card) and then guides you through choosing your
   photo folder.

No administrator password, no Python, no command prompt.
[Full installation guide →](docs/en/installation.md)

## Requirements

| | |
|---|---|
| System | Windows 10 (1809 or later) or Windows 11, 64-bit |
| Graphics card | optional; NVIDIA cards are used automatically |
| Disk space | about 2 GB, or 6 GB with an NVIDIA card, plus the models you choose |
| Internet | on the first start, and to download models; afterwards it works offline |

## Your privacy

Photos, videos, labels, categories and names **never leave your computer** for
the internet. The program connects to the internet only for the things below,
and none of them carries your data:

| When | Where | What for |
|---|---|---|
| first start, and when it prepares a library | `pypi.org`, `files.pythonhosted.org`, `download.pytorch.org` | download the AI engines |
| when you download a model | `huggingface.co`, for two body models also `drive.google.com` and `download.openmmlab.com` | download the AI models |
| when you set up enhancement | `raw.githubusercontent.com` | download the model's code |
| at start-up, then every five minutes | `api.github.com` | check for a new version |
| when updating | `github.com` | download the new version |

Beta versions also have the **Banco prove** (test bench): if you start a
contest there, it downloads public photos and videos. Yours are never used.

[Privacy in detail →](docs/en/privacy.md)

## Guides

- [Installation](docs/en/installation.md)
- [First steps](docs/en/first-steps.md)
- [Updates](docs/en/updates.md)
- [Privacy](docs/en/privacy.md)
- [Uninstalling](docs/en/uninstalling.md)
- [Frequently asked questions](docs/en/faq.md)

## Help and feedback

Found a bug or have an idea?
[Open an issue](https://github.com/LorenzoDainelli/local-ai-frame-classifier-rilasci/issues/new/choose). **Never attach your personal photos**,
and never include the names of people or categories from your library: a
description of what happened and the version number are enough.

To report a security problem privately, see [SECURITY.md](SECURITY.md).

## Licence

Copyright © 2026 Lorenzo Dainelli. All rights reserved. You may download and
use the program on your own computers; see [LICENSE.md](LICENSE.md).
The code can be read in the `prove` branch, which exists only to build the
releases: being able to read it gives no permission to copy or reuse it.
