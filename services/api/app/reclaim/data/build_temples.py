"""Builds india_temples.tsv.gz: places of worship in India for the place pickers.

Sources (credited in the app and docs):
  - curated_temples.tsv: major temples checked by hand (names, other names, the town they are in or near);
  - Wikidata (CC0): items that are Hindu temples in India, with coordinates and the number of Wikipedia languages covering them;
  - OpenStreetMap (ODbL, (c) OpenStreetMap contributors): named places of worship (Hindu, Jain, Sikh, Buddhist).
Each temple gets its district, state and nearest town from india_places.tsv.gz (GeoNames). A hand-checked temple takes its location
from the best matching map entry near its town (a name containing one of its words); with no match it gets the town's location.

  python -I build_temples.py <osm.tsv> <wikidata.csv> [report.txt]
  osm.tsv: Overpass csv output (::type ::id ::lat ::lon name name:en name:mr name:hi religion, tab-separated, with header)
  wikidata.csv: query service csv (item en mr hi lat lon links)
"""
import csv, gzip, math, re, sys, unicodedata
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOWN_KM = 40        # a hand-checked temple's map entry must be this close to its town
SAME_KM = 0.6       # a Wikidata and an OpenStreetMap entry this close with a shared word are the same place
INDIA_KM = 60       # entries further than this from any listed Indian place are dropped (sea, borders)
DEITY = {'ganpati', 'ganapati', 'ganesh', 'ganesha', 'shiv', 'shiva', 'mahadev', 'hanuman', 'maruti', 'ram', 'rama', 'krishna', 'vishnu', 'durga',
         'kali', 'lakshmi', 'laxmi', 'sai', 'baba', 'datta', 'balaji', 'murugan', 'amman', 'swami', 'swamy', 'narayan', 'narayana', 'gurudwara', 'sahib'}
GENERIC = {'temple', 'mandir', 'mandiram', 'devasthan', 'kovil', 'koil', 'gudi', 'shri', 'sri', 'shree', 'the', 'of', 'and', 'devi', 'mata', 'maa'}


