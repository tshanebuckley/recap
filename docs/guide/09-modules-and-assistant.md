# 9. Modules and the assistant

recap's image processing comes in **modules**. The one every install has, **hsv1-nuclei**
(DAPI + ICP8 nuclei counting), is everything the earlier pages describe. Other modules add
analyses (for example the area of each VRC+ nucleus) or other **counting methods**. An image
can be counted by several methods; each keeps its own counts, and the window shows one at a
time (top bar > **Method**, US-47). Each workspace lists the modules it uses in
`recap-modules.yaml` and pins their exact versions in `recap-modules.lock`, so a run can always
be repeated with the same code.

The **assistant** is an AI you chat with inside recap. By default it is recap's **built-in
model**, which runs on your own computer: no account, no internet, nothing leaves the computer
(US-46). You can choose Claude, Microsoft 365 Copilot, Azure OpenAI, OpenAI, Gemini or Ollama
instead. It reads the workspace through recap's own functions, asks you before it changes
anything, and can write (or change) a module when you need an analysis recap does not have.
When it starts, you choose: enable the module automatically once its tests pass, or review it
first (US-45).

Developers: the reference for writing modules is [`docs/modules.md`](../modules.md).

![The Modules window](../images/modules_window.png)

1. **The workspace's modules**: version (and the module API it is written for), where each
   comes from, whether it is ready, and what it offers. ★ marks the module of the active
   counting method (hsv1-nuclei unless you change it).
2. **Add / Remove / Use for counting / Update / Lock / Export...**: managing the workspace's list.
3. **New module... / Test / Release... / Publish to GitHub...**: for modules you write.
4. **Run an analysis**: a module, one of its analyses, which images, and its options; the
   results appear below and are saved next to the image's other results.
5. **Drafts the assistant wrote**: review, enable or discard.

## US-39 Run a module's analysis

*As a lab member, I get a number recap does not give by default (say, the fraction of VRC+
nuclei per image, or the size of each nucleus) without writing code.*

**In the app:** **Modules** (top bar) > *Run an analysis*: choose the module, the analysis and
*the open image*, *images selected in the Images tab* or *every image with results*, then
**Run**. Options are JSON, for example `{"min_area": 50}` for *nucleus_sizes*; leave the box
empty for the defaults.

**Which outlines it uses:** the image's corrected mask if it has one (with your VRC marks,
US-48), else the latest run of the active counting method. The mask and its table always come
from the same place; the results say which (*corrected mask 1 (ana)*, *hsv1-nuclei run ...*).

**In a terminal:**

```bash
recap modules list                       # what each module offers
recap modules run hsv1-nuclei infection_summary            # every image with results
recap modules run hsv1-nuclei nucleus_sizes raw/img1.tif --param min_area=50
recap modules run hsv1-nuclei infection_summary --source run --method otsu-count   # that method's run
```

Results go to the image's folder (`processed/batches/<batch>/<image>/`, or
`processed/unbatched/<image>/`), in `modules/<module>/<source>/<analysis>.json` (and `.csv` when
the analysis makes a table); `<source>` is `corrected` or the counting method.

**Done when:** the results table shows a row per image, and the files exist.

**Watch out for:** an analysis needs a mask: run the image first (or correct its outlines).
Analyses read the results and never change them.

## US-40 Add a module from GitHub and pin its version

*As a lab member, I use a module someone shared on GitHub, and know that everyone running this
workspace uses exactly the same version.*

**In the app:** **Modules** > **Add** > *From GitHub...*, type `owner/repo` and a version range
(empty: the newest). recap downloads it, runs its checks and writes the exact version, commit
and a hash of every file into `recap-modules.lock`.

**In a terminal:**

```bash
recap modules add github:lab-member/recap-vrc-area --version ">=1.0,<2"
recap modules lock --update recap-vrc-area    # newest version allowed by the range
recap modules sync                            # on another computer: get exactly the locked versions
```

Other sources: any git URL (`https://...`, `git@...`, a folder with `.git`), a module folder,
or a `.recapmod` file (US-41).

**Done when:** `recap modules list` shows the module as *ready* with the version you expect,
and `recap-modules.lock` names it.

