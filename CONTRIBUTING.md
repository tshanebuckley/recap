# Contributing to recap

recap: Reconstruction of Cellular Architecture and Phenotypes.

## Setup

```bash
pixi install            # default environment (StarDist), recap installed in editable mode
pixi run test           # pytest: over 100 tests, under a minute, no Fiji needed
pixi run lint           # ruff check + format check (what CI runs)
pixi run format         # apply formatting and safe lint fixes
```

With direnv (Linux, Mac, WSL2), run `direnv allow` once: the default environment then activates whenever you
`cd` into the repo (`.envrc` re-evaluates when `pixi.lock` changes), and `recap`, `pytest` and
`ruff` work directly.

Commit `pixi.lock` so everyone (and CI) gets the same packages. After the first commit of the
lock file, set `locked: true` and `cache: true` in `.github/workflows/ci.yml`.

## Where things go

See `docs/architecture.md`. In short: commands in `cli.py` only parse arguments and print;
all work happens in library modules, which log and raise `RecapError`s instead of printing or
exiting.

**Logging.** Modules log with `logging.getLogger(__name__)` (or `recap.logs.get_logger()` for
key-value messages); `recap.logs` renders them with structlog in the terminal and
`logs/recap.log`. Time a step for the OpenTelemetry export with `with span("step {name}",
name=...)`. While developing, `recap --log-level DEBUG ...` shows everything, and a local
collector (for example `docker run -p 4318:4318 jaegertracing/jaeger` with
`OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318`) shows runs as timelines. Never set it on a lab
computer to a server outside the lab.

## Common changes

**A new setting**
1. Add a field with a description and range to the model in `src/recap/config.py`.
2. Add it, with a comment, to `TEMPLATE` in the same file (`recap template` writes it), then
   `pixi run recap template config_template.yaml --force` (a test checks the two match). If a
   staining batch or a single image may change it, add its section to `SECTIONS` in `levels.py`.
3. Use it; add a test (including an invalid value if it has a range).
4. Mention it in `README.md` if users will change it; add a `CHANGELOG.md` line.

**A new output column**
1. Write it in the code.
2. Add it to `docs/output_columns.md`. `tests/test_docs.py` fails until you do.

**A new command**
1. Put the logic in a library module (testable without the CLI).
2. Add a thin Typer command in `cli.py`: first docstring line short (shown in `recap --help`),
   then a paragraph with details. Check `recap --help` and `recap COMMAND --help`.
3. If people need it in the app, add the button in `src/recap/gui/` calling the same library
   function (never its own copy of the logic), and add a row to the table in `docs/gui.md`.
4. Test the library function and the command (`tests/helpers.py: run_cli`, `make_ws` for a
   workspace) and the button (`tests/test_panels.py`).

**A new analysis or counting method**
Usually a module, not a change to recap: `recap modules new NAME` in a test workspace, then
[`docs/modules.md`](docs/modules.md). A module that every lab member should have can become
built-in (`src/recap/modules/builtin/<name>/`, listed by `loader.builtin_names`); changes to the
built-in `hsv1-nuclei` raise its version in `recap-module.yaml` like any module's. Changing
`recap/modules/api.py` or `recap/modules/testing.py` in a way that could break existing modules
(removing, renaming, changing what something means) raises `API_VERSION` there: see *Module API
versions* in docs/modules.md.

**Something the assistant can do**
Add a tool to `src/recap/ai/tools.py` that calls a library function and returns numbers or
text; mark it `requires_approval=True` if it changes anything, and gate any image data on
`deps.policy`. Say when to use it in `src/recap/ai/skills/` (skill descriptions in quotes, at
most 1024 characters). Test it with a scripted `FunctionModel` (`tests/test_ai.py`), never a
real AI or real account.

**Changing results** (segmentation, filters, measurements)
Re-run the example workspace (`recap run examples`, expect 472 / 248) and note the count before
and after in the pull request; validated settings depend on these numbers.

## Tests

- `tests/conftest.py` makes synthetic images with known content (4 nuclei, 1 VRC+).
- Fiji is never started in tests: `tests/fake_fiji.py` speaks the same protocol as
  `assets/fiji_count.groovy` (change both together); the napari panels are tested with Qt
  off-screen and a stand-in viewer. StarDist training is marked slow (`RECAP_SLOW_TESTS=1`).
- Keep tests fast; anything needing StarDist weights or real data belongs in a separately
  marked test, not the default run.

## Changing the database

The workspace database tables are SQLModel classes in `src/recap/db.py`; Alembic migrations in
`src/recap/migrations/versions/` bring older databases up to date. To change a table:

1. Edit the class in `db.py`.
2. `pixi run db-revision "add notes to masks"` writes the migration; read it and fix anything
   Alembic guessed wrong (renames look like a drop plus an add).
