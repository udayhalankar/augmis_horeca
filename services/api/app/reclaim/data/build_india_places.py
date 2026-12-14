"""Builds india_places.tsv.gz (next to this script) from GeoNames dumps. Data: GeoNames (https://www.geonames.org), CC BY 4.0.

Download into one folder: export/dump/cities500.zip (unzip), admin1CodesASCII.txt, admin2Codes.txt, and alternatenames/IN.zip (unzip into alt/). Then:
    python -I build_india_places.py <that folder> india_places.tsv.gz
Bump PLACES_VERSION in service.py after rebuilding so companies pick up new places."""
import gzip, re, sys, unicodedata
src, out = sys.argv[1], sys.argv[2]
a1 = {l.split('\t')[0]: l.split('\t')[1] for l in open(f'{src}/admin1CodesASCII.txt', encoding='utf-8') if l.startswith('IN.')}
a2 = {l.split('\t')[0]: l.split('\t')[2] for l in open(f'{src}/admin2Codes.txt', encoding='utf-8') if l.startswith('IN.')}
RENAMED = {'Ahmadnagar': 'Ahilyanagar', 'Ahmednagar': 'Ahilyanagar', 'Aurangabad|Maharashtra': 'Chhatrapati Sambhajinagar', 'Osmanabad': 'Dharashiv',
           'Gurgaon': 'Gurugram', 'Allahabad': 'Prayagraj', 'Faizabad': 'Ayodhya', 'Bangalore Urban': 'Bengaluru Urban', 'Bangalore Rural': 'Bengaluru Rural'}
def district(code, state):
    d = a2.get(code, '')
    d = re.sub(r'\s+(Division|district|District)$', '', d).strip()
    return RENAMED.get(f'{d}|{state}', RENAMED.get(d, d))
fold = lambda t: unicodedata.normalize('NFKD', t).encode('ascii', 'ignore').decode().strip()
alt_names, preferred = {}, {}
for line in open(f'{src}/alt/IN.txt', encoding='utf-8'):
    c = line.rstrip('\n').split('\t')
    if c[2] not in ('', 'en'): continue
    t = fold(c[3])
    if not t: continue
    alt_names.setdefault(c[1], []).append(t)
    if c[2] == 'en' and c[4] == '1' and c[7] != '1': preferred[c[1]] = t
OFFICIAL = {'Panjim': 'Panaji'}   # official names GeoNames lists only as alternates
LATIN = re.compile(r"^[A-Za-z][A-Za-z .'-]{1,39}$")
rows = []
for line in open(f'{src}/cities500.txt', encoding='utf-8'):
    r = line.rstrip('\n').split('\t')
    if r[8] != 'IN' or not r[6] == 'P': continue
    if r[7] in ('PPLH', 'PPLQ', 'PPLW', 'PPLX'): continue        # historical, abandoned, destroyed places and city sections
    state = a1.get('IN.' + r[10]);
    if not state: continue
    name = preferred.get(r[0]) or r[2].strip(); name = OFFICIAL.get(name, name)
    if not name[:1].isalpha(): continue                              # e.g. '1 Arm (Surjanwali)': canal markers, not towns                       # the English name where GeoNames marks one, else the ASCII spelling
    pop = int(r[14] or 0)
    kind = 'city' if pop >= 100000 or r[7] in ('PPLC', 'PPLA') else 'town'
    alts = []
    for a in [r[2], fold(r[1]), *alt_names.get(r[0], [])]:
        a = a.strip()
        if a and a != name and LATIN.match(a) and not (a.isupper() and len(a) <= 4) and a not in alts and a.lower() != name.lower(): alts.append(a)
    rows.append((r[0], name, kind, district(f'IN.{r[10]}.{r[11]}', state), state, f'{float(r[4]):.5f}', f'{float(r[5]):.5f}', ';'.join(alts[:6]), str(pop)))
rows.sort(key=lambda x: (x[4], x[3], x[1]))
with gzip.open(out, 'wt', encoding='utf-8', newline='\n') as f:
    f.write('# Indian cities and towns (population 500 or more). Data from GeoNames (https://www.geonames.org), licensed CC BY 4.0.\n')
    f.write('# geonames_id\tname\tkind\tdistrict\tstate\tlatitude\tlongitude\taliases(;)\tpopulation\n')
    for x in rows: f.write('\t'.join(x) + '\n')
print(len(rows))