def fold(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode()
    return re.sub(r'\s+', ' ', s).strip()


def latin(s):
    """True for a name people can type on an English keyboard."""
    return bool(s) and sum(c.isascii() for c in s) >= 0.9 * len(s) and any(c.isalpha() for c in s)


def words(s):
    return {w for w in re.findall(r'[a-z]+', s.lower()) if len(w) > 2 and w not in GENERIC}


def km(a, b, c, d):
    p = math.pi / 180
    x = (d - b) * p * math.cos((a + c) / 2 * p); y = (c - a) * p
    return 6371 * math.hypot(x, y)


class Places:
    """Places for 'nearest town' lookups (GeoNames, in a 0.5-degree grid) and for finding a hand-checked temple's town by name:
    GeoNames first, then RECLAIM's own list in service.py (villages such as Redi or Morgaon), then post office areas."""
    def __init__(self):
        self.grid, self.by_name, self.extra = defaultdict(list), defaultdict(list), defaultdict(list)
        with gzip.open(HERE / 'india_places.tsv.gz', 'rt', encoding='utf-8') as f:
            for gid, name, kind, district, state, lat, lng, aliases, pop in (r for r in csv.reader(f, delimiter='\t') if r and not r[0].startswith('#')):
                r = (name, district, state, float(lat), float(lng), int(pop or 0))
                self.grid[(int(r[3] * 2), int(r[4] * 2))].append(r)
                for n in [name, *filter(None, aliases.split(';'))]: self.by_name[(n.lower(), state.lower())].append(r)
        own = (HERE.parent / 'service.py').read_text(encoding='utf-8')
        for name, district, state, aliases, lat, lng in re.findall(r"\('([^']+)', '(?:city|town|area)', '([^']*)', '([^']+)', '[^']*', \[([^\]]*)\], '([\d.]+)', '([\d.]+)'\)", own):
            r = (name, district, state, float(lat), float(lng), 0)
            for n in [name, *re.findall(r"'([^']+)'", aliases)]: self.extra[(n.lower(), state.lower())].append(r)
        with gzip.open(HERE / 'india_localities.tsv.gz', 'rt', encoding='utf-8') as f:
            for row in csv.reader(f, delimiter='\t'):
                if len(row) < 7 or row[0].startswith('#') or int(row[6] or 0) < 3: continue   # only areas placed better than their district's centre
                self.extra.setdefault((row[0].lower(), row[3].lower()), []).append((row[0], row[2], row[3], float(row[4]), float(row[5]), 0))

    def nearest(self, lat, lng):
        """The nearest listed place, but a city (100,000 people or more) within 25 km wins over a nearer village: a temple in
        south Mumbai is in Mumbai, not in the nearest village across the harbour."""
        best, bd, city, cd = None, 1e9, None, 1e9
        gx, gy = int(lat * 2), int(lng * 2)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for r in self.grid.get((gx + dx, gy + dy), ()):
                    d = km(lat, lng, r[3], r[4])
                    if d < bd: best, bd = r, d
                    if r[5] >= 100000 and d < cd: city, cd = r, d
        return (city, cd) if city and cd <= 25 else (best, bd)

    def town(self, name, state):
        hits = self.by_name.get((name.lower(), state.lower())) or self.extra.get((name.lower(), state.lower()))
        return hits[0] if hits else None


def load_osm(path):
    out = []
    with open(path, encoding='utf-8') as f:
        rows = csv.reader(f, delimiter='\t'); next(rows, None)
        for row in rows:
            if len(row) < 9: continue
            typ, oid, lat, lon, name, en, mr, hi, religion = row[:9]
            if not lat or not lon: continue
            main = next((fold(x) for x in (en, name) if latin(x)), '')
            if not main: continue
            others = [x for x in {name, en, mr, hi} if x and fold(x).lower() != main.lower()]
            out.append({'name': main, 'aliases': others, 'lat': float(lat), 'lng': float(lon), 'religion': religion or 'hindu',
                        'source': f'osm:{typ[0]}{oid}', 'fame': 0})
    return out


def load_wikidata(path):
    items = {}
    with open(path, encoding='utf-8') as f:
        for r in csv.DictReader(f):
            q = r['item'].rsplit('/', 1)[-1]
            if q in items or not latin(r.get('en', '')): continue
            try: lat, lng = float(r['lat']), float(r['lon'])
            except ValueError: continue
            items[q] = {'name': fold(r['en']), 'aliases': [x for x in (r.get('mr'), r.get('hi')) if x], 'lat': lat, 'lng': lng,
                        'religion': 'hindu', 'source': f'wikidata:{q}', 'fame': int(r.get('links') or 0)}
    return list(items.values())


def merge(wd, osm):
    """Wikidata entries keep their (encyclopedic) names; an OpenStreetMap entry for the same place adds its name as another name."""
    grid = defaultdict(list)
    for w in wd: grid[(round(w['lat'], 2), round(w['lng'], 2))].append(w)
    out = list(wd)
    for o in osm:
        same = None
        for dx in (-0.01, 0, 0.01):
            for dy in (-0.01, 0, 0.01):
                for w in grid.get((round(o['lat'] + dx, 2), round(o['lng'] + dy, 2)), ()):
                    # a shared word other than a god's name: two Ganpati temples on one street are different temples
                    if km(o['lat'], o['lng'], w['lat'], w['lng']) <= SAME_KM and (words(o['name']) & words(w['name'] + ' ' + ' '.join(w['aliases']))) - DEITY: same = w
        if same:
            if o['name'].lower() != same['name'].lower(): same['aliases'].append(o['name'])
            same['source'] += ' ' + o['source']
        else: out.append(o)
    return out


def main(osm_path, wd_path, report_path=None):
    places = Places(); report = []
    rows = merge(load_wikidata(wd_path), load_osm(osm_path))
    kept = []
    for r in rows:
        near, d = places.nearest(r['lat'], r['lng'])
        if not near or d > INDIA_KM: continue
        r.update(near=near[0], district=near[1], state=near[2], group=''); kept.append(r)
    by_state = defaultdict(list)
    for r in kept: by_state[r['state'].lower()].append(r)
    curated = []
    for line in (HERE / 'curated_temples.tsv').read_text(encoding='utf-8').splitlines():
        if not line.strip() or line.startswith('#'): continue
        name, aliases, town_name, state, keys, group, *anchor = line.split('\t')
        town = places.town(town_name, state); point = None
        if anchor and anchor[0].strip():   # a point to search around, for temples far from their town's centre (south Mumbai, Sabarimala)
            lat, lng = map(float, anchor[0].split(',')); point = (lat, lng)
            near, _ = places.nearest(lat, lng)
            town = (town[0] if town else town_name, town[1] if town else near[1], state, lat, lng)
        keys = [k.strip().lower() for k in keys.split(';') if k.strip()]
        if not town: report.append(f'MISSING  {name}: town {town_name} ({state}) not found'); continue
        cands = [r for r in by_state[state.lower()] if not r['group'] and any(k in (r['name'] + ' ' + ' '.join(r['aliases'])).lower() for k in keys)
                 and km(r['lat'], r['lng'], town[3], town[4]) <= TOWN_KM]
        # within 10 km of the town, the best known; otherwise the nearest (a famous namesake far away is usually another temple)
        cands.sort(key=lambda r: (km(r['lat'], r['lng'], town[3], town[4]) > 10, -r['fame'] if km(r['lat'], r['lng'], town[3], town[4]) <= 10 else 0,
                                  km(r['lat'], r['lng'], town[3], town[4])))
        if point:   # a point given by hand: the nearest entry within 2 km, or the point itself
            cands = sorted((r for r in cands if km(r['lat'], r['lng'], *point) <= 2), key=lambda r: km(r['lat'], r['lng'], *point))
        if cands:
            hit = cands[0]
            if hit['name'].lower() != name.lower(): hit['aliases'].append(hit['name'])
            d = km(hit['lat'], hit['lng'], town[3], town[4])
            hit.update(name=name, group=group, fame=1000 + hit['fame'], near=town[0], district=town[1] or hit['district']); hit['aliases'] += aliases.split(';')
            report.append(f'matched  {name} -> {hit["source"].split(" ")[0]} "{hit["aliases"][0] if hit["aliases"] else ""}" {d:.1f} km from {town[0]} ({hit["district"]})')
        else:
            curated.append({'name': name, 'aliases': aliases.split(';'), 'lat': town[3], 'lng': town[4], 'religion': 'hindu', 'source': 'curated',
                            'fame': 1000, 'near': town[0], 'district': town[1], 'state': town[2], 'group': group})
            report.append(f'TOWN     {name}: no map entry, placed at {town[0]}')
    kept += curated
    seen, out = set(), []
    for r in sorted(kept, key=lambda r: -r['fame']):
        key = (r['name'].lower(), r['near'].lower())
        if key in seen: continue
        seen.add(key)
        names = []
        for a in r['aliases']:
            a = a.strip()
            if a and a.lower() != r['name'].lower() and a.lower() not in (x.lower() for x in names): names.append(a)
        out.append([r['name'], ';'.join(names[:8]).replace('\t', ' '), r['near'], r['district'], r['state'], f'{r["lat"]:.5f}', f'{r["lng"]:.5f}',
                    r['religion'], r['source'].split(' ')[0], str(r['fame']), r['group']])
    with gzip.open(HERE / 'india_temples.tsv.gz', 'wt', encoding='utf-8', newline='') as f:
        csv.writer(f, delimiter='\t', lineterminator='\n').writerows(out)
    report.insert(0, f'{len(out)} places of worship ({sum(1 for r in out if r[10])} hand-checked)')
    text = '\n'.join(report)
    if report_path: Path(report_path).write_text(text, encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8'); print(text if len(text) < 20000 else text[:20000])


if __name__ == '__main__':
    main(*sys.argv[1:4])
