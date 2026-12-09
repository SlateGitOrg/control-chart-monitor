"""Pack rules and line economics loaded from ``packrules.yaml``."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

__all__ = ["Band", "LineConfig", "Product", "PackRules", "load_rules", "tolerable_negative_error"]


@dataclass(frozen=True)
class Band:
    from_g: float
    to_g: float
    tne_pct: float | None = None
    tne_g: float | None = None

    def tne(self, nominal_g: float) -> float:
        if self.tne_g is not None:
            return float(self.tne_g)
        assert self.tne_pct is not None
        return nominal_g * self.tne_pct / 100.0


@dataclass(frozen=True)
class Product:
    product_id: str
    name: str
    nominal_g: float


@dataclass(frozen=True)
class LineConfig:
    line_id: str
    name: str
    product_id: str
    packs_per_minute: float
    run_hours_per_year: float
    cost_per_gram: float

    @property
    def packs_per_year(self) -> float:
        return self.packs_per_minute * 60.0 * self.run_hours_per_year


@dataclass(frozen=True)
class PackRules:
    subgroup_size: int
    sample_interval_minutes: int
    max_share_below_t1: float
    t2_never_probability: float
    bands: tuple[Band, ...]
    products: dict[str, Product]
    lines: dict[str, LineConfig]

    def product_of(self, line_id: str) -> Product:
        return self.products[self.lines[line_id].product_id]

    def tne(self, nominal_g: float) -> float:
        return tolerable_negative_error(nominal_g, self.bands)


def tolerable_negative_error(nominal_g: float, bands: tuple[Band, ...]) -> float:
    """TNE in grams for a nominal quantity, from the band with from_g <= nominal < to_g."""
    for band in bands:
        if band.from_g <= nominal_g < band.to_g:
            return band.tne(nominal_g)
    raise ValueError(f"no tolerable-negative-error band covers {nominal_g} g")


def load_rules(path: str | Path = "packrules.yaml") -> PackRules:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    bands = tuple(
        Band(
            from_g=float(b["from_g"]),
            to_g=float(b["to_g"]),
            tne_pct=None if "tne_pct" not in b else float(b["tne_pct"]),
            tne_g=None if "tne_g" not in b else float(b["tne_g"]),
        )
        for b in raw["tne_bands"]
    )
    products = {
        pid: Product(pid, p["name"], float(p["nominal_g"])) for pid, p in raw["products"].items()
    }
    lines = {
        lid: LineConfig(
            line_id=lid,
            name=ln["name"],
            product_id=ln["product"],
            packs_per_minute=float(ln["packs_per_minute"]),
            run_hours_per_year=float(ln["run_hours_per_year"]),
            cost_per_gram=float(ln["cost_per_gram"]),
        )
        for lid, ln in raw["lines"].items()
    }
    return PackRules(
        subgroup_size=int(raw["subgroup_size"]),
        sample_interval_minutes=int(raw["sample_interval_minutes"]),
        max_share_below_t1=float(raw["max_share_below_t1"]),
        t2_never_probability=float(raw["t2_never_probability"]),
        bands=bands,
        products=products,
        lines=lines,
    )
