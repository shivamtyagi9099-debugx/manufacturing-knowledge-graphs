"""Multimodal part: register a new photo in the graph (store-and-label) and draw
the bounding boxes stored on (:Image)-[:SHOWS {bbox}]->(:Defect)."""
from __future__ import annotations

import csv
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

from .config import KG_DIR, OUT_DIR

UPLOADS_CSV = KG_DIR / "plant" / "uploads.csv"
UPLOAD_FIELDS = ["id", "file", "caption", "width", "height", "licence", "machine_id", "inspection_id", "defect_id",
                 "x1", "y1", "x2", "y2", "annotated_by", "annotated_on"]

from . import cypher_lib


def _q(name: str) -> str:
    return cypher_lib.library("images.cypher")[name]


def register_image(graph, file: Path, defect_id: str, bbox: list[int] | None, machine_id: str | None,
                   inspection_id: str | None, by: str, caption: str, licence: str) -> str:
    from PIL import Image

    file = Path(file).expanduser()
    if not file.is_file():
        raise FileNotFoundError(file)
    exists = graph.read(_q("defect_exists"), id=defect_id)
    if not exists:
        raise ValueError(f"Defect {defect_id} does not exist (see kg/knowledge/defects.csv)")
    if machine_id and not graph.read(_q("machine_exists"), id=machine_id):
        raise ValueError(f"Machine {machine_id} does not exist")
    if inspection_id and not graph.read(_q("inspection_exists"), id=inspection_id):
        raise ValueError(f"Inspection {inspection_id} does not exist")
    with Image.open(file) as im:
        width, height = im.size
    if bbox:
        x1, y1, x2, y2 = bbox
        if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
            raise ValueError(f"bounding box {bbox} is outside the {width}x{height} image")

    rows = []
    if UPLOADS_CSV.is_file():
        with UPLOADS_CSV.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
    image_id = f"IMG-U-{len(rows) + 1:03d}"
    dest_dir = KG_DIR / "images" / "uploads"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{image_id}{file.suffix.lower()}"
    shutil.copyfile(file, dest)
    rel_file = f"uploads/{dest.name}"
    today = date.today().isoformat()

    graph.write(_q("register_image"), id=image_id, file=rel_file, caption=caption, width=width, height=height,
                licence=licence, defect_id=defect_id, bbox=bbox, annotated_by=by, annotated_on=today,
                machine_id=machine_id or "", inspection_id=inspection_id or "")
    # keep the CSV (the source of truth) in sync, so a rebuild keeps the photo
    rows.append({"id": image_id, "file": rel_file, "caption": caption, "width": width, "height": height,
                 "licence": licence, "machine_id": machine_id or "", "inspection_id": inspection_id or "",
                 "defect_id": defect_id, "x1": bbox[0] if bbox else "", "y1": bbox[1] if bbox else "",
                 "x2": bbox[2] if bbox else "", "y2": bbox[3] if bbox else "", "annotated_by": by, "annotated_on": today})
    with UPLOADS_CSV.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=UPLOAD_FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return image_id


def _font(size: int):
    from PIL import ImageFont
    for name in ("Arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf", "DejaVuSans.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def draw_boxes(graph, image_id: str, open_it: bool = True) -> Path:
    from PIL import Image, ImageDraw

    rows = graph.read(_q("image_boxes"), id=image_id)
    if not rows or not rows[0].get("file"):
        raise ValueError(f"Image {image_id} not found in the graph")
    row = rows[0]
    src = KG_DIR / "images" / row["file"]
    im = Image.open(src).convert("RGB")
    d = ImageDraw.Draw(im)
    font = _font(15)
    for box in row["boxes"]:
        if box.get("bbox"):
            x1, y1, x2, y2 = box["bbox"]
            d.rectangle((x1, y1, x2, y2), outline=(255, 40, 40), width=3)
            d.text((x1 + 3, max(0, y1 - 18)), box.get("defect") or "", fill=(255, 60, 60), font=font)
    OUT_DIR.mkdir(exist_ok=True)
    out = OUT_DIR / f"{image_id}-boxes.png"
    im.save(out)
    if open_it:
        opener = {"darwin": ["open"], "win32": ["cmd", "/c", "start", ""]}.get(sys.platform, ["xdg-open"])
        try:
            subprocess.run(opener + [str(out)], check=False)
        except OSError:
            pass
    return out
