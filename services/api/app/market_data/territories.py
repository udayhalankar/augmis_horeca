"""Propose sales territories: contiguous groups of pincodes with about the same number of people.

1. City coverage. Every city grows outwards from its centre at the same time, one neighbouring pincode at a time,
   nearest first, until it holds about its listed population. Growing together keeps one city from taking a
   neighbouring city's pincodes (Delhi does not absorb Noida or Gurgaon).
2. Split. Each city is cut into round(people / people per territory) territories. Seeds come from a
   population-weighted k-means; then the territory with the fewest people takes its nearest neighbouring
   pincode, until every pincode is taken. Each territory is therefore one connected lot of pincodes.
   This repeats a few times with seeds moved to each territory's centre, keeping the most even result.
"""
import heapq
import math
import random
import re
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from app.db.models import utcnow
from . import models as m
from .cities import CITIES, MAX_REACH_KM, PEOPLE_PER_TERRITORY, grade

ROUNDS = 4          # regrowths with moved seeds; the most even is kept
KMEANS_STEPS = 25
COLOURS = 8


@dataclass
class Area:
    lat: float
    lon: float
    people: int
    neighbours: list[str]
    office: str
    area: float
    outlets: int = 0


@dataclass
class City:
    name: str
    code: str
    population: int
    centre: str
    grade: str = ''
    pins: list[str] = field(default_factory=list)
    people: int = 0


def km(a: Area, lat: float, lon: float) -> float:
    x = (a.lon - lon) * math.cos(math.radians((a.lat + lat) / 2)) * 111.32
    y = (a.lat - lat) * 110.57
    return math.hypot(x, y)


def office_name(offices: object) -> str:
    names = [str(o) for o in offices] if isinstance(offices, list) else []
    if not names:
        return ''
    s = re.sub(r'\s*\([^)]*\)', '', names[0])
    s = re.sub(r'\s+(?:S\.?O|H\.?O|B\.?O|G\.?P\.?O|P\.?O|N\.?D\.?S\.?O)\b\.?.*$', '', s, flags=re.I).strip(' .-')
    return s.title() if s.isupper() else s


def load_areas(db: Session, company_id: uuid.UUID) -> dict[str, Area]:
    A = m.PincodeArea
    rows = db.execute(select(A.pincode, A.latitude, A.longitude, A.population, A.neighbours, A.offices, A.area_km2)
                      .where(A.latitude.is_not(None), A.longitude.is_not(None))).all()
    areas = {p: Area(lat, lon, int(pop or 0), list(nb or []), office_name(off), float(ar or 0)) for p, lat, lon, pop, nb, off, ar in rows}
    O = m.MarketOutlet
    for pin, n in db.execute(select(O.pincode, func.count()).where(O.company_id == company_id, O.is_active, O.pincode.is_not(None)).group_by(O.pincode)):
        if pin in areas:
            areas[pin].outlets = n
    return areas


def cover_cities(areas: dict[str, Area], cities: list[City]) -> dict[str, str]:
    """Grow all cities from their centres together; returns pincode -> city name."""
    owner: dict[str, str] = {}
    heaps: dict[str, list] = {}
    done: set[str] = set()
    for c in cities:
        c.grade = grade(c.population)
        if c.centre in areas and c.centre not in owner:
            heaps[c.name] = [(0.0, c.centre)]
        else:
            done.add(c.name)
    by_name = {c.name: c for c in cities}
    while len(done) < len(cities):
        c = min((by_name[n] for n in heaps if n not in done), key=lambda c: c.people / c.population)
        heap, centre = heaps[c.name], areas[c.centre]
        while heap and heap[0][1] in owner:
            heapq.heappop(heap)
        if not heap:
            done.add(c.name)
            continue
        dist, pin = heap[0]
        a = areas[pin]
        if dist > MAX_REACH_KM[c.grade]:
            done.add(c.name)
            continue
        over = c.people + a.people - c.population
        if over > 0 and c.pins and over > c.population - c.people:
            done.add(c.name)          # taking it would overshoot more than stopping short
            continue
        heapq.heappop(heap)
        owner[pin] = c.name
        c.pins.append(pin)
        c.people += a.people
        if over >= 0:
            done.add(c.name)
        for nb in a.neighbours:
            if nb in areas and nb not in owner:
                heapq.heappush(heap, (km(areas[nb], centre.lat, centre.lon), nb))
    return owner


