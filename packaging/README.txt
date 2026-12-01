recap @VERSION@ (Reconstruction of Cellular Architecture and Phenotypes): offline installer

recap is under development: check its counts against manual counts before relying on them and
keep copies of your images. It is provided "as is", without warranty (MIT license, LICENSE).

Everything recap needs is in this folder (Python, StarDist/TensorFlow, napari, the StarDist
model) except Fiji. No internet is needed to install or to run.

The assistant's built-in AI model (about 3 GB, runs on this computer) comes with the GitHub
release as two more files, Qwen_Qwen3.5-4B-Q4_K_M.gguf.part1of2 and .part2of2. Put them in the
folder that holds this folder (where the zip was), or in this folder, before installing, and the
installer installs the model too (a folder named ai-models here works as well). Without them
recap works the same; the assistant can install the model later from those files, or download it
once. At the end the installer checks that the built-in AI works on this computer.

Windows 10/11:      double-click "Install recap.exe" (publisher: @PUBLISHER@)
Mac (Apple silicon, macOS 13.3 or later): double-click "Install recap.command" (if macOS blocks it:
                    right-click > Open)
Linux:              ./install.sh

Windows may warn that it cannot verify the publisher, because the installer is not signed with
a code-signing certificate yet: click "More info", then "Run anyway" (or "Run" in the "Open File -
Security Warning" box). Its Properties > Details show the publisher, @PUBLISHER@.

The installer unpacks recap into your user folder (no administrator rights needed) and puts a
recap icon on the desktop. Installing takes a few minutes; recap uses about 7 GB once installed
(plus 3 GB for the AI model) and needs about 12 GB free while installing.

Fiji (for counting nuclei by hand): download it from https://fiji.sc, unzip it, then tell recap
where it is: in the app, More > Fiji location... > Choose Fiji folder, or in a terminal
recap fiji set C:/Users/you/Fiji.app  (the installer prints the exact command).

Documentation: docs/guide/ in the recap repository (start with docs/guide/README.md).

Uninstalling: in the app, Images tab > More > Uninstall recap...; on Windows also Settings >
Apps > recap > Uninstall; or in a terminal, the launcher with "uninstall". It removes the
program, its icons and its Apps entry; your workspaces (images, counts, masks) are not touched.
