# Uninstalling

[← Back](../../README.md) · [Italiano](../it/disinstallazione.md)

## Remove the program

1. Close Local AI Frame Classifier.
2. Open **Windows Settings → Apps → Installed apps**.
3. Find **Local AI Frame Classifier**, click **⋯** and choose **Uninstall**.

The program, its Python and its libraries are removed.

## What stays, and why

Your **library stays**: labels, categories, thumbnails, faces, the AI engines
and the models you downloaded. This is deliberate, because it means a
reinstall finds everything as you left it and doesn't download gigabytes
again.

Your **photos** stay where they are. If you approved any enhancements, their
folders hold the new version and an `Originali` folder: neither is touched.

Your **Hugging Face key**, if you gave one, also stays, in the Windows
Credential Manager. Before uninstalling you can remove it with the **Togli la
chiave** (remove the key) button, in **Impostazioni → Il programma**
(Settings → The program).

## Removing everything

To delete the library too, delete this folder after uninstalling:

```
%LOCALAPPDATA%\Local AI Frame Classifier
```

You can paste that line into the File Explorer address bar. If you were
already using version 1, the library may also be in
`%LOCALAPPDATA%\Officina`; if you chose another folder for the library, it is
that one. **This cannot be
undone**: labels and categories are lost for good. The photos themselves are
not in that folder and are not affected.
