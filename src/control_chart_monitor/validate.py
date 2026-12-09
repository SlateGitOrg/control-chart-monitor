"""Static validation of the PBIP project against the exported data and the metric registry."""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .metrics import METRICS
from .schema import LIMIT_COLUMNS, MAX_DATA_BYTES, TABLES

__all__ = [
    "Model",
    "ValidationReport",
    "parse_model",
    "validate_project",
]

_PROPERTY = re.compile(r"^(\w+)\s*:\s*(.*)$")
_BARE_FLAGS = {"isHidden", "isKey", "isDefault"}
_STDEV = re.compile(r"\b(?:STDEV|STDEVX|VAR|VARX)(?:\.S|\.P)?\s*\(", re.IGNORECASE)
_QUALIFIED = re.compile(r"(?:'([^']+)'|\b([A-Za-z_][A-Za-z0-9_]*))\[([^\]]+)\]")
_BARE = re.compile(r"\[([^\]]+)\]")
_STRING = re.compile(r'"(?:[^"]|"")*"')
_OBJECT_START = re.compile(
    r"^(?:table|column|measure|expression|partition|hierarchy|relationship|role|culture|model|"
    r"database)\b"
)


@dataclass
class Column:
    name: str
    data_type: str = ""
    summarize_by: str = ""
    source_column: str = ""


@dataclass
class Measure:
    name: str
    table: str
    expression: str


@dataclass
class TableDef:
    name: str
    columns: dict[str, Column] = field(default_factory=dict)
    measures: dict[str, Measure] = field(default_factory=dict)


@dataclass
class Relationship:
    from_table: str
    from_column: str
    to_table: str
    to_column: str


@dataclass
class Model:
    tables: dict[str, TableDef]
    relationships: list[Relationship]
    refs: list[str]


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors

    def fail(self, check: str, message: str) -> None:
        self.errors.append(f"[{check}] {message}")


def _unquote(name: str) -> str:
    name = name.strip()
    if len(name) >= 2 and name[0] == "'" and name[-1] == "'":
        return name[1:-1].replace("''", "'")
    return name


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip("\t"))


def _parse_table(text: str) -> TableDef:
    lines = text.splitlines()
    table = TableDef(_unquote(lines[0].split(None, 1)[1]))
    current: Column | Measure | None = None
    for raw in lines[1:]:
        if not raw.strip() or raw.lstrip().startswith("///"):
            continue
        level = _indent(raw)
        body = raw.strip()
        if level == 1:
            current = None
            if body.startswith("column "):
                col = Column(_unquote(body[len("column ") :]))
                table.columns[col.name] = col
                current = col
            elif body.startswith("measure "):
                head, _, expr = body[len("measure ") :].partition(" = ")
                m = Measure(_unquote(head), table.name, expr.strip())
                table.measures[m.name] = m
                current = m
        elif level >= 2 and current is not None:
            prop = _PROPERTY.match(body)
            if isinstance(current, Column):
                if prop and prop.group(1) == "dataType":
                    current.data_type = prop.group(2)
                elif prop and prop.group(1) == "summarizeBy":
                    current.summarize_by = prop.group(2)
                elif prop and prop.group(1) == "sourceColumn":
                    current.source_column = prop.group(2)
            elif isinstance(current, Measure) and not (
                (prop and prop.group(1) in {"formatString", "lineageTag", "displayFolder"})
                or body in _BARE_FLAGS
            ):
                current.expression += " " + body
    return table


def parse_model(semantic_model: Path) -> Model:
    """Parse the TMDL files of a semantic model folder into tables, measures and relationships."""
    definition = semantic_model / "definition"
    tables = {}
    for path in sorted((definition / "tables").glob("*.tmdl")):
        t = _parse_table(path.read_text(encoding="utf-8"))
        tables[t.name] = t
    rels: list[Relationship] = []
    rel_path = definition / "relationships.tmdl"
    if rel_path.exists():
        props: dict[str, str] = {}
        for raw in rel_path.read_text(encoding="utf-8").splitlines() + ["relationship end"]:
            if raw.startswith("relationship "):
                if "fromColumn" in props and "toColumn" in props:
                    ft, _, fc = props["fromColumn"].partition(".")
                    tt, _, tc = props["toColumn"].partition(".")
                    rels.append(Relationship(ft, fc, tt, tc))
                props = {}
            else:
                m = _PROPERTY.match(raw.strip())
                if m:
                    props[m.group(1)] = m.group(2).strip()
    refs = [
        line.split()[2]
        for line in (definition / "model.tmdl").read_text(encoding="utf-8").splitlines()
        if line.startswith("ref table ")
    ]
    return Model(tables, rels, refs)


