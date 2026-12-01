"""Module TEMPLATE: TEMPLATE_TITLE. See recap.modules.api for what a module can offer."""

from __future__ import annotations

from recap.modules.api import ImageContext, Module

MODULE = Module()


@MODULE.analysis(description="Number of nuclei and their mean area (px)")
def nuclei_area(ctx: ImageContext) -> dict:
    table = ctx.require_table()
    return {"nuclei": len(table), "mean_area_px": round(float(table.area.mean()), 1) if len(table) else None}