**Watch out for:** a module is Python code that runs on your computer: add modules only from
people you trust, and read what a module does before you use it on lab data. A module with a
pipeline adds a counting method (US-47); its images start as *not run* for it. Copying a
workspace copies its `recap-modules.yaml` and lock; run `recap modules sync` (or open the
Modules window) on the new computer.

## US-41 Share a module without internet

*As a lab member, I move a module to a computer with no internet (or no GitHub account).*

**In the app:** **Modules** > select it > **Export...** (a `.recapmod` file); on the other
computer **Add** > *From a file (.recapmod)...*.

**In a terminal:**

```bash
recap modules export recap-vrc-area -o recap-vrc-area-1.0.0.recapmod
recap modules import recap-vrc-area-1.0.0.recapmod -w /path/to/workspace
```

The file holds the module exactly as locked, with its hash; recap refuses a file that was
changed after export. Imported files are kept in the workspace's `modules/archives/`, so the
workspace's copy and its lock stay together. Set `RECAP_OFFLINE=1` to stop recap trying the
network at all.

**Done when:** the module is *ready* on the other computer with the same hash.

## US-42 Write, version and publish your own module

*As the CS undergrad, I add an analysis or a counting method as a module, with tests and
versions, and share it on GitHub.*

**In the app:** **Modules** > **New module...** makes `modules/<name>/` in the workspace from a
template: `recap-module.yaml` (name, version, what it needs), `module.py` (the code),
`skills/` (instructions the assistant reads) and `tests/`. Edit it in any editor, then **Test**,
**Release...** (asks for the version; tests must pass) and **Publish to GitHub...** (a private
repository unless you choose otherwise).

**In a terminal:**

```bash
recap modules new vrc-area --title "Area of VRC+ nuclei"
recap modules test vrc-area
recap modules history vrc-area --diff          # what changed since the last version
recap modules release vrc-area 1.0.0           # tests, then a commit and the tag v1.0.0
recap modules github-login                     # once: a fine-grained token (Contents: read and write)
recap modules publish vrc-area lab-member/recap-vrc-area      # private; --public for a public one
```

Each module is its own git repository (recap uses a built-in git; you do not need to install
git). Version numbers follow `MAJOR.MINOR.PATCH`: raise MAJOR when results change. The
manifest's `api:` says which module API the code is written for; recap refuses a module whose
API it does not run, and says whether recap or the module needs updating.

**Done when:** `recap modules test` passes, `recap modules history` lists the version, and
the GitHub repository has the tag.

