"""Build the starter HORECA item master: a review workbook plus import-ready CSVs.

    python tools/item_master/build_item_master.py docs/item-master

The listings live in catalogue.py. Each listing with options becomes one configurable product (Magento / WooCommerce
style) whose option combinations each get their own SKU; a listing without options is a simple product.

Outputs
  product-categories.csv  import first, on the Data migration page (Product categories).
  catalogue-import.csv    then import on Store products -> Import CSV. Everything arrives as draft for approval.
  HORECA-item-master.xlsx review copy: Read me, Listings, SKUs, Categories.
"""
import csv
import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalogue import CATEGORIES, LISTINGS  # noqa: E402

IMPORT_COLUMNS = ['family_code', 'product_name', 'sku', 'description', 'brand', 'category_code', 'subcategory_code', 'uom_code', 'hsn_sac', 'gst_rate',
                  'preferred_supplier_code', 'option1_name', 'option1_value', 'option2_name', 'option2_value', 'option3_name', 'option3_value', 'price', 'cost']
MAX_ROWS, MAX_VARIANTS = 5000, 200


def check(listings, categories):
    codes = {c for c, _, _ in categories}
    parent = {c: p for c, _, p in categories}
    problems, seen = [], set()
    for x in listings:
        key = (x.sub, x.name.lower())
        if key in seen:
            problems.append(f'duplicate listing {x.name!r} in {x.sub}')
        seen.add(key)
        if x.sub not in codes:
            problems.append(f'unknown category {x.sub} for {x.name!r}')
        if len(x.options) > 3:
            problems.append(f'{x.name!r} has more than 3 options')
        names = [n for n, _ in x.options]
        if len({n.lower() for n in names}) != len(names):
            problems.append(f'{x.name!r} repeats an option name')
        for n, values in x.options:
            if not values or len(values) != len(set(values)) or len(n) > 40 or any(len(v) > 60 for v in values):
                problems.append(f'{x.name!r} option {n!r} has empty, repeated or too-long values')
        combos = 1
        for _, values in x.options:
            combos *= len(values)
        if combos > MAX_VARIANTS:
            problems.append(f'{x.name!r} makes {combos} SKUs (limit {MAX_VARIANTS})')
        if len(x.name) > 200:
            problems.append(f'{x.name!r} is too long')
    return problems, parent


