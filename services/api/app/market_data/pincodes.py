"""Fill in missing pincodes for uploaded places.

1. A pincode written in the address ("… Tamil Nadu 603310") is used when it is a real India Post pincode: tested at
   99.5% agreement with the pincodes given in the files.
2. Otherwise the pincode most used by the nearest places in the same city that have a known pincode, weighted by
   distance, when at least MIN_AGREEMENT of that weight agrees: about 9 in 10 correct in testing. A post office's
   location alone is not used: an office is a point, not a boundary, and was right only about half the time.
3. Otherwise the pincode stays empty.
Each filled pincode records its source (and, for nearby places, the agreement) so it can be reviewed or undone."""
import math
import re
import uuid
from collections import Counter, defaultdict
from sqlalchemy import bindparam, select, update
from sqlalchemy.orm import Session
from . import models as m

PIN_IN_TEXT = re.compile(r'(?<!\d)([1-9]\d{5})(?!\d)')
NEIGHBOURS = 9
MIN_AGREEMENT = 0.7
CELL = 0.005          # grid cell in degrees, about 550 m
MAX_RINGS = 12        # search up to about 6.5 km away


def _km(la1: float, lo1: float, la2: float, lo2: float) -> float:
    return math.hypot(la1 - la2, (lo1 - lo2) * math.cos(math.radians(la1))) * 111.2


def fill_missing(db: Session, company_id: uuid.UUID) -> dict[str, int]:
    real = set(db.scalars(select(m.PostOffice.pincode).distinct()))
    O = m.MarketOutlet
    known = db.execute(select(O.city, O.pincode, O.latitude, O.longitude)
                       .where(O.company_id == company_id, O.pincode.is_not(None), O.pincode_source.in_(('file', 'address')),
                              O.latitude.is_not(None), O.longitude.is_not(None))).all()
    missing = db.execute(select(O.id, O.city, O.address, O.latitude, O.longitude)
                         .where(O.company_id == company_id, O.pincode.is_(None))).all()
    grid: dict[tuple[str, int, int], list[tuple[str, float, float]]] = defaultdict(list)
    for city, pin, la, lo in known:
        grid[(city, int(la / CELL), int(lo / CELL))].append((pin, la, lo))

    def nearby(city: str, la: float, lo: float) -> tuple[str, int] | None:
        gx, gy, found = int(la / CELL), int(lo / CELL), []
        for r in range(MAX_RINGS):
            for dx in range(-r, r + 1):
                for dy in (range(-r, r + 1) if abs(dx) == r else (-r, r)):
                    for pin, a, b in grid.get((city, gx + dx, gy + dy), ()):
                        found.append((_km(la, lo, a, b), pin))
            if len(found) >= NEIGHBOURS and r >= 1:
                break
        if not found:
            return None
        votes: Counter[str] = Counter()
        for d, pin in sorted(found)[:NEIGHBOURS]:
            votes[pin] += 1 / (d + 0.05)
        pin, score = votes.most_common(1)[0]
        share = score / sum(votes.values())
        return (pin, round(share * 100)) if share >= MIN_AGREEMENT else None

    changes = []
    counts = {'from_address': 0, 'from_nearby': 0, 'left_empty': 0}
    for oid, city, address, la, lo in missing:
        pins = [p for p in PIN_IN_TEXT.findall(address or '') if p in real]
        if pins:
            changes.append({'oid': oid, 'pin': pins[-1], 'src': 'address', 'conf': None})
            counts['from_address'] += 1
            continue
        guess = nearby(city, la, lo) if la is not None and lo is not None else None
        if guess:
            changes.append({'oid': oid, 'pin': guess[0], 'src': 'nearby', 'conf': guess[1]})
            counts['from_nearby'] += 1
        else:
            counts['left_empty'] += 1
    stmt = (update(O).where(O.id == bindparam('oid'), O.company_id == company_id, O.pincode.is_(None))
            .values(pincode=bindparam('pin'), pincode_source=bindparam('src'), pincode_confidence=bindparam('conf')))
    for at in range(0, len(changes), 5000):
        db.connection().execute(stmt, changes[at:at + 5000])
    db.commit()
    return counts