**Watch out for:** publish only code; never put images, counts or other lab data in a module
or its tests (the template's tests use made-up images from `recap.modules.testing`).

## US-47 Count with several methods and compare them

*As a lab member, I count my images with more than one method (recap's own and a module's), keep
each method's results, and see which agrees best with my manual counts.*

Every pipeline of the workspace's modules is a counting method (`recap modules list` lists
them; recap's own is *hsv1-nuclei*). Each method keeps its own counts, states, outlines and run
folders; switching between them changes nothing on disk.

**In the app:** top bar > **Method**: choose one. The Images table, its states (*not run* until
you run that method), the outlines, the Masks tab and Summary now show that method. **Run all**
counts with it. The **Settings** tab shows its own settings with a live preview (for recap's own
method: the guided steps), saved to the workspace, a batch or an image as usual; **Tuning and
training** tunes and trains that method (if its module offers it: `recap modules list` says
*settings, tuning, training*).

**In a terminal:**

```bash
recap modules list                                  # counting methods: * marks the active one
recap run --method otsu-count                       # count with another method (or --method all)
recap run --method all --jobs 4                     # every method; 4 images at a time
recap status --method otsu-count                    # that method's counts and states
recap settings set modules.otsu-count.min_area=60   # a method's own setting (also --batch, --image)
recap tune --method otsu-count                      # tune it against the manual counts
recap train --method otsu-count                     # train it on the corrected masks (if it can)
recap report .                                      # one column per method, against manual counts
recap modules use-pipeline otsu-count               # make it the active method (as top bar > Method)
```

**Done when:** each method shows its own counts in the Images table when chosen, and the report
compares every method with the manual counts.

**Watch out for:** `--jobs N` counts N images at once in separate processes, each with its own
copy of the model: about N times the memory (StarDist: about 1 GB each). On the lab PCs, start
with 2. A method's outputs are in each image's folder under `methods/<method>/`; recap's own
stay where they were.

![The Assistant window](../images/assistant_window.png)

1. **The AI** (the built-in model unless you choose another), its **Settings...**, **Sign in...**
   (for the built-in model: **Set up the model...**) and **What it may see...**.
2. **Its state**: the model, whether it is signed in (or installed), and what it may see.
3. **The conversation.** The answer here was computed from the example workspace's counts.
4. **What the assistant did**: every recap function it used, and your yes or no to each change.
5. **Your message**, **Send** (Ctrl+Enter), and **New chat**.

## US-43 Set up the assistant

*As a lab member, I connect recap to the AI I have access to, and decide what it may see.*

**In the app:** **Assistant** (top bar). Choose the AI (the built-in model unless you change
it), then **Settings...** if it needs an endpoint or a model, and **Sign in...** (for the
built-in model: **Set up the model...**, US-46). The first time you send a message, recap asks **what
the AI may see**:

- **numbers only** (the default): counts, settings, tables of measurements, image names;
- **numbers and small previews**: also a small picture of an image, and only after you agree
  to each one;
- **anything**: previews without asking each time.

Change it later with **What it may see...** or `recap ai policy`.

| AI | Sign-in | Notes |
|---|---|---|
| Built-in model (the default) | none | Qwen3.5-4B, an open model (Apache 2.0) that runs on your computer. Works offline; nothing leaves the computer. Slower than the online AIs and makes more mistakes. Needs its 3 GB file once (US-46). |
| Claude (Anthropic) | an API key from console.anthropic.com | Pitt's Claude accounts are for claude.ai: Anthropic does not allow other apps to use those sign-ins. Use an API key, or Claude through Azure (Microsoft Foundry). |
| Microsoft 365 Copilot | your UPMC Microsoft account | Needs a Microsoft 365 Copilot licence and, once, an app registration by UPMC IT (below). Copilot reads text only and cannot call recap's functions itself: recap asks it to write the request and runs it. |
| Azure OpenAI / Foundry | Microsoft account or a key | Your organisation's endpoint and deployment name in **Settings**. |
| OpenAI, Gemini | an API key | Gemini needs `pip install "recap[gemini]"`. |
| Ollama | none | Runs on your computer: nothing leaves it. |

Keys and sign-ins are kept in the system's password store (Windows Credential Manager, the
macOS Keychain), never in the workspace.

**Copilot, for UPMC IT:** an app registration with "Allow public client flows" on (recap signs
in with a device code) and the delegated
Microsoft Graph permissions Sites.Read.All, Mail.Read, People.Read.All,
OnlineMeetingTranscript.Read.All, Chat.Read, ChannelMessage.Read.All and ExternalItem.Read.All,
and admin consent. Put its tenant and app (client) ID in **Settings**. The Copilot Chat API is
a Microsoft preview and may change.

**In a terminal:**

```bash
recap ai providers
recap ai setup --provider claude
recap ai login                  # asks for the key
recap ai setup --provider copilot --tenant upmc.edu --client-id <app id>
recap ai login --microsoft      # shows a code to enter on a Microsoft page
recap ai status
```

**Done when:** the line under the AI says *signed in* (built-in model: *model installed*) and
what it may see.

## US-44 Ask the assistant about a workspace

*As a lab member, I ask questions about my images and counts in plain words, and let the AI
make changes only when I agree.*

**In the app:** type in the box at the bottom of **Assistant**, **Send** (Ctrl+Enter). Below
the chat, *What the assistant did* lists every function it used. When it wants to change
settings, run images or run the tests of a module it wrote, recap says exactly what it will do
and waits: **Yes** or **No**.

**In a terminal:** `recap ai chat /path/to/workspace` (or `-m "question"` for one question).

Good questions: *Which images have the most VRC+ nuclei?*, *Why does day79_03 count fewer
nuclei than my manual count?*, *Try a smaller minimum area on batch B and run it.*

**Done when:** the answer uses the workspace's own numbers, and nothing changed without your
Yes.

**Watch out for:** AIs make mistakes: check its numbers against the Images tab, and its
settings changes like your own (US-13). Chats are saved in `recap-data/ai/sessions/` on your
computer. What you type and what recap's functions return is sent to the provider you chose.

## US-45 Have the assistant write or change a module

