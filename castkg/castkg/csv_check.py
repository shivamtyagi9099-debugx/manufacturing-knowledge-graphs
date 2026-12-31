"""Check the hand-written CSV files BEFORE loading them into Neo4j.

The database enforces uniqueness (01_constraints.cypher). Everything else a
relational database would enforce with NOT NULL / FOREIGN KEY / CHECK constraints
is checked here: required fields, references to existing ids, allowed values,
numbers, dates, files that must exist. Run it with:  python -m castkg csv-check
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .config import KG_DIR


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def read_rows(rel_path: str, kg_dir: Path = KG_DIR) -> list[dict[str, str]]:
    path = kg_dir / rel_path
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(f)]


def _split(value: str) -> list[str]:
    return [v.strip() for v in value.split("|") if v.strip()]


NODE_FILES = {
    # file: (required columns)
    "sources.csv": ["id", "title", "kind"],
    "knowledge/defects.csv": ["id", "name", "category", "description", "source_ids"],
    "knowledge/causes.csv": ["id", "name", "description", "source_ids"],
    "knowledge/parameters.csv": ["id", "name", "unit", "source_ids"],
    "knowledge/procedures.csv": ["id", "name", "kind", "steps", "source_ids"],
    "knowledge/inspection_methods.csv": ["id", "name", "finds", "source_ids"],
    "knowledge/components.csv": ["id", "name", "source_ids", "process"],
    "knowledge/parts.csv": ["id", "name", "component_id", "unit_cost_inr", "lead_time_days"],
    "plant/machines.csv": ["id", "name", "line", "product", "process"],
    "plant/dies.csv": ["id", "product", "machine_id", "rated_life_shots", "shots_to_date", "last_maintenance"],
    "plant/bins.csv": ["id", "warehouse"],
    "plant/castings.csv": ["id", "cast_date", "machine_id", "die_id"],
    "plant/inspections.csv": ["id", "casting_id", "method_id", "date", "result"],
    "plant/inspection_images.csv": ["id", "kind", "file", "inspection_id"],
    "plant/sop_diagrams.csv": ["id", "file", "procedure_id"],
    "plant/uploads.csv": ["id", "file", "defect_id"],
    "documents/documents.csv": ["id", "title", "kind", "file"],
}

# relationship file: [(column, node file it must reference)]
REL_FILES = {
    "knowledge/defect_causes.csv": [("defect_id", "knowledge/defects.csv"), ("cause_id", "knowledge/causes.csv")],
    "knowledge/defect_relations.csv": [("defect_id", "knowledge/defects.csv"), ("related_defect_id", "knowledge/defects.csv")],
    "knowledge/cause_parameters.csv": [("cause_id", "knowledge/causes.csv"), ("parameter_id", "knowledge/parameters.csv")],
    "knowledge/cause_components.csv": [("cause_id", "knowledge/causes.csv"), ("component_id", "knowledge/components.csv")],
    "knowledge/cause_procedures.csv": [("cause_id", "knowledge/causes.csv"), ("procedure_id", "knowledge/procedures.csv")],
    "knowledge/defect_repairs.csv": [("defect_id", "knowledge/defects.csv"), ("procedure_id", "knowledge/procedures.csv")],
    "knowledge/defect_detection.csv": [("defect_id", "knowledge/defects.csv"), ("method_id", "knowledge/inspection_methods.csv")],
    "knowledge/procedure_components.csv": [("procedure_id", "knowledge/procedures.csv"), ("component_id", "knowledge/components.csv")],
    "knowledge/procedure_parts.csv": [("procedure_id", "knowledge/procedures.csv"), ("part_id", "knowledge/parts.csv")],
    "plant/machine_components.csv": [("machine_id", "plant/machines.csv"), ("component_id", "knowledge/components.csv")],
    "plant/stock.csv": [("part_id", "knowledge/parts.csv"), ("bin_id", "plant/bins.csv")],
    "plant/findings.csv": [("inspection_id", "plant/inspections.csv"), ("defect_id", "knowledge/defects.csv")],
    "plant/image_annotations.csv": [("image_id", "plant/inspection_images.csv"), ("defect_id", "knowledge/defects.csv")],
}

# knowledge facts must cite at least one source
NEEDS_SOURCE = [
    "knowledge/defect_causes.csv", "knowledge/defect_relations.csv", "knowledge/cause_parameters.csv",
    "knowledge/cause_components.csv", "knowledge/cause_procedures.csv", "knowledge/defect_repairs.csv",
    "knowledge/defect_detection.csv",
]

ENUMS = {
    ("knowledge/defects.csv", "category"): {"gas", "shrinkage", "filling", "crack", "die_related", "dimensional", "inclusion",
                                            "surface_damage", "corrosion"},
    # which production process a machine or component belongs to (die-casting line or body panel line)
    ("knowledge/components.csv", "process"): {"die_casting", "body_panel"},
    ("plant/machines.csv", "process"): {"die_casting", "body_panel"},
    ("knowledge/defects.csv", "location"): {"internal", "surface", "internal_or_surface"},
    ("knowledge/procedures.csv", "kind"): {"corrective", "repair", "measurement"},
    ("knowledge/inspection_methods.csv", "finds"): {"surface", "internal", "both"},
    ("knowledge/cause_parameters.csv", "direction"): {"too_low", "too_high", "too_high_locally", "incorrect",
                                                     "insufficient", "fluctuating", "uneven"},
    ("plant/machine_components.csv", "status"): {"ok", "degraded", "worn", "attention", "failed"},
    ("plant/inspections.csv", "result"): {"pass", "rework", "scrap"},
    ("plant/findings.csv", "severity"): {"minor", "major", "critical"},
    ("documents/documents.csv", "kind"): {"tech_note", "sop", "maintenance_log"},
}

INT_COLUMNS = {
    "knowledge/parts.csv": ["unit_cost_inr", "lead_time_days"],
    "knowledge/procedure_parts.csv": ["qty"],
    "plant/stock.csv": ["qty_on_hand", "reorder_level"],
    "plant/dies.csv": ["rated_life_shots", "shots_to_date"],
    "plant/machines.csv": ["tonnage_t"],
}
DATE_COLUMNS = {
    "plant/dies.csv": ["last_maintenance"],
    "plant/stock.csv": ["last_counted"],
    "plant/castings.csv": ["cast_date"],
    "plant/inspections.csv": ["date"],
}
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-#]*$")


def check(kg_dir: Path = KG_DIR) -> Report:
    rep = Report()
    ids: dict[str, set[str]] = {}
    tables: dict[str, list[dict[str, str]]] = {}

    def load(rel: str) -> list[dict[str, str]] | None:
        if rel in tables:
            return tables[rel]
        path = kg_dir / rel
        if not path.is_file():
            rep.errors.append(f"{rel}: file is missing")
            return None
        tables[rel] = read_rows(rel, kg_dir)
        rep.counts[rel] = len(tables[rel])
        return tables[rel]

    # ---- node files: required columns, unique ids, id format
    for rel, required in NODE_FILES.items():
        rows = load(rel)
        if rows is None:
            continue
        seen: set[str] = set()
        with (kg_dir / rel).open(encoding="utf-8-sig", newline="") as f:
            header = next(csv.reader(f), [])
        for col in required:
            if col not in header:
                rep.errors.append(f"{rel}: missing column '{col}'")
        for n, row in enumerate(rows, start=2):
            for col in required:
                if col in header and not row.get(col):
                    rep.errors.append(f"{rel} line {n}: '{col}' is empty")
            rid = row.get("id", "")
            if rid and not ID_PATTERN.match(rid):
                rep.errors.append(f"{rel} line {n}: id '{rid}' has invalid characters")
            if rid in seen:
                rep.errors.append(f"{rel} line {n}: duplicate id '{rid}'")
            seen.add(rid)
        ids[rel] = seen

    all_ids: dict[str, str] = {}
    for rel, s in ids.items():
        for i in s:
            if i in all_ids:
                rep.errors.append(f"id '{i}' is used in both {all_ids[i]} and {rel}")
            all_ids[i] = rel

    source_ids = ids.get("sources.csv", set())

    # ---- relationship files: references must exist
    for rel, refs in REL_FILES.items():
        rows = load(rel)
        if rows is None:
            continue
        seen_pairs: set[tuple[str, ...]] = set()
        for n, row in enumerate(rows, start=2):
            key = tuple(row.get(c, "") for c, _ in refs)
            if key in seen_pairs:
                rep.warnings.append(f"{rel} line {n}: duplicate row {key}")
            seen_pairs.add(key)
            for col, target in refs:
                value = row.get(col, "")
                if not value:
                    rep.errors.append(f"{rel} line {n}: '{col}' is empty")
                elif value not in ids.get(target, set()):
                    rep.errors.append(f"{rel} line {n}: {col} '{value}' does not exist in {target}")

    # ---- foreign keys inside node files
    fk_in_nodes = [
        ("knowledge/parts.csv", "component_id", "knowledge/components.csv"),
        ("plant/dies.csv", "machine_id", "plant/machines.csv"),
        ("plant/castings.csv", "machine_id", "plant/machines.csv"),
        ("plant/castings.csv", "die_id", "plant/dies.csv"),
        ("plant/inspections.csv", "casting_id", "plant/castings.csv"),
        ("plant/inspections.csv", "method_id", "knowledge/inspection_methods.csv"),
        ("plant/inspection_images.csv", "inspection_id", "plant/inspections.csv"),
        ("plant/sop_diagrams.csv", "procedure_id", "knowledge/procedures.csv"),
        ("plant/uploads.csv", "defect_id", "knowledge/defects.csv"),
    ]
    for rel, col, target in fk_in_nodes:
        for n, row in enumerate(tables.get(rel, []), start=2):
            if row.get(col) and row[col] not in ids.get(target, set()):
                rep.errors.append(f"{rel} line {n}: {col} '{row[col]}' does not exist in {target}")
    for n, row in enumerate(tables.get("plant/uploads.csv", []), start=2):
        if row.get("machine_id") and row["machine_id"] not in ids.get("plant/machines.csv", set()):
            rep.errors.append(f"plant/uploads.csv line {n}: machine_id '{row['machine_id']}' does not exist")
        if row.get("inspection_id") and row["inspection_id"] not in ids.get("plant/inspections.csv", set()):
            rep.errors.append(f"plant/uploads.csv line {n}: inspection_id '{row['inspection_id']}' does not exist")

    # ---- source ids (node files and relationship files)
    for rel in list(NODE_FILES) + NEEDS_SOURCE + ["knowledge/procedure_parts.csv", "knowledge/procedure_components.csv"]:
        for n, row in enumerate(tables.get(rel, []), start=2):
            if "source_ids" not in row:
                continue
            values = _split(row.get("source_ids", ""))
            if rel in NEEDS_SOURCE and not values:
                rep.errors.append(f"{rel} line {n}: a knowledge fact needs at least one source id")
            for sid in values:
                if sid not in source_ids:
                    rep.errors.append(f"{rel} line {n}: source id '{sid}' is not in sources.csv")

    # ---- enums, numbers, dates
    for (rel, col), allowed in ENUMS.items():
        for n, row in enumerate(tables.get(rel, []), start=2):
            if row.get(col) and row[col] not in allowed:
                rep.errors.append(f"{rel} line {n}: {col} '{row[col]}' is not one of {sorted(allowed)}")
    for rel, cols in INT_COLUMNS.items():
        for n, row in enumerate(tables.get(rel, []), start=2):
            for col in cols:
                v = row.get(col, "")
                if v and not re.fullmatch(r"-?\d+", v):
                    rep.errors.append(f"{rel} line {n}: {col} '{v}' is not a whole number")
    for rel, cols in DATE_COLUMNS.items():
        for n, row in enumerate(tables.get(rel, []), start=2):
            for col in cols:
                v = row.get(col, "")
                try:
                    if v:
                        date.fromisoformat(v)
                except ValueError:
                    rep.errors.append(f"{rel} line {n}: {col} '{v}' is not a date (YYYY-MM-DD)")

    # ---- every part needs a stock record
    stocked = {r["part_id"] for r in tables.get("plant/stock.csv", [])}
    for pid in sorted(ids.get("knowledge/parts.csv", set()) - stocked):
        rep.warnings.append(f"part {pid} has no row in plant/stock.csv")

    # ---- files that must exist, bounding boxes inside the image
    sizes: dict[str, tuple[int, int]] = {}
    for rel in ("plant/inspection_images.csv", "plant/sop_diagrams.csv", "plant/uploads.csv"):
        for n, row in enumerate(tables.get(rel, []), start=2):
            f = kg_dir / "images" / row.get("file", "")
            if not f.is_file():
                rep.errors.append(f"{rel} line {n}: image file kg/images/{row.get('file')} not found")
            try:
                sizes[row["id"]] = (int(row.get("width") or 0), int(row.get("height") or 0))
            except ValueError:
                rep.errors.append(f"{rel} line {n}: width/height must be whole numbers")
    for rel in ("plant/image_annotations.csv", "plant/uploads.csv"):
        for n, row in enumerate(tables.get(rel, []), start=2):
            coords = [row.get(k, "") for k in ("x1", "y1", "x2", "y2")]
            if not any(coords):
                continue
            try:
                x1, y1, x2, y2 = (int(c) for c in coords)
            except ValueError:
                rep.errors.append(f"{rel} line {n}: bounding box must be 4 whole numbers")
                continue
            w, h = sizes.get(row.get("image_id") or row.get("id"), (0, 0))
            if not (0 <= x1 < x2 and 0 <= y1 < y2) or (w and x2 > w) or (h and y2 > h):
                rep.errors.append(f"{rel} line {n}: bounding box {coords} is outside the image ({w}x{h})")
    for n, row in enumerate(tables.get("documents/documents.csv", []), start=2):
        if not (kg_dir / "documents" / row.get("file", "")).is_file():
            rep.errors.append(f"documents/documents.csv line {n}: kg/documents/{row.get('file')} not found")

    # ---- every defect should have causes, every cause a fix
    caused = {r["defect_id"] for r in tables.get("knowledge/defect_causes.csv", [])}
    for d in sorted(ids.get("knowledge/defects.csv", set()) - caused):
        rep.warnings.append(f"defect {d} has no causes yet (knowledge/defect_causes.csv)")
    fixed = {r["cause_id"] for r in tables.get("knowledge/cause_procedures.csv", [])}
    for c in sorted(ids.get("knowledge/causes.csv", set()) - fixed):
        rep.warnings.append(f"cause {c} has no corrective procedure yet (knowledge/cause_procedures.csv)")
    return rep
