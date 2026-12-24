# Frequently asked questions

[← Back](../../README.md) · [Italiano](../it/domande.md)

### Will it change, move or delete my photos?

When importing and browsing, the program only reads them. Thumbnails, labels
and everything else it produces go into its own library folder. An original
moves only if you decide so: when you approve an enhanced photo or video, the
new version takes its place and the original goes into an `Originali` folder
next to it. You can even reorganise your folders later: every file is
recognised by its content, not by its path.

### Which files does it read?

Photos in HEIC/HEIF, JPEG, PNG, TIFF, WebP, AVIF, BMP and GIF; videos in MOV,
MP4, M4V, AVI, MKV, 3GP and WebM. Live Photos are paired with their video
automatically.

### Why does Windows say "Windows protected your PC"?

Because the installer is not digitally signed yet. Click **More info → Run anyway**. You can check
that the file is the original one with its `.sha256` fingerprint (see
[Installation](installation.md#checking-the-download)).

### Do I need an NVIDIA graphics card?

No. With an NVIDIA card the heavy work is much faster; without one the program
uses the processor and is slower. Some features do need an NVIDIA card,
though: reading the writing inside photos, for example. The program detects
the card on its own.

### Does it work offline?

Yes, once the first start is done and the models you want are downloaded.
Without a connection it simply doesn't look for updates.

### Is the interface available in English?

Not yet: today it is in Italian. The [First steps](first-steps.md) guide
translates every screen and menu.

### Does it recognise objects out of the box?

It learns **your** categories from **your** examples. You decide the tree
(for example *Holidays → Beach*), label a few shots, and the program starts
suggesting. The more you confirm, the better it gets, and the report card
(*La pagella*) shows exactly how well it is doing on your photos.

### What is the Hugging Face key for?

Some AI models (DINOv3, SAM 3, SAM 3.1, SAM 3D Body and VGGT-Omega) can only
be downloaded after accepting their authors' conditions on huggingface.co,
and the key proves you did. You can go on without it, but those models will
not be downloaded. It is stored in the Windows Credential Manager and is only
used to download models.

### Can I use it on two computers?

Yes, in two ways. From **Dispositivi › Altro computer** (Devices › Other
computer) you prepare a folder with only what the other PC hasn't seen yet,
copy it on a USB stick and apply it on the other side: nothing travels over
the network. Or a laptop becomes a screen for your desktop, over an encrypted
link on your home network.

### Is there a phone app?

Yes, for iPhone: it is called **LocBox** too and shows your library without a
connection. It is installed with [AltStore](https://altstore.io) and a free
Apple ID; the signature lasts seven days and has to be renewed. In
**Dispositivi** (Devices) the computer prepares the encrypted package and
copies it to the phone over the cable. There is no Android app yet.

### I found a bug. How do I report it?

[Open an issue](https://github.com/LorenzoDainelli/local-ai-frame-classifier-rilasci/issues/new/choose) and write the version number
(it is in **Impostazioni**), what you did and what happened. **Never attach
your personal photos**, and don't write the names of people or categories
from your library.
