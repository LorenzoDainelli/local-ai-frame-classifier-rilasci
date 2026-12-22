# Updates

[← Back](../../README.md) · [Italiano](../it/aggiornamenti.md)

You never need to download a new version by hand. The program asks GitHub
whether there is a newer one when it starts, and then every five minutes.
**Impostazioni → Il programma** (Settings → The program) also has a **Cerca
adesso** (check now) button.

## While the program is in beta

1. It finds the new version and downloads it in the background while you
   work.
2. It checks the file's fingerprint and signature. A file that doesn't match
   is not installed.
3. A strip at the top tells you it is ready. You can click **Riavvia ora**
   (restart now), or **Dopo** (later): it installs by itself when you close the
   program.

While it updates, a window shows the three steps and a bar from 0 to 100%.
When the program starts again, the release notes open.

## Final versions

When a final version comes out, a strip at the top of the window asks you:

- **Aggiorna** (update): installs it now;
- **Rifiuta** (decline): leaves it pending. You can install it later from
  **Impostazioni → Il programma → Aggiornamenti** (Settings → The program →
  Updates).

## What an update touches

Only the program. Your library, labels, categories, models and settings stay
exactly where they are. Your photos are never touched, by updates or by
anything else.

## Where the versions come from

From this page's [releases](https://github.com/LorenzoDainelli/local-ai-frame-classifier-rilasci/releases), and nowhere else. Every version
comes with its `.sha256` fingerprint and the program's signature, both checked
before installing.
