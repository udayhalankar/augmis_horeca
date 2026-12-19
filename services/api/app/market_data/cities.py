"""Cities for sales territories: 2026 city population estimates (worldpopulationreview.com, from census projections).

Grade A: about 9 million people or more, one territory per 500,000 people.
Grade B: 4 to 9 million, one territory per 400,000.  Grade C: 1 to 4 million, one territory per 300,000.
The centre is the pincode of the city's head post office (GPO or HO), or a central pincode where India Post lists none."""

PEOPLE_PER_TERRITORY = {'A': 500_000, 'B': 400_000, 'C': 300_000}
MAX_REACH_KM = {'A': 45, 'B': 32, 'C': 22}   # a city never claims pincodes further than this from its centre

# name, short code, population, centre pincode
CITIES = (
    ('Delhi', 'DEL', 15287027, '110006'), ('Mumbai', 'MUM', 15196128, '400001'), ('Bengaluru', 'BLR', 13768725, '560001'),
    ('Hyderabad', 'HYD', 9650833, '500001'), ('Ahmedabad', 'AMD', 8551436, '380001'), ('Surat', 'SUR', 7940940, '395003'),
    ('Chennai', 'CHE', 6688151, '600001'), ('Kolkata', 'KOL', 5223249, '700001'), ('Pune', 'PUN', 4585141, '411001'),
    ('Jaipur', 'JAI', 4359352, '302001'), ('Lucknow', 'LKO', 3973825, '226001'), ('Kanpur', 'KNP', 3245139, '208001'),
    ('Indore', 'IDR', 3088316, '452001'), ('Nagpur', 'NAG', 3079022, '440001'), ('Pimpri-Chinchwad', 'PCM', 3070752, '411018'),
    ('Thane', 'THN', 2930719, '400601'), ('Ghaziabad', 'GZB', 2930253, '201001'), ('Bhopal', 'BPL', 2537529, '462001'),
    ('Visakhapatnam', 'VIZ', 2421097, '530001'), ('Agra', 'AGR', 2287715, '282001'), ('Vadodara', 'BRC', 2228033, '390001'),
    ('Patna', 'PAT', 2217830, '800001'), ('Nashik', 'NSK', 2197720, '422001'), ('Faridabad', 'FBD', 2066220, '121001'),
    ('Ludhiana', 'LDH', 2044853, '141001'), ('Rajkot', 'RAJ', 1946537, '360001'), ('Raipur', 'RPR', 1769376, '492001'),
    ('Meerut', 'MRT', 1742219, '250002'), ('Aurangabad', 'AUR', 1714224, '431001'), ('Coimbatore', 'CBE', 1676751, '641001'),
    ('Srinagar', 'SXR', 1647951, '190001'), ('Vijayawada', 'VJA', 1603557, '520001'), ('Gurgaon', 'GGN', 1575675, '122001'),
    ('Kota', 'KTA', 1557067, '324001'), ('Varanasi', 'VNS', 1555735, '221001'), ('Ranchi', 'RNC', 1519712, '834001'),
    ('Jodhpur', 'JDH', 1491588, '342001'), ('Gwalior', 'GWL', 1466013, '474001'), ('Amritsar', 'ASR', 1456690, '143001'),
    ('Dhanbad', 'DHN', 1424275, '826001'), ('Kalyan-Dombivli', 'KDV', 1422392, '421301'), ('Chandigarh', 'CHD', 1421938, '160017'),
    ('Prayagraj', 'PRG', 1412159, '211001'), ('Madurai', 'MDU', 1353002, '625001'), ('Moradabad', 'MBD', 1340701, '244001'),
    ('Vasai-Virar', 'VVR', 1333814, '401201'), ('Jabalpur', 'JBP', 1330949, '482001'), ('Bhubaneswar', 'BBS', 1299443, '751001'),
    ('Howrah', 'HWH', 1256373, '711101'), ('Aligarh', 'ALG', 1246898, '202001'), ('Bareilly', 'BRY', 1240124, '243001'),
    ('Hubballi-Dharwad', 'HBL', 1236243, '580020'), ('Guwahati', 'GAU', 1234112, '781001'), ('Mysuru', 'MYS', 1208165, '570001'),
    ('Saharanpur', 'SRE', 1191576, '247001'), ('Jalandhar', 'JUC', 1160299, '144001'), ('Noida', 'NOI', 1132670, '201301'),
    ('Solapur', 'SLP', 1132405, '413001'), ('Tiruchirappalli', 'TRY', 1091297, '620001'), ('Salem', 'SLM', 1076938, '636001'),
)


def grade(population: int) -> str:
    return 'A' if population >= 9_000_000 else 'B' if population >= 4_000_000 else 'C'