*As a lab member, I ask for an analysis recap does not have; the assistant writes it as a
module, and I decide upfront whether it is enabled automatically or I review it first.*

Ask, for example, *I need the mean ICP8 intensity of each VRC+ nucleus.* The assistant reads
its instructions for writing modules and starts a **draft** in `modules/drafts/<name>/`. At that
moment recap asks you:

- **Enable it when its tests pass**: you need not read code. The assistant writes the module
  and its tests, runs them, and as soon as they pass the module is enabled as version 0.1.0
  and you can run it (US-39). Its code runs on this computer with your permissions, as any
  module's does.
- **Let me review it first**: the assistant asks before each test run (the tests run its
  code), and you enable it yourself after reading it.

Asking to change a module the assistant wrote before (*also give me the smallest area*) works
the same way: it edits a copy, recap asks the same question, and the change becomes the next
version (0.2.0, ...). If the changed tests fail, the module stays as it was. Every version stays
in the module's history, and `recap-data/ai/enabled.jsonl` records how each was enabled.

**In the app:** **Modules** > *Drafts*: **Review** shows every file and its history;
**Enable...** runs the tests, asks for the version and enables it; **Discard** deletes the
draft; the tick box *Enable it automatically when its tests pass* changes your choice.

**In a terminal:** `recap ai chat` asks the same question.

```bash
recap ai drafts list                          # each draft, and what happens when its tests pass
recap ai drafts auto icp8-vrc-intensity --off # change the choice (--on: automatically)
recap ai drafts review icp8-vrc-intensity
recap ai drafts enable icp8-vrc-intensity     # 0.1.0, or the next version of a module it changes
```

**Done when:** the module is listed with its version and its analysis gives sensible numbers on
an image you have counted.

**Watch out for:** a module computes numbers from your images but never changes recap's counts
unless you choose it for counting. If a number looks wrong, ask the assistant how it is
computed, or ask the CS undergrad to review the module.

## US-46 Use the assistant without internet (the built-in model)

*As a lab member on a computer without internet (or without any AI account), I use the
assistant with the open model that runs on the computer itself.*

The built-in model is Qwen3.5-4B (Apache 2.0, by Qwen), a 3 GB file run by llama.cpp, which
is installed with recap. recap starts it the first time you send a message (up to a minute)
and stops it when recap closes. It runs on the processor, so on an ordinary lab PC an answer
can take from several seconds to a minute or two, longer when it uses several tools. It is less
capable than Claude or Copilot: check its answers carefully.

**Getting the model file once**, whichever is easiest:

- **With recap's installer**: each GitHub release carries the model as two files under GitHub's
  2 GB limit (`Qwen_Qwen3.5-4B-Q4_K_M.gguf.part1of2` and `.part2of2`). Put them next to the bundle's zip (or in the unzipped
  folder) and the installer installs them (US-01). A bundle built with `--with-ai-model`, for a
  flash drive, carries the whole file instead.
- **From a file**: **Assistant** > **Set up the model...** > *From a file...* and choose
  `Qwen_Qwen3.5-4B-Q4_K_M.gguf`, or the first of the two parts with the other next to it (for
  example from a USB stick, or copied from another computer's models folder).
- **Download**: *Download (3 GB)*, on a computer with internet.

recap checks the file's SHA-256 (of the two parts joined), so a wrong or damaged file is refused. It is kept in
`%LOCALAPPDATA%\recap\ai-models` (Mac: `~/Library/Application Support/recap/ai-models`,
Linux: `~/.local/share/recap/ai-models`) and shared by every recap version on the computer.

**In a terminal:**

```bash
recap ai model status
recap ai model install E:\Qwen_Qwen3.5-4B-Q4_K_M.gguf.part1of2   # the file, or its first part; no file: download it
recap ai model check                 # llama-server runs; the model starts and calls one of recap's tools
recap ai setup --provider local
recap ai chat
recap ai model remove
```

**Done when:** **Assistant** says *on this computer: model installed*; **Set up the model...** >
**Check it works** (or `recap ai model check`) says *it works on this computer* and how long it
took; and with Wi-Fi off it answers a question about the workspace (the first answer after
starting takes longest).

**Watch out for:** the model needs about 4 GB of free memory while it runs. Its log is
`logs/llama-server.log` in your recap settings folder.