def weighted_centre(areas: dict[str, Area], pins: list[str]) -> tuple[float, float]:
    w = sum(areas[p].people for p in pins)
    if w <= 0:
        return sum(areas[p].lat for p in pins) / len(pins), sum(areas[p].lon for p in pins) / len(pins)
    return sum(areas[p].lat * areas[p].people for p in pins) / w, sum(areas[p].lon * areas[p].people for p in pins) / w


def kmeans_seeds(areas: dict[str, Area], pins: list[str], k: int, rng: random.Random) -> list[tuple[float, float]]:
    pts = [(areas[p].lat, areas[p].lon, max(areas[p].people, 1)) for p in pins]
    first = max(pts, key=lambda t: t[2])
    centres = [(first[0], first[1])]
    while len(centres) < k:                       # k-means++: far, populous points are likely seeds
        d = [w * min(km(Area(la, lo, 0, [], '', 0), cl, co) ** 2 for cl, co in centres) for la, lo, w in pts]
        total = sum(d)
        if total <= 0:
            break
        r, acc = rng.random() * total, 0.0
        for (la, lo, _), di in zip(pts, d):
            acc += di
            if acc >= r:
                centres.append((la, lo))
                break
    for _ in range(KMEANS_STEPS):
        groups: list[list[tuple[float, float, int]]] = [[] for _ in centres]
        for la, lo, w in pts:
            probe = Area(la, lo, 0, [], '', 0)
            groups[min(range(len(centres)), key=lambda i: km(probe, *centres[i]))].append((la, lo, w))
        centres = [(sum(la * w for la, _, w in g) / sum(w for *_, w in g), sum(lo * w for _, lo, w in g) / sum(w for *_, w in g)) if g else centres[i]
                   for i, g in enumerate(groups)]
    return centres


def grow(areas: dict[str, Area], pins: list[str], centres: list[tuple[float, float]]) -> list[list[str]]:
    """Grow one territory per centre; the territory with the fewest people always takes the next pincode."""
    inside = set(pins)
    seeds: list[str] = []
    for la, lo in centres:
        free = [p for p in pins if p not in seeds]
        if free:
            seeds.append(min(free, key=lambda p: km(areas[p], la, lo)))
    owner: dict[str, int] = {}
    people = [0] * len(seeds)
    heaps: list[list] = [[(0.0, s)] for s in seeds]
    groups: list[list[str]] = [[] for _ in seeds]
    active = set(range(len(seeds)))
    while active:
        t = min(active, key=lambda i: people[i])
        heap = heaps[t]
        while heap and heap[0][1] in owner:
            heapq.heappop(heap)
        if not heap:
            active.discard(t)
            continue
        _, pin = heapq.heappop(heap)
        owner[pin] = t
        groups[t].append(pin)
        people[t] += areas[pin].people
        la, lo = centres[t]
        for nb in areas[pin].neighbours:
            if nb in inside and nb not in owner:
                heapq.heappush(heap, (km(areas[nb], la, lo), nb))
    # pincodes not reachable through neighbours (islands, missing boundaries): join an adjacent territory, else the nearest centre
    left = [p for p in pins if p not in owner]
    while left:
        joined = False
        for p in left:
            near = [owner[nb] for nb in areas[p].neighbours if nb in owner]
            if near:
                t = min(near, key=lambda i: people[i])
                owner[p] = t
                groups[t].append(p)
                people[t] += areas[p].people
                joined = True
        left = [p for p in left if p not in owner]
        if not joined:
            for p in left:
                t = min(range(len(centres)), key=lambda i: km(areas[p], *centres[i]))
                owner[p] = t
                groups[t].append(p)
                people[t] += areas[p].people
            left = []
    return [g for g in groups if g]


