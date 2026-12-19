"""Population, area and neighbours for every Indian pincode.

Inputs (downloaded, not kept in git):
  * Pincode boundaries: India Post "All India Pincode Boundary" (Open Government Licence – India), simplified copy
    split by state, from https://geo.bharatviz.org/geojsons/pincodes/<state>.geojson
  * Population: GHSL GHS-POP R2023A, 2025 epoch, 30 arc-second grid (European Commission JRC, CC BY 4.0),
    https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_POP_GLOBE_R2023A/GHS_POP_E2025_GLOBE_R2023A_4326_30ss/V1-0/
    GHSL accounts for building height, so dense high-rise cities are counted far better than with WorldPop's 2026 grid
    (which put Bengaluru at about 7 million and Mumbai at about 5 million). A WorldPop file also works.

Output: one GeoJSON with a feature per pincode: pincode, office names, district, state, population (people whose
100 m cell centre falls inside the boundary), area in km², centre point and the pincodes that share a border.
Load it with:  python -m app.market_data.load_areas <file>   (from services/api)

Needs rasterio, shapely and numpy (a separate tools environment; the application itself does not use them):
  python -m venv .venv && .venv/Scripts/pip install rasterio shapely numpy
  .venv/Scripts/python tools/geodata/pincode_population.py <boundaries folder> <population .tif> <output .geojson> [post offices .csv]

The optional post office CSV (pincode, office_name, district, state, lat, lon) lists offices of pincodes that have no
boundary; their pincodes get approximate areas (flagged "approximate") from the land no boundary covers.
"""
import csv
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import rasterio
import rasterio.transform
from affine import Affine
from rasterio import features
from rasterio.features import geometry_mask, rasterize
from rasterio.windows import Window, from_bounds
from shapely import make_valid, union_all
from shapely.geometry import box, mapping, shape
from shapely.strtree import STRtree

TOUCH = 0.0005        # about 50 m: simplified boundaries leave slivers, so pincodes this close count as neighbours
DRAW = 0.0003         # simplification for map drawing, about 30 m
MIN_SHARED = 0.002    # ignore neighbours that only meet at a point (about 200 m of shared edge, in degrees)


def km2(geom) -> float:
    lat = geom.centroid.y
    return geom.area * 111.32 * 111.32 * math.cos(math.radians(lat))


FINE = 0.001          # about 110 m: the grid used to share uncovered land among pincodes that have no boundary
REACH_KM = 3.0        # uncovered land further than this from a post office stays unassigned


