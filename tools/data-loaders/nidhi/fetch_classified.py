"""Fetch the Ministry of Tourism NIDHI list of classified units (public listing) into JSON lines, one page per second.
Usage: python -I fetch_classified.py <outdir> <categoryCode> [kind=classified|directory]"""
import html, json, re, sys, time
import urllib.request

out, cat = sys.argv[1], sys.argv[2]
kind = sys.argv[3] if len(sys.argv) > 3 else 'classified'
BLOCK = re.compile(r'<div class="listing-block">(.*?)(?=<div class="listing-block">|<nav|<ul class="pagination|$)', re.S)
def text(x): return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', x))).strip()

def parse(page):
    rows = []
    for b in BLOCK.findall(page):
        name = re.search(r'class="hotel-heading"[^>]*>(.*?)</h2>', b, re.S)
        if not name: continue
        addr = re.search(r'<p class="address">(.*?)</p>', b, re.S)
        lines = [l.strip() for l in html.unescape(re.sub(r'<[^>]+>', '', addr.group(1))).split('\n') if l.strip()] if addr else []
        spans = [text(s) for s in re.findall(r'<span[^>]*>(.*?)</span>', b, re.S)]
        kind_ = re.search(r'hotel-icon">\s*([^<]+)', b)
        contacts = {}
        for icon, val in re.findall(r'images/(mail|call|website)\.png"[^>]*>\s*(.*?)\s*</div>', b, re.S):
            contacts[icon] = text(val)
        pin = lines[-1] if lines and re.fullmatch(r'\d{6}', lines[-1]) else ''
        rest = lines[:-1] if pin else lines
        rows.append({'name': text(name.group(1)), 'address': rest[0] if rest else '', 'city': rest[1] if len(rest) > 1 else '', 'state': rest[2] if len(rest) > 2 else '',
                     'pincode': pin, 'status': spans[0] if spans else '', 'class': spans[1] if len(spans) > 1 else '', 'type': text(kind_.group(1)) if kind_ else '',
                     'email': contacts.get('mail', ''), 'phone': contacts.get('call', ''), 'website': contacts.get('website', '')})
    return rows

def get(n):
    url = f'https://nidhi.tourism.gov.in/home/{kind}?stateCode=&categoryCode={cat}&pageno={n}'
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; directory-reader/1.0)'})
            return urllib.request.urlopen(req, timeout=40).read().decode('utf-8', 'replace')
        except Exception as e:
            print('retry', n, e, flush=True); time.sleep(5 * (attempt + 1))
    return ''

first = get(1)
total = re.search(r'([\d,]+)\s+\w+\s+found', re.sub(r'<[^>]+>', ' ', first))
last = max([int(x) for x in re.findall(r'pageno=(\d+)', first)] or [1])
print('total', total.group(1) if total else '?', 'last page', last, flush=True)
seen, n, page = 0, 1, first
with open(f'{out}/{kind}-{cat}.jsonl', 'w', encoding='utf-8') as f:
    while True:
        rows = parse(page)
        for r in rows: f.write(json.dumps({**r, 'page': n}, ensure_ascii=False) + '\n')
        seen += len(rows)
        if n % 20 == 0: print('page', n, 'rows', seen, flush=True)
        more = [int(x) for x in re.findall(r'pageno=(\d+)', page)]
        if not rows or n >= max(more + [last]): break
        n += 1; time.sleep(1); page = get(n)
print('done', kind, cat, 'pages', n, 'rows', seen, flush=True)
