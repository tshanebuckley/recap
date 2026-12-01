"""Tests of module TEMPLATE (run by `recap modules test TEMPLATE`, and before enabling it)."""

from recap.modules.testing import load_module_under_test, synthetic_context


def test_nuclei_area():
    module = load_module_under_test()
    out = module.analyses["nuclei_area"].run(synthetic_context())
    assert out["nuclei"] == 4 and out["mean_area_px"] > 500