def _parse_cell(value: str, dtype: str) -> bool:
    try:
        if dtype == "int64":
            int(value)
        elif dtype == "double":
            float(value)
        elif dtype == "dateTime":
            date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _read_csv(path: Path) -> tuple[list[str], list[list[str]]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header = next(reader, [])
        return header, list(reader)


def _check_data(model: Model, data_dir: Path, rep: ValidationReport) -> dict[str, list[list[str]]]:
    rows_by_table: dict[str, list[list[str]]] = {}
    total = 0
    for name, table in model.tables.items():
        path = data_dir / f"{name}.csv"
        if not path.exists():
            rep.fail("data", f"{path.name} is missing for table {name}")
            continue
        total += path.stat().st_size
        header, rows = _read_csv(path)
        rows_by_table[name] = rows
        expected = list(table.columns)
        if header != expected:
            missing = [c for c in expected if c not in header]
            extra = [c for c in header if c not in expected]
            rep.fail(
                "header",
                f"{path.name}: header differs from the model (missing {missing}, extra {extra})",
            )
            continue
        for idx, (cname, col) in enumerate(table.columns.items()):
            bad = sum(1 for r in rows if not _parse_cell(r[idx], col.data_type))
            if bad:
                rep.fail("types", f"{name}.{cname}: {bad} cells do not parse as {col.data_type}")
        contract = TABLES.get(name)
        if contract is not None:
            declared = [(c.name, c.data_type) for c in table.columns.values()]
            if declared != contract:
                rep.fail(
                    "schema", f"{name}: columns or types differ from control_chart_monitor.schema"
                )
    if total > MAX_DATA_BYTES:
        rep.fail("size", f"data folder is {total} bytes, over the {MAX_DATA_BYTES} byte limit")
    rep.counts["data_bytes"] = total
    for name in TABLES:
        if name not in model.tables:
            rep.fail("model", f"table {name} is not defined in the semantic model")
    return rows_by_table


def _check_relationships(
    model: Model, rows: dict[str, list[list[str]]], rep: ValidationReport
) -> None:
    for rel in model.relationships:
        label = f"{rel.from_table}.{rel.from_column} -> {rel.to_table}.{rel.to_column}"
        ft, tt = model.tables.get(rel.from_table), model.tables.get(rel.to_table)
        if not ft or not tt or rel.from_column not in ft.columns or rel.to_column not in tt.columns:
            rep.fail("relationship", f"{label}: column does not exist")
            continue
        if rel.from_table not in rows or rel.to_table not in rows:
            continue
        fidx = list(ft.columns).index(rel.from_column)
        tidx = list(tt.columns).index(rel.to_column)
        one = [r[tidx] for r in rows[rel.to_table]]
        if len(set(one)) != len(one):
            rep.fail("relationship", f"{label}: the one side is not unique")
        orphans = {r[fidx] for r in rows[rel.from_table]} - set(one)
        if orphans:
            rep.fail("relationship", f"{label}: {len(orphans)} keys have no match on the one side")
    rep.counts["relationships"] = len(model.relationships)
    declared = set(model.refs)
    for name in model.tables:
        if name not in declared:
            rep.fail("model", f"model.tmdl has no 'ref table {name}'")


def _dax_refs(expression: str) -> tuple[list[tuple[str, str]], list[str]]:
    text = _STRING.sub('""', expression)
    qualified = [(q or u, c) for q, u, c in _QUALIFIED.findall(text)]
    rest = _QUALIFIED.sub(" ", text)
    return qualified, _BARE.findall(rest)


def _check_measures(model: Model, rep: ValidationReport) -> None:
    measures = {m.name: m for t in model.tables.values() for m in t.measures.values()}
    registry = {m.name: m for m in METRICS}
    for name in sorted(set(measures) - set(registry)):
        rep.fail("registry", f"measure '{name}' is not in control_chart_monitor.metrics")
    for name in sorted(set(registry) - set(measures)):
        rep.fail("registry", f"registered metric '{name}' has no measure in the model")
    for name, measure in measures.items():
        if name in registry and registry[name].table != measure.table:
            rep.fail(
                "registry", f"'{name}' is on {measure.table}, registry says {registry[name].table}"
            )
        qualified, bare = _dax_refs(measure.expression)
        for table, column in qualified:
            t = model.tables.get(table)
            if t is None or (column not in t.columns and column not in t.measures):
                rep.fail("dax", f"'{name}' refers to {table}[{column}], which does not exist")
        for ref in bare:
            if ref not in measures:
                rep.fail("dax", f"'{name}' refers to [{ref}], which is not a measure")
        if _STDEV.search(measure.expression):
            rep.fail(
                "lint",
                f"'{name}' uses a standard deviation or variance function; control limits must "
                "come from the frozen Phase I limits (FactLimits), and no measure needs STDEV",
            )
    limits = model.tables.get("FactLimits")
    if limits is not None:
        for col in LIMIT_COLUMNS:
            c = limits.columns.get(col)
            if c is None or c.summarize_by != "none":
                rep.fail("lint", f"FactLimits[{col}] must have summarizeBy: none")
    rep.counts["measures"] = len(measures)


def _walk_fields(node: object, aliases: dict[str, str] | None = None):
    """Yield (kind, table, property) for every field reference, resolving filter aliases."""
    aliases = aliases or {}
    if isinstance(node, dict):
        sources = node.get("From")
        if isinstance(sources, list):
            aliases = {
                src["Name"]: src["Entity"]
                for src in sources
                if isinstance(src, dict) and "Name" in src and "Entity" in src
            }
        for kind in ("Column", "Measure"):
            inner = node.get(kind)
            if isinstance(inner, dict) and "Property" in inner:
                ref = inner.get("Expression", {}).get("SourceRef", {})
                yield (
                    kind,
                    ref.get("Entity") or aliases.get(ref.get("Source", "")),
                    inner["Property"],
                )
        for value in node.values():
            yield from _walk_fields(value, aliases)
    elif isinstance(node, list):
        for value in node:
            yield from _walk_fields(value, aliases)


def _check_report(project: Path, model: Model, rep: ValidationReport) -> None:
    measures = {m.name: m for t in model.tables.values() for m in t.measures.values()}
    pbip = json.loads(project.read_text(encoding="utf-8"))
    report_dir = None
    for art in pbip.get("artifacts", []):
        if "report" in art:
            report_dir = (project.parent / art["report"]["path"]).resolve()
    if report_dir is None or not report_dir.is_dir():
        rep.fail("report", "the .pbip file does not point at an existing report folder")
        return
    pbir = json.loads((report_dir / "definition.pbir").read_text(encoding="utf-8"))
    target = (report_dir / pbir["datasetReference"]["byPath"]["path"]).resolve()
    if not (target / "definition").is_dir():
        rep.fail("report", "definition.pbir does not point at the semantic model folder")
    pages_dir = report_dir / "definition" / "pages"
    order = json.loads((pages_dir / "pages.json").read_text(encoding="utf-8"))["pageOrder"]
    on_disk = sorted(p.name for p in pages_dir.iterdir() if p.is_dir())
    if sorted(order) != on_disk:
        rep.fail("report", f"pageOrder {sorted(order)} does not match page folders {on_disk}")
    visuals = 0
    for path in sorted(pages_dir.glob("*/visuals/*/visual.json")):
        visuals += 1
        data = json.loads(path.read_text(encoding="utf-8"))
        for kind, entity, prop in _walk_fields(data):
            where = f"{path.parent.name}: {entity}.{prop}"
            table = model.tables.get(entity or "")
            if table is None:
                rep.fail("binding", f"{where}: unknown table")
            elif kind == "Column" and prop not in table.columns:
                rep.fail("binding", f"{where}: unknown column")
            elif kind == "Measure" and prop not in table.measures:
                host = measures[prop].table if prop in measures else "nowhere"
                rep.fail("binding", f"{where}: measure lives on {host}")
    rep.counts["pages"] = len(order)
    rep.counts["visuals"] = visuals


def _check_tmdl_descriptions(semantic_model: Path, rep: ValidationReport) -> None:
    """A TMDL description (``///``) must sit directly above the object it describes."""
    for path in sorted((semantic_model / "definition").rglob("*.tmdl")):
        lines = path.read_text(encoding="utf-8").splitlines()
        for idx, raw in enumerate(lines):
            if not raw.lstrip().startswith("///"):
                continue
            nxt = next((n for n in lines[idx + 1 :] if n.strip()), None)
            where = f"{path.name}:{idx + 1}"
            if nxt is None:
                rep.fail("tmdl", f"{where}: description has no object after it")
            elif _indent(nxt) != _indent(raw) or not _OBJECT_START.match(nxt.strip()):
                rep.fail(
                    "tmdl",
                    f"{where}: description must come directly before the object it describes",
                )


def validate_project(project: str | Path, data_dir: str | Path) -> ValidationReport:
    """Run every static check on ``project`` (the .pbip file) against ``data_dir``."""
    project = Path(project)
    rep = ValidationReport()
    semantic = project.parent / f"{project.stem}.SemanticModel"
    model = parse_model(semantic)
    _check_tmdl_descriptions(semantic, rep)
    rep.counts["tables"] = len(model.tables)
    rows = _check_data(model, Path(data_dir), rep)
    _check_relationships(model, rows, rep)
    _check_measures(model, rep)
    _check_report(project, model, rep)
    return rep
