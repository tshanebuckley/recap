"""Tests of the built-in hsv1-nuclei module (run by `recap modules test hsv1-nuclei`)."""

from recap.modules.testing import load_module_under_test, synthetic_context


def test_pipeline_counts_the_synthetic_image():
    module = load_module_under_test()
    ctx = synthetic_context(with_results=False)
    res = module.pipelines["count"].run(ctx)
    assert len(res.table) == 4 and int(res.table.infected.sum()) == 1


def test_analyses():
    module = load_module_under_test()
    ctx = synthetic_context()
    s = module.analyses["infection_summary"].run(ctx)
    assert s["nuclei"] == 4 and s["vrc_pos"] == 1 and s["pct_vrc_pos"] == 25.0
    numbers, table = module.analyses["nucleus_sizes"].run(ctx)
    assert len(table) == 4 and numbers["area_p50_px"] > 500
    _, none_left = module.analyses["nucleus_sizes"].run(ctx, min_area=10**6)
    assert len(none_left) == 0
    numbers, table = module.analyses["vrc_fractions"].run(ctx)
    assert numbers["vrc_pos"] == 1 and len(table) == 4 and table.vrc_area_fraction.max() > 0.5
