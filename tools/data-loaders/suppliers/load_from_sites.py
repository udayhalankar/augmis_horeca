"""Turn supplier websites found by web search into supplier leads in the demo company.

Input: a JSON file [{"url": ..., "group": "Disposables & packaging", "area": "Mumbai", "tier": 1, "note": "..."}].
Each site is read with app.supplier_finder.site_profile (own website only, robots.txt respected) and saved as a 'new' lead
with its contacts, address, GSTIN and products. Existing leads (same domain) get the new search group added and empty facts filled.
Run from services/api:  PYTHONPATH=. .venv/Scripts/python.exe ../../artifacts/suppliers/load_from_sites.py <candidates.json>"""
import json
import sys
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed

from sqlalchemy import select

from app.db.session import SessionLocal
from app.db.models import Company
from app.supplier_finder import models as m, site_profile
from app.supplier_finder.ai import is_directory
from app.supplier_finder.service import existing_supplier, score

warnings.filterwarnings('ignore')
TYPE_ORDER = ['manufacturer', 'exporter', 'distributor', 'wholesaler', 'stockist', 'dealer', 'trader', 'supplier']


def main(path):
    cands = json.load(open(path, encoding='utf-8'))
    by_domain = {}
    for c in cands:
        d = site_profile.domain_of(c['url'])
        if d and not is_directory(c['url']):
            by_domain.setdefault(d, {**c, 'groups': set()})['groups'].add(c['group'])
    db = SessionLocal()
    company = db.scalar(select(Company).where(Company.name == 'NexaHORECA India Demo'))
    known = {l.domain: l for l in db.scalars(select(m.Lead).where(m.Lead.company_id == company.id, m.Lead.domain.in_(list(by_domain))))}
    todo = [d for d in by_domain if d not in known or not known[d].pages_checked]
    print(len(by_domain), 'sites,', len(todo), 'to read', flush=True)
    stats = {'added': 0, 'updated': 0, 'unreadable': 0, 'duplicate_supplier': 0}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(site_profile.read, by_domain[d]['url']): d for d in todo}
        for n, f in enumerate(as_completed(futures), 1):
            d = futures[f]
            c = by_domain[d]
            try:
                r = f.result()
            except Exception as e:
                r = {'status': 'failed', 'error': str(e)[:200]}
            if r['status'] != 'read':
                stats['unreadable'] += 1
                continue
            lead = known.get(d)
            if lead is None:
                lead = m.Lead(company_id=company.id, domain=d, status='new', gstins=[], fssai=[], certifications=[], emails=[], phones=[], sources=[],
                              pages_checked=[], supplies=[], reasons=[], fit=0, note='', contact_persons=[], products=[])
                db.add(lead)
                known[d] = lead
                stats['added'] += 1
            else:
                stats['updated'] += 1
            types = sorted(r.get('types') or [], key=TYPE_ORDER.index)
            lead.company_name = (lead.company_name or r.get('company') or d)[:200]
            lead.website = r.get('website', c['url'])[:300]
            lead.city = lead.city or c.get('area', '')[:120]
            lead.business_type = (lead.business_type or (types[0] if types else ''))[:40]
            lead.supplies = sorted(set(lead.supplies or []) | c['groups'])[:8]
            lead.summary = lead.summary or (f"{', '.join(t.title() for t in types[:3]) or 'Supplier'} found by web search for {', '.join(sorted(c['groups']))} "
                                            f"in {c.get('area', '')}. Tier {c.get('tier', '')}. {c.get('note', '')}").strip()[:2000]
            for field, key in (('gstins', 'gstins'), ('fssai', 'fssai'), ('certifications', 'certifications'), ('emails', 'emails'), ('phones', 'phones')):
                if not getattr(lead, field):
                    setattr(lead, field, r.get(key, []))
            lead.contact_persons = lead.contact_persons or r.get('people', [])
            lead.address, lead.pincode = lead.address or r.get('address', ''), lead.pincode or r.get('pincode', '')
            lead.year_established = lead.year_established or r.get('year', '')
            lead.products = lead.products or r.get('products', [])
            lead.pages_checked = r.get('pages', [])
            lead.sources = lead.sources or [{'url': c.get('found_on') or c['url'], 'note': f"web search: {', '.join(sorted(c['groups']))} in {c.get('area', '')}"}]
            valid = [g for g in lead.gstins if g.get('valid')]
            if valid and not lead.state:
                lead.state = valid[0]['state']
            dup, why = existing_supplier(db, company.id, lead.company_name, d, lead.gstins)
            if dup:
                lead.status, lead.duplicate_supplier_id, lead.note = 'duplicate', dup.id, f'Already in suppliers: {why}.'
                stats['duplicate_supplier'] += 1
            lead.score, lead.reasons = score(lead)
            db.commit()
            if n % 20 == 0:
                print(n, stats, flush=True)
    print('done', stats, flush=True)


if __name__ == '__main__':
    main(sys.argv[1])