3. `pixi run test`: `tests/test_db.py` fails if the classes and the migrations disagree, and
   tests upgrading a database from recap 4.0.0.
4. Bump the version. Every version change backs the database up before upgrading it, so a bad
   migration can be undone by copying the backup back.

SQLite cannot alter most columns in place; migrations run in Alembic's batch mode (copy the
table, change it, swap it in), which `env.py` turns on.

## Releases and offline bundles

Pushing a tag `vX.Y.Z` runs `.github/workflows/bundle.yml`: each system builds its bundle
(`packaging/build_bundle.py`, with pixi-pack), installs it as a test, and attaches it to the
GitHub Release. Bundles are not kept as run artifacts unless you start the workflow by hand and
tick "keep artifacts" (they are larger than the free plan's Actions storage). Each bundle's test
runs `recap ai model check`, so a release fails if llama-server does not run on one of the systems.

The assistant's built-in model (about 3 GB, the same for every system) is over GitHub's 2 GiB
limit per release file. The workflow's `ai-model` job downloads it (cached by its SHA-256), runs
it for real with `recap ai model check` (it must start and call one of recap's tools), splits it
with `pixi run bundle ai-model FILE` into `<file>.part1of2` and `.part2of2`, and attaches them.
The installers install the parts when they are next to the bundle; `recap ai model install`
takes the first part and joins them, checking the whole file's SHA-256. For flash drives,
`pixi run bundle win-64 --with-ai-model [FILE]` puts the whole model in the bundle's
`ai-models/` instead (that zip is over 2 GiB: not for a release). The model, its URL and SHA-256 are `MODEL` in
`src/recap/ai/local.py`: to change models, change those (and test that it calls recap's tools
well), and `llama.cpp` in `pixi.toml` if the new model needs a newer one.

## The desktop app

Start with [`docs/gui.md`](docs/gui.md): how to run it, the code layout, rules (the GUI calls the
library, Qt-free logic stays testable without a screen) and a list of next steps.

The pictures in `docs/images/` are made by `docs/images/make_screenshots.py` from the day-79
example image (which is not in the repository): it builds a demo workspace in a temporary
folder, opens the app, captures each tab with numbered callouts and draws the recovery figure.
After changing a tab's buttons, run it again (on Linux without a screen:
`xvfb-run -a -s "-screen 0 1700x1100x24" pixi run python docs/images/make_screenshots.py IMAGE`)
and update the numbered keys in the guide pages that show the pictures.

## Modules and the assistant: data and secrets

- Module repositories may be public: no images, counts or paths to lab data in a module, its
  tests or its history. Tests use `recap.modules.testing` (made-up images).
- Keys and tokens go through `recap.secrets` (the system's password store), never into a
  workspace, the settings file, a log or a test fixture.
- Tests never reach the network: `tests/conftest.py` gives each test its own module cache and
  secrets file; GitHub is replaced by local bare repositories and Copilot by
  `httpx.MockTransport`.

## Linux, Windows and macOS

CI runs the tests on all three, so code has to be portable:

- Open text files with `encoding="utf-8"` (`read_text`, `write_text`, `open`): Windows otherwise
  uses a legacy code page and fails on characters such as "−" and "≥".
- Use `pathlib` for paths; never split on `"/"` or build paths with string concatenation. In
  tests that write a path into YAML, use `path.as_posix()` (backslashes are YAML escapes).
- No symlinks, `chmod`, shell scripts or POSIX-only folders in tests unless the test is
  skipped elsewhere (`@pytest.mark.skipif(sys.platform == "win32", ...)`).
- OS differences belong in one place each: Fiji search folders and launcher names in
  `fiji.py`, Windows-only packages as `target.win-64` sections in `pixi.toml`.

## Versions and releases

**The Windows installer** is `Install recap.exe`, built by `packaging/build_bundle.py` from
`packaging/installer.cs` with the publisher's name (`PUBLISHER` in `src/recap/desktop.py`) in its
file properties and in Settings > Apps. It is not code-signed, so Windows shows the publisher as
unverified. To sign it later, get a code-signing certificate in the same name (for example Azure
Artifact Signing, or a certificate file) and sign `Install recap.exe` and `install.ps1` with
`signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 ...`: as a step in
`build_bundle.py` between building the exe and writing the zip.

Semantic versioning, set in `src/recap/__init__.py` (and `pixi.toml`, `CITATION.cff` and the
README's title):
major = a change to the public interface (`docs/architecture.md`) or to existing output
columns; minor = new features, settings or columns; patch = fixes. Every release gets a
`CHANGELOG.md` entry. Tag releases `vX.Y.Z`.

## Pull requests

One change per pull request, with tests and a changelog line. CI must pass (lint, and tests on
Linux, Windows and macOS).
