# 1. Get started

[← Guide](README.md) · Next: [2. Workspace →](02-workspace.md)

## US-01 Install from a flash drive (Windows)

*As a lab member, I install recap from a flash drive on the lab PC without admin rights or internet.*

1. Copy `recap-<version>-win-64.zip` from the GitHub release to a USB drive, and with it the
   assistant's built-in AI model, which the release carries as two files of 1.4 GB
   (`Qwen_Qwen3.5-4B-Q4_K_M.gguf.part1of2` and `.part2of2`), in the same folder as the zip.
2. On the PC: copy them all into one folder, unzip the zip there (right-click > *Extract
   All...*), then double-click **Install recap.exe** in the unzipped folder.
3. When it finishes, a **recap** icon is on the desktop, and recap is listed in Settings > Apps
   (publisher: Shane Buckley). Nothing else needs the internet. The installer installs the AI
   model from the two parts and ends by checking that the built-in AI works on this PC (a minute
   or two).

**Done when:** the installer finished without asking for an administrator, the icon opens the
app, it works with Wi-Fi off, and the installer's last check says *the built-in AI works on this
computer*. Without the model parts recap installs and works the same; the assistant's model can
be added later (US-46).

**Watch out for:**
- Windows may say it cannot verify the publisher ("Windows protected your PC", or *Unknown
  publisher*): the installer is not yet signed with a code-signing certificate. Click **More
  info** > **Run anyway** (or **Run**). Its Properties > Details show the publisher, Shane Buckley.
- Disk space: recap needs about 12 GB free while installing (about 7 GB once installed), and
  3 GB more for the AI model. Unzip to
  a short path such as `C:\Users\you\recap`; very long paths can fail on Windows.

## US-02 Install on a Mac

*As a Mac user, I install and open recap the same way.*

1. Unzip `recap-<version>-osx-arm64.zip`, with the two AI model parts in the same folder as
   the zip (as for Windows).
2. Double-click **Install recap.command**. If macOS blocks it: right-click > Open > Open.
3. Open **recap.app** on the desktop.

**Done when:** the app opens. Only Apple-silicon Macs with macOS 13.3 or later are supported
(Apple menu > About This Mac says "Apple M…" and the macOS version). Write down every security prompt macOS shows, for the README.

**Developers** install from the repository instead: install [pixi](https://pixi.sh), then
`pixi install` and `pixi run recap gui` in the recap folder (see the main README).

## US-03 Open the app

*As a lab member, I open recap from the desktop icon and always get the same single window.*

Double-click the icon (or `recap gui` in a terminal). It opens the last workspace you used; the
very first time, the example workspace if this copy of recap has one (installs from the
repository do), otherwise it asks you to open a folder. Double-clicking again brings the open
window to the front instead of starting a second copy. The window has the image on the left
and six tabs on the right: Images, Raw image, Masks, Count, Fix outlines, Settings (see the
[guide's overview](README.md#the-recap-window-at-a-glance)).

**Done when:** one window, on your last workspace. If an old icon is left over after moving
recap, run `recap desktop-icon` once: it removes recap's old icons and makes one new one.

## US-04 Tell recap where Fiji is

*As a lab member, I tell recap where Fiji is once, so counting in Fiji just works.*

recap opens Fiji (as its own program) for counting by hand. Fiji is the one thing the installer
does not include: download it from [fiji.sc](https://fiji.sc) and unzip it.

| In the app | In a terminal |
|---|---|
| More > **Fiji location...** > **Choose Fiji folder...** and pick `Fiji.app` | `recap fiji set C:/Users/you/Fiji.app` then `recap fiji check` |

The dialog runs checks (folder layout, ImageJ version, launcher, Fiji's own Java). It saves
only if they pass; it asks before saving one that fails.

**Done when:** the dialog shows your Fiji, and **Count in Fiji** (US-09) opens it.

**Watch out for:** on Windows, forward slashes work in paths (`C:/Users/...`). A workspace can
also name its own Fiji (`validation.fiji` in recap.yaml, relative to the workspace); that wins
over your saved choice. `recap fiji show` says which one is used and why.

## US-37 Uninstall recap

*As a lab member, I uninstall recap (for example before installing a new version, or on a
computer that no longer needs it) without losing any workspace.*

| In the app | In a terminal |
|---|---|
| Images tab > More > **Uninstall recap...**: tick what else should go, **Uninstall and close recap** | `recap uninstall` (asks first; `--yes` does not) |
| Windows: Settings > Apps > **recap** > Uninstall (runs the same, in a terminal window) | `--all-versions`, `--remove-settings`, `--remove-model` |

It removes the installed program (its folder: a moment after recap closes, since a running
program cannot delete itself), its desktop and Start-menu icons, and its Settings > Apps entry.
Optionally also older installed versions next to it, your recap settings (Fiji location, your
name, recent workspaces, logs, the assistant's saved keys and sign-ins, the GitHub token, and
downloaded modules) and the pretrained StarDist model in `~/.keras` (shared by every
recap installation on the computer).

**Your workspaces are never touched**: images, counts, corrected masks, settings and trained
models stay in their folders. Install a new version and open them again.

**Done when:** the icons are gone at once, the program's folder is gone after recap closed
(about 7 GB of files: on Windows this can take a few minutes), recap is no longer in Settings >
Apps, and your workspaces are unchanged.

**Watch out for:** in a source checkout (pixi, for developers) only the icons are removed; delete
the folder yourself. On Windows, if the folder is still there after a few minutes,
`recap-uninstall-<number>.log` in your temp folder (type `%TEMP%` in File Explorer's address bar)
says what happened, such as a file still in use; close that program and delete the folder. Each installed version takes about 7 GB: `--all-versions` (or the tick box)
removes old ones too.
