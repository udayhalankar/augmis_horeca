"""Builds india_localities.tsv.gz (next to this script) from GeoNames' postal codes for India (export/zip/IN.zip, from India Post's
directory). Data: GeoNames (https://www.geonames.org), CC BY 4.0. One row per area (post office locality): name, PIN, district, state,
latitude, longitude, accuracy (1 = only the district's centre is known, 4 = the place itself).
    python -I build_india_localities.py <folder with IN.txt> india_localities.tsv.gz
The table is loaded by migration 20261225_reclaim_localities; a new file needs a new migration that reloads it."""
import gzip, re, sys
src, out = sys.argv[1], sys.argv[2]
STATES = {'Andaman & Nicobar Islands': 'Andaman and Nicobar', 'Jammu & Kashmir': 'Jammu and Kashmir', 'Pondicherry': 'Puducherry'}
DISTRICTS = {'Ahmed Nagar': 'Ahilyanagar', 'Ahmednagar': 'Ahilyanagar', 'Osmanabad': 'Dharashiv', 'Raigarh(MH)': 'Raigad', 'Gurgaon': 'Gurugram',
             'Allahabad': 'Prayagraj', 'Faizabad': 'Ayodhya', 'Aurangabad|Maharashtra': 'Chhatrapati Sambhajinagar', 'Bangalore': 'Bengaluru Urban'}
ACRONYMS = {'Iit': 'IIT', 'Midc': 'MIDC', 'Ins': 'INS', 'Iisc': 'IISc', 'Ongc': 'ONGC', 'Bhel': 'BHEL', 'Crpf': 'CRPF', 'Bsf': 'BSF', 'Cisf': 'CISF',
            'Itbp': 'ITBP', 'Iaf': 'IAF', 'Rs': 'RS', 'Ie': 'IE', 'Mdg': 'MDG', 'Best': 'BEST', 'Ssb': 'SSB', 'Hal': 'HAL', 'Barc': 'BARC'}
OFFICE = re.compile(r'\s*\b(?:H\.?\s?O|S\.?\s?O|B\.?\s?O|G\.?\s?P\.?\s?O|E\.?\s?D\.?\s?B\.?\s?O)\.?\s*$', re.I)
def clean(name, district):
    n = OFFICE.sub('', name).strip(' .-')
    n = re.sub(r'\s*\(\s*(East|West|North|South)\s*\)', r' \1', n)                 # Bandra(East) -> Bandra East
    m = re.search(r'\s*\(([^)]*)\)$', n)
    if m and m.group(1).strip().lower() in (district.lower(), 'mumbai', 'delhi', 'kolkata', 'chennai', 'bangalore', 'hyderabad', 'pune', 'thane'):
        n = n[:m.start()]                                                             # Mandvi (Mumbai) -> Mandvi
    n = ' '.join(ACRONYMS.get(w, w) for w in re.sub(r'\s+', ' ', n).split(' '))
    return n.strip()
seen, rows = set(), []
for line in open(f'{src}/IN.txt', encoding='utf-8'):
    c = line.rstrip('\n').split('\t')
    if len(c) < 12 or not c[9]: continue
    state = STATES.get(c[3], c[3]); district = re.sub(r'\s*\(.*\)$', '', DISTRICTS.get(f'{c[5]}|{state}', DISTRICTS.get(c[5], c[5]))).strip()
    if state == 'Jammu and Kashmir' and district in ('Leh', 'Kargil'): state = 'Ladakh'
    name = clean(c[2], district)
    if not name or not name[:1].isalpha(): continue
    key = (name.lower(), c[1], district.lower())
    if key in seen: continue
    seen.add(key)
    rows.append((name, c[1], district, state, f'{float(c[9]):.5f}', f'{float(c[10]):.5f}', c[11] or '1'))
rows.sort(key=lambda x: (x[3], x[2], x[0], x[1]))
with gzip.open(out, 'wt', encoding='utf-8', newline='\n') as f:
    f.write('# Indian areas by post office (India Post directory via GeoNames, https://www.geonames.org), licensed CC BY 4.0.\n')
    f.write('# name\tpincode\tdistrict\tstate\tlatitude\tlongitude\taccuracy\n')
    for x in rows: f.write('\t'.join(x) + '\n')
print(len(rows))