def gap_areas(geoms: list, offices_csv: str) -> dict[str, dict]:
    """Approximate areas for pincodes missing from the boundary file: land not covered by any boundary goes to the
    nearest post office of a missing pincode (within REACH_KM). Returns {pincode: {geometry, offices, district, state}}."""
    rows = []
    with open(offices_csv, encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            try:
                rows.append((r['pincode'], float(r['lat']), float(r['lon']), r))
            except ValueError:
                continue
    pad = REACH_KM / 100
    boxes = [[lon - pad, lat - pad, lon + pad, lat + pad, [i]] for i, (_, lat, lon, _) in enumerate(rows)]
    merged = True
    while merged:   # merge overlapping windows so neighbouring missing pincodes compete for the same land
        merged, out = False, []
        for b in boxes:
            for o in out:
                if b[0] <= o[2] and o[0] <= b[2] and b[1] <= o[3] and o[1] <= b[3]:
                    o[0], o[1], o[2], o[3] = min(o[0], b[0]), min(o[1], b[1]), max(o[2], b[2]), max(o[3], b[3])
                    o[4] += b[4]
                    merged = True
                    break
            else:
                out.append(b)
        boxes = out
    tree = STRtree(geoms)
    found: dict[str, dict] = {}
    for minx, miny, maxx, maxy, members in boxes:
        width, height = int(math.ceil((maxx - minx) / FINE)), int(math.ceil((maxy - miny) / FINE))
        transform = rasterio.transform.from_origin(minx, maxy, FINE, FINE)
        nearby = [geoms[j] for j in tree.query(box(minx, miny, maxx, maxy))]
        covered = rasterize([(mapping(g), 1) for g in nearby], out_shape=(height, width), transform=transform, fill=0, dtype='uint8') if nearby else np.zeros((height, width), 'uint8')
        ys = maxy - (np.arange(height) + 0.5) * FINE
        xs = minx + (np.arange(width) + 0.5) * FINE
        kx = 111.32 * math.cos(math.radians((miny + maxy) / 2))
        best = np.full((height, width), np.inf)
        owner = np.full((height, width), -1, 'int32')
        for i in members:
            _, lat, lon, _ = rows[i]
            d = np.hypot(((ys - lat) * 111.32)[:, None], ((xs - lon) * kx)[None, :])
            closer = d < best
            best[closer], owner[closer] = d[closer], i
        owner[(covered == 1) | (best > REACH_KM)] = -1
        pins = {rows[i][0] for i in members}
        for pin in pins:
            mask = np.isin(owner, [i for i in members if rows[i][0] == pin])
            if not mask.any():
                continue
            shapes_ = [shape(g) for g, v in features.shapes(mask.astype('uint8'), mask=mask, transform=transform) if v == 1]
            geom = make_valid(union_all(shapes_))
            entry = found.setdefault(pin, {'parts': [], 'offices': set(), 'district': '', 'state': ''})
            entry['parts'].append(geom)
            for i in members:
                if rows[i][0] == pin:
                    entry['offices'].add(rows[i][3]['office_name'])
                    entry['district'], entry['state'] = rows[i][3]['district'], rows[i][3]['state']
    return {pin: {**e, 'geometry': make_valid(union_all(e['parts']))} for pin, e in found.items()}


def people(src, g, nodata) -> int:
    """People in a boundary. A coarse grid (e.g. 1 km) is split evenly into about 100 m pieces first, so small city
    pincodes get their share of a square rather than all or nothing."""
    factor = max(1, int(round(src.res[0] / 0.000833)))
    minx, miny, maxx, maxy = g.bounds
    win = from_bounds(minx, miny, maxx, maxy, src.transform).round_offsets(op='floor').round_lengths(op='ceil')
    win = Window(win.col_off - 1, win.row_off - 1, win.width + 2, win.height + 2).intersection(Window(0, 0, src.width, src.height))
    data = src.read(1, window=win).astype('float64')
    if nodata is not None:
        data[data == nodata] = 0
    data[data < 0] = 0
    if factor > 1:
        data = np.repeat(np.repeat(data, factor, axis=0), factor, axis=1) / (factor * factor)
    t = src.window_transform(win) * Affine.scale(1 / factor)
    inside = geometry_mask([mapping(g)], out_shape=data.shape, transform=t, invert=True)
    return int(round(float(data[inside].sum())))


def main(folder: str, tif: str, out: str, offices_csv: str = '') -> None:
    started = time.time()
    parts: dict[str, list] = defaultdict(list)
    info: dict[str, dict] = {}
    for f in sorted(Path(folder).glob('*.geojson')):
        for feat in json.loads(f.read_text(encoding='utf-8'))['features']:
            p = feat['properties']
            pin = str(p.get('pincode', '')).strip()
            if len(pin) != 6 or not pin.isdigit() or not feat.get('geometry'):
                continue
            geom = make_valid(shape(feat['geometry']))
            if geom.is_empty:
                continue
            parts[pin].append(geom)
            i = info.setdefault(pin, {'offices': set(), 'district': p.get('district_name') or '', 'state': p.get('state_name') or '', 'approximate': False})
            if p.get('office_name'):
                i['offices'].add(p['office_name'])
    pins = sorted(parts)
    geoms = [make_valid(union_all(parts[p])) for p in pins]
    print(f'{len(pins)} pincodes from {sum(len(v) for v in parts.values())} boundary pieces ({time.time() - started:.0f}s)', flush=True)
    if offices_csv:
        extra = gap_areas(geoms, offices_csv)
        for pin, e in sorted(extra.items()):
            if pin in info or e['geometry'].is_empty:
                continue
            pins.append(pin)
            geoms.append(e['geometry'])
            info[pin] = {'offices': e['offices'], 'district': e['district'], 'state': e['state'], 'approximate': True}
        print(f'{len(extra)} pincodes without boundaries given approximate areas from their post offices ({time.time() - started:.0f}s)', flush=True)

    population = []
    with rasterio.open(tif) as src:
        for n, g in enumerate(geoms):
            population.append(people(src, g, src.nodata))
            if n % 2000 == 0:
                print(f'  population {n}/{len(geoms)} ({time.time() - started:.0f}s)', flush=True)

    grown = [g.simplify(TOUCH / 2).buffer(TOUCH) for g in geoms]   # buffered once; simplified first to keep it quick
    tree = STRtree(grown)
    neighbours: list[list[str]] = []
    for i in range(len(geoms)):
        near = []
        for j in tree.query(grown[i], predicate='intersects'):
            if j == i:
                continue
            shared = grown[i].intersection(grown[j])
            if not shared.is_empty and shared.area / TOUCH >= MIN_SHARED:
                near.append(pins[j])
        neighbours.append(sorted(near))

    features = []
    for pin, g, pop, near in zip(pins, geoms, population, neighbours):
        c = g.representative_point()
        features.append({'type': 'Feature', 'geometry': mapping(g.simplify(DRAW, preserve_topology=True)),
                         'properties': {'pincode': pin, 'offices': sorted(info[pin]['offices'])[:20], 'district': info[pin]['district'],
                                        'state': info[pin]['state'], 'population': pop, 'area_km2': round(km2(g), 3),
                                        'lat': round(c.y, 6), 'lon': round(c.x, 6), 'neighbours': near, 'approximate': info[pin]['approximate']}})
    ghsl = 'GHS_POP' in Path(tif).name
    meta = {'population_source': 'GHSL GHS-POP R2023A, 2025 epoch (European Commission JRC, CC BY 4.0)' if ghsl else 'WorldPop 2026 constrained 100 m, R2025A (CC BY 4.0)',
            'boundary_source': 'India Post All India Pincode Boundary (OGL India), simplified copy via geo.bharatviz.org',
            'population_year': 2025 if ghsl else 2026}
    Path(out).write_text(json.dumps({'type': 'FeatureCollection', 'metadata': meta, 'features': features}, separators=(',', ':')), encoding='utf-8')
    print(f'{len(features)} pincodes, {sum(population):,} people, written to {out} ({time.time() - started:.0f}s)')


if __name__ == '__main__':
    main(*sys.argv[1:5])
