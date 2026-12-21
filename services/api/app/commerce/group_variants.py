"""Group products that are really one item in several sizes or packs into configurable products.

Products named "<item> — <variant>" (for example "1121 Basmati Rice — Catering Pack — 5 kg pack") in the same category
become one listing "<item>" with an option such as Pack size; each keeps its SKU, price, stock and history.

    python -m app.commerce.group_variants "<company name>"            # show what would be grouped
    python -m app.commerce.group_variants "<company name>" --apply    # group them
"""
import argparse
import re
import uuid
from collections import defaultdict
from sqlalchemy import select
from app.db.models import Company, User
from app.db.session import SessionLocal
from app.masters import models as master
from app.masters import schemas as ms
from app.masters import service as masters
from app.masters.registry import BY_KEY
from . import catalog as cat

SEP = ' — '
KINDS = [   # first rule that fits every label names the option
    ('Pack size', re.compile(r'\b(pack|pcs|pieces?|bundle|crate|can|bottle|cloths?|brush|box|carton|roll|set|dozen)\b', re.I)),
    ('Capacity', re.compile(r'(capacity|\d\s*(ml|l)\b|\bbowl\b)', re.I)),
    ('Weight', re.compile(r'\d\s*(kg|g)\b', re.I)),
    ('GSM', re.compile(r'\bgsm\b', re.I)),
    ('Power', re.compile(r'\d\s*w\b', re.I)),
    ('Size', re.compile(r'(\d\s*(mm|cm|m|inch|in)\b|×|\bx\b|\b(small|medium|large|extra large|xl|xxl|single|double|queen|king|jumbo)\b)', re.I)),
]


def option_name(labels):
    for name, rule in KINDS:
        if all(rule.search(x) for x in labels):
            return name
    return 'Variant'


def candidates(db, company_id):
    configurable = cat.configurable_families(db, company_id)
    rows = db.scalars(select(master.Product).where(master.Product.company_id == company_id, master.Product.name.contains(SEP)))
    groups = defaultdict(list)
    for r in rows:
        if r.family_id in configurable:
            continue
        base, label = r.name.rsplit(SEP, 1)
        groups[(base.strip(), r.category_id, r.sales_uom_id, r.item_type)].append((label.strip(), r))
    return [(key[0], sorted(items, key=lambda i: i[1].code)) for key, items in groups.items()
            if len(items) > 1 and len({label.lower() for label, _ in items}) == len(items)]


def group(db, user, base, items, request_id='group-variants'):
    labels = [label for label, _ in items]
    name = option_name(labels)
    first = items[0][1]
    first_web = cat.product_web(first)
    code = re.sub(r'-?\d+$', '', first.code)[:52] + '-FAM'
    n = 1
    while db.scalar(select(master.ProductFamily.id).where(master.ProductFamily.company_id == user.company_id, master.ProductFamily.code == code)):
        n += 1
        code = f"{re.sub(r'-?\d+$', '', first.code)[:50]}-FAM{n}"
    with cat.one_transaction(db):
        saved = masters.save(db, BY_KEY['product-families'], ms.MasterInput(code=code, name=base[:200], description=first.description), user, request_id)
        family = db.get(master.ProductFamily, uuid.UUID(str(saved['id'])))
        web = cat.FamilyWeb(configurable=True, kind='configurable', attributes=[cat.Attribute(name=name, values=labels)],
                            category_id=first.category_id, subcategory_id=first.subcategory_id, short_description=first_web['short_description'],
                            attribute_set=first_web['attribute_set'], specs=[cat.Spec(**s) for s in first_web['specs']],
                            extra_category_ids=first_web['extra_category_ids'], is_new=any(cat.product_web(r)['is_new'] for _, r in items),
                            featured=any(cat.product_web(r)['featured'] for _, r in items)).model_dump(mode='json')
        web['url_key'] = cat.unique_key(db, user.company_id, cat.slugify(base), own_family=family.id)
        family.web = web
        for label, row in items:
            row.family_id = family.id
            row.variant_description = label[:500]
            row.web = {**cat.product_web(row), 'visibility': 'none', 'options': {name: label}}
            row.version += 1
        masters.audit(db, user, request_id, 'product-families.variants_grouped', 'product-families', family.id,
                      after={'option': name, 'values': labels, 'products': [str(r.id) for _, r in items]})
    return family


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('company')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    with SessionLocal() as db:
        company = db.scalar(select(Company).where(Company.name == args.company))
        if not company:
            raise SystemExit('No company has that name.')
        found = candidates(db, company.id)
        for base, items in found:
            print(f"{base}  [{option_name([label for label, _ in items])}: {', '.join(label for label, _ in items)}]")
        print(f'{len(found)} listings from {sum(len(i) for _, i in found)} products.')
        if not args.apply:
            print('Dry run. Add --apply to group them.')
            return
        actor = next((u for u in db.scalars(select(User).where(User.company_id == company.id, User.is_active))
                      if any(r.code == 'owner' for r in u.roles)), None)
        if not actor:
            raise SystemExit('The company needs an active owner to record the change against.')
        for base, items in found:
            group(db, actor, base, items)
        print('Grouped.')


if __name__ == '__main__':
    main()