def build(out: Path):
    problems, parent = check(LISTINGS, CATEGORIES)
    if problems:
        raise SystemExit('Fix the catalogue first:\n  ' + '\n  '.join(problems))
    out.mkdir(parents=True, exist_ok=True)
    names = {c: n for c, n, _ in CATEGORIES}

    listings, skus, counters = [], [], {}
    for x in LISTINGS:
        counters[x.sub] = counters.get(x.sub, 0) + 1
        family = f'{x.sub}-F{counters[x.sub]:02d}'
        category, sub = (parent[x.sub], x.sub) if parent[x.sub] else (x.sub, '')
        desc = ' '.join(p for p in [x.desc, f'Typical buyers: {x.buyers}.'] if p)
        combos = list(itertools.product(*[values for _, values in x.options])) if x.options else [()]
        listings.append({'family': family, 'name': x.name, 'category': category, 'sub': sub, 'unit': x.unit, 'hsn': x.hsn, 'buyers': x.buyers, 'desc': x.desc,
                         'options': '; '.join(f"{n}: {', '.join(v)}" for n, v in x.options), 'skus': len(combos)})
        for i, combo in enumerate(combos, 1):
            opts = list(zip([n for n, _ in x.options], combo))
            row = {'family_code': family if x.options else '', 'product_name': x.name, 'sku': f'{family}-{i:02d}' if x.options else family, 'description': desc,
                   'brand': '', 'category_code': category, 'subcategory_code': sub, 'uom_code': x.unit, 'hsn_sac': x.hsn, 'gst_rate': '',
                   'preferred_supplier_code': '', 'price': '', 'cost': ''}
            for k in range(3):
                row[f'option{k + 1}_name'], row[f'option{k + 1}_value'] = opts[k] if k < len(opts) else ('', '')
            skus.append(row)
    if len(skus) > MAX_ROWS:
        raise SystemExit(f'{len(skus)} SKUs is more than the import limit of {MAX_ROWS}; split the file.')

    with open(out / 'product-categories.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['source_key', 'code', 'name', 'parent_code'])
        for c, n, p in sorted(CATEGORIES, key=lambda r: (r[2] != '', r[0])):   # parents first
            w.writerow([c, c, n, p])
    with open(out / 'catalogue-import.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=IMPORT_COLUMNS)
        w.writeheader()
        w.writerows(skus)
    old = out / 'products.csv'
    if old.exists():   # replaced by catalogue-import.csv (one row per size was the old model)
        try:
            old.unlink()
        except PermissionError:
            print(f'Note: close {old} (it is open in another program) and delete it; catalogue-import.csv replaces it.')

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    head, fill = Font(bold=True, color='FFFFFF'), PatternFill('solid', fgColor='0F766E')

    def sheet(ws, header, data, widths):
        ws.append(header)
        for c in ws[1]:
            c.font, c.fill = head, fill
        for row in data:
            ws.append(row)
        for i, wdt in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = wdt
        ws.freeze_panes = 'A2'
        ws.auto_filter.ref = ws.dimensions

    tops = sum(1 for c in CATEGORIES if not c[2])
    configurable = sum(1 for r in listings if r['options'])
    notes = wb.active
    notes.title = 'Read me'
    for line in [
        'HORECA starter item master',
        f'{len(listings)} listings ({configurable} with options, {len(listings) - configurable} simple) and {len(skus)} SKUs, in {tops} departments and {len(CATEGORIES) - tops} subcategories.',
        '',
        'What it is: generic items that restaurants, cloud kitchens, cafés, bakeries, caterers, bars and hotels buy. No brands, suppliers or prices.',
        'One listing per product. Sizes, packs, materials and colours are options on the listing, and every combination is its own SKU with its own price and stock.',
        'Departments: packaging, cups, disposables, bags, wraps, kitchen smallwares, cookware & bakeware, kitchen equipment, refrigeration & ice,',
        '  coffee & beverage equipment, cleaning, condiments, tableware, bar, front of house, restaurant furniture, storage & transport, hotel supplies.',
        'HSN: a suggested 4-digit heading only where the whole listing shares one; blank where items differ. GST rate: left blank on purpose.',
        '  The accounts team must confirm both (several rates changed in the Sept 2025 GST revision).',
        'Left out on purpose: single-use plastic items banned in India since 1 July 2022 (plastic cutlery, straws, stirrers, plates, cups, glasses,',
        '  thermocol items, plastic carry bags under 120 micron). Wooden, paper, bagasse and CPLA alternatives are included instead.',
        'Hotel items come from the hotel supplies list, cleaned up and de-duplicated; supplier names, websites, phone numbers and prices were removed.',
        '',
        'How to load it',
        '  1) Data migration page -> Product categories -> import product-categories.csv.',
        '  2) Store products -> Import CSV -> catalogue-import.csv. Rows sharing a family_code become one listing with options.',
        '  3) Everything arrives as draft. Add brand, price, cost and supplier as you like, then approve on Product approvals.',
        '  Units used: EA and PACK; they must exist in Units of measure.',
        '  To shorten the list, delete rows from catalogue-import.csv before importing (keep all rows of a family together).',
    ]:
        notes.append([line])
    notes['A1'].font = Font(bold=True, size=14)
    notes.column_dimensions['A'].width = 150

    sheet(wb.create_sheet('Listings'), ['Family code', 'Listing', 'Department', 'Subcategory', 'Options', 'SKUs', 'Unit', 'Suggested HSN', 'GST rate (confirm)', 'Typical buyers', 'Notes'],
          [[r['family'], r['name'], names[r['category']], names.get(r['sub'], ''), r['options'], r['skus'], r['unit'], r['hsn'], '', r['buyers'], r['desc']] for r in listings],
          [18, 50, 30, 38, 70, 6, 7, 13, 16, 40, 40])
    sheet(wb.create_sheet('SKUs'), ['SKU', 'Listing', 'Option 1', 'Value 1', 'Option 2', 'Value 2', 'Option 3', 'Value 3', 'Unit', 'Subcategory'],
          [[s['sku'], s['product_name'], s['option1_name'], s['option1_value'], s['option2_name'], s['option2_value'], s['option3_name'], s['option3_value'],
            s['uom_code'], names.get(s['subcategory_code'] or s['category_code'], '')] for s in skus],
          [20, 50, 14, 24, 14, 24, 14, 20, 7, 38])
    counts = {}
    for r in listings:
        k = r['sub'] or r['category']
        counts[k] = counts.get(k, [0, 0])
        counts[k][0] += 1
        counts[k][1] += r['skus']

    def total(c, i):
        return counts.get(c, [0, 0])[i] + sum(v[i] for k, v in counts.items() if parent.get(k) == c and k != c)
    sheet(wb.create_sheet('Categories'), ['Code', 'Name', 'Parent', 'Listings', 'SKUs'],
          [[c, n, names.get(p, ''), total(c, 0), total(c, 1)] for c, n, p in CATEGORIES], [16, 48, 32, 9, 8])
    wb.save(out / 'HORECA-item-master.xlsx')
    return len(listings), configurable, len(skus)


if __name__ == '__main__':
    target = Path(sys.argv[1] if len(sys.argv) > 1 else 'docs/item-master')
    n, c, s = build(target)
    print(f'{n} listings ({c} with options) and {s} SKUs written to {target}')
