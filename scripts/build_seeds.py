"""Rebuild database/seeds/places.csv.gz.

Usage: python scripts/build_seeds.py cities15000.zip ne_50m_admin_0_countries.geojson
Cities: GeoNames cities15000 (CC BY 4.0). Countries: Natural Earth (public domain).
"""

import csv
import gzip
import io
import json
import sys
import zipfile
from pathlib import Path

cities, countries = sys.argv[1:3]
out = Path(__file__).resolve().parents[1] / "database" / "seeds" / "places.csv.gz"


def coords(node):
    if isinstance(node[0], (int, float)):
        yield node
    else:
        for child in node:
            yield from coords(child)


rows = []
for i, f in enumerate(json.loads(Path(countries).read_text())["features"]):
    p = f["properties"]
    # The bounding box of the largest polygon: overseas parts would otherwise zoom out to the whole world.
    polys = f["geometry"]["coordinates"] if f["geometry"]["type"] == "MultiPolygon" else [f["geometry"]["coordinates"]]
    boxes = []
    for poly in polys:
        pts = list(coords(poly))
        xs, ys = [c[0] for c in pts], [c[1] for c in pts]
        boxes.append((min(xs), min(ys), max(xs), max(ys)))
    box = max(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
    iso = p["ISO_A2_EH"] if p["ISO_A2_EH"] != "-99" else ""
    rows.append([-(i + 1), "country", p["NAME_LONG"], p["NAME_LONG"], iso, p["LABEL_Y"], p["LABEL_X"],
                 max(int(p["POP_EST"]), 0), " ".join(f"{v:.3f}" for v in box)])
with zipfile.ZipFile(cities) as z, z.open("cities15000.txt") as fh:
    for line in io.TextIOWrapper(fh, "utf-8"):
        c = line.rstrip("\n").split("\t")
        rows.append([c[0], "city", c[1], c[2] or c[1], c[8], c[4], c[5], c[14], ""])
with gzip.GzipFile(out, "wb", mtime=0) as gz, io.TextIOWrapper(gz, "utf-8", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["id", "kind", "name", "ascii_name", "country", "latitude", "longitude", "population", "bbox"])
    w.writerows(rows)
print(len(rows), out.stat().st_size)