def unevenness(areas: dict[str, Area], groups: list[list[str]], target: float) -> float:
    return sum((sum(areas[p].people for p in g) / target - 1) ** 2 for g in groups)


def split_city(areas: dict[str, Area], city: City) -> list[list[str]]:
    target = PEOPLE_PER_TERRITORY[city.grade]
    k = max(1, min(len(city.pins), round(city.people / target)))
    if k == 1:
        return [list(city.pins)]
    rng = random.Random(city.name)
    centres = kmeans_seeds(areas, city.pins, k, rng)
    best, best_score = None, math.inf
    for _ in range(ROUNDS):
        groups = grow(areas, city.pins, centres)
        score = unevenness(areas, groups, city.people / k)
        if score < best_score:
            best, best_score = groups, score
        centres = [weighted_centre(areas, g) for g in groups]
    return best or [list(city.pins)]


def colour(groups: dict[int, list[str]], areas: dict[str, Area]) -> dict[int, int]:
    """Give neighbouring territories different map colours (greedy, most neighbours first)."""
    where = {p: t for t, pins in groups.items() for p in pins}
    touch: dict[int, set[int]] = defaultdict(set)
    for t, pins in groups.items():
        for p in pins:
            for nb in areas[p].neighbours:
                o = where.get(nb)
                if o is not None and o != t:
                    touch[t].add(o)
    result: dict[int, int] = {}
    for t in sorted(groups, key=lambda t: -len(touch[t])):
        used = {result[o] for o in touch[t] if o in result}
        result[t] = next((c for c in range(COLOURS) if c not in used), len(used) % COLOURS)
    return result


def generate(db: Session, company_id: uuid.UUID, city_list=CITIES) -> dict:
    """Replace the company's proposed territories with a fresh plan."""
    areas = load_areas(db, company_id)
    cities = [City(name, code, pop, centre) for name, code, pop, centre in city_list]
    cover_cities(areas, cities)
    plan: list[tuple[City, list[str]]] = []
    for c in cities:
        if not c.pins:
            continue
        centre = areas[c.centre]
        groups = split_city(areas, c)
        groups.sort(key=lambda g: km(centre, *weighted_centre(areas, g)))   # 01 is the most central
        plan.extend((c, g) for g in groups)
    colours = colour({i: g for i, (_, g) in enumerate(plan)}, areas)

    db.execute(delete(m.MarketTerritoryPincode).where(m.MarketTerritoryPincode.company_id == company_id))
    db.execute(delete(m.MarketTerritory).where(m.MarketTerritory.company_id == company_id))
    db.flush()
    numbers: dict[str, int] = defaultdict(int)
    now, territories, links = utcnow(), [], []
    for i, (c, g) in enumerate(plan):
        numbers[c.name] += 1
        n = numbers[c.name]
        lat, lon = weighted_centre(areas, g)
        main = max(g, key=lambda p: areas[p].people)
        tid = uuid.uuid4()
        place = areas[main].office
        territories.append({'id': tid, 'company_id': company_id, 'city': c.name, 'grade': c.grade, 'code': f'{c.code}-{n:02d}',
                            'name': f'{c.name} {n:02d}' + (f' · {place}' if place else ''), 'population': sum(areas[p].people for p in g),
                            'outlets': sum(areas[p].outlets for p in g), 'pincode_count': len(g), 'area_km2': round(sum(areas[p].area for p in g), 1),
                            'latitude': lat, 'longitude': lon, 'colour': colours.get(i, 0), 'created_at': now})
        links.extend({'company_id': company_id, 'pincode': p, 'territory_id': tid} for p in g)
    if territories:
        db.execute(m.MarketTerritory.__table__.insert(), territories)
        for start in range(0, len(links), 5000):
            db.execute(m.MarketTerritoryPincode.__table__.insert(), links[start:start + 5000])
    db.commit()
    missing = [c.name for c in cities if not c.pins]
    return {'cities': len(cities) - len(missing), 'territories': len(territories), 'pincodes': len(links), 'cities_without_data': missing}
