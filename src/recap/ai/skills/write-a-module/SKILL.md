---
name: write-a-module
description: "Write a new recap module, or change one of the workspace's own modules (an analysis or a counting pipeline), when the person asks for image processing that the workspace's modules cannot do yet. Covers the module format, the API, tests and the draft workflow."
---

# Writing a recap module

Workflow (tools):
1. A new module: create_module_draft. To change one of the workspace's own modules (one you wrote
   before, in modules/): edit_module, which makes a draft copy. Either way recap asks the person
   at that moment whether to enable it automatically when its tests pass; do not ask them
   yourself. The answer is in the result (enable_when_ready).
2. write_draft_file for module.py, recap-module.yaml, skills/<name>/SKILL.md, tests/test_module.py.
3. test_draft; fix until it passes. If the person chose to review first, they are asked before
   each test run (it runs your code); if they decline, stop and tell them how to review it.
4. enable_when_ready: a passing test_draft enables it (the result names the version); tell the
   person what the module does and how to run it (Modules > Run an analysis, or ask you).
   Otherwise: tell them it is ready to review and enable (Modules window > Drafts).
Look at existing modules with read_module_file (hsv1-nuclei: module.py). Keep a change small and
say in the module's description what changed.

## Files

recap-module.yaml:
```yaml
name: my-module          # lower case, digits, dashes; the same as the draft name
version: 0.1.0
title: Short title
description: One or two sentences.
api: 1                   # the module API: keep what the template wrote
recap: ">=5.6"
entry: module.py
python: []               # only packages recap already has: numpy, scipy, scikit-image, pandas, tifffile
skills: skills
tests: tests
```

module.py:
```python
from recap.modules.api import ImageContext, Module, make_result, measure_objects

MODULE = Module()


@MODULE.analysis(description="What it computes, with units")
def my_analysis(ctx: ImageContext) -> dict:  # or a DataFrame, or (dict, DataFrame)
    table = ctx.require_table()  # recap's per-nucleus table (label, area, infected, ...)
    labels = ctx.require_labels()  # the mask: 0 background, 1..n nuclei
    dapi = ctx.channel("dapi")  # "dapi", "icp8", "marker" or a channel number
    return {"n": len(table)}


@MODULE.pipeline(description="...")  # only for another way of COUNTING: a new counting method
def count(ctx: ImageContext):
    labels = ...  # an int label image
    return make_result(labels, measure_objects(labels, ctx.channels, infected=None), ctx.channels)
```
Analyses can declare options: `params=MyOptions` (a pydantic BaseModel with defaults); read them
from `ctx.params`. In tests call `.run(ctx, option=value)`, which fills `ctx.params` as recap does.

An analysis's table belongs to its labels: the image's corrected mask (with `vrc_call`,
`vrc_marked`, and `infected` = the person's mark or else recap's call) or a method's run.
`ctx.source` says which. Do not mix a mask from one with a table from the other.

A pipeline is a counting method: it is added next to recap's own, and the person runs it with
`recap run --method <module>` or by choosing it in the top bar; recap's own results stay. Give
it settings and tuning when it has numbers to choose:
`MODULE = Module(options=MyOptions, tuning={"min_area": [10, 30, 60]})`, read as
`ctx.options.min_area` (every field needs a default). `@MODULE.preview` (optional) is a fast
version for the Settings tab; `@MODULE.train` (optional) learns from corrected masks:
`def learn(examples, out, options, progress)`, writing files into `out`, read back by the
pipeline from `ctx.model_path`. A pipeline must depend only on its arguments: images may be
counted in parallel worker processes.

skills/<name>/SKILL.md (checked by test_draft; a broken one is skipped by assistants):
```markdown
---
name: my-module
description: "One sentence: what it computes and when to use it. Keep the quotes."
---
What each analysis returns (with units), its options, and how to read the numbers.
```

tests/test_module.py (required; recap runs it before enabling):
```python
from recap.modules.testing import load_module_under_test, synthetic_context


def test_my_analysis():
    module = load_module_under_test()
    out = module.analyses["my_analysis"].run(synthetic_context())  # 4 nuclei, 1 VRC+
    assert out["n"] == 4
```

## Rules
- Deterministic, no network, no files written (return numbers and tables; recap saves them).
- Numbers with units in their names (`area_px`, `pct_vrc_pos`).
- Fast: an analysis should take seconds on a 2000 x 2000 image.
- The SKILL.md says what each analysis computes and when to use it (other assistants read it).
