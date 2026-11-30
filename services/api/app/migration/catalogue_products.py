"""Fictional India demo catalogue expansion; indicative prices and tax assumptions.

Physical goods only. Supplier services, installation, clinical/food certifications
and actual stock are not implied by these illustrative catalogue records.
"""
from decimal import Decimal as D
from .dataset import FAMILIES

# Category code, family, four specifications, costs per sales pack/unit INR,
# demo GST rate, UOM, image subject, estimated supplier lead days.
EXPANSION = [
 ('HC-FURNITURE','Banquet Chair — Navy Upholstery',['440 mm seat','460 mm seat','480 mm seat','500 mm seat'],[1550,1700,1900,2150],18,'EA','a stackable hotel banquet chair, navy blue upholstered seat and back, silver powder-coated steel frame',10),
 ('HC-KITCHEN','Stainless Undercounter Refrigerator',['200 L','250 L','300 L','350 L'],[34500,39000,44000,49500],18,'EA','a stainless steel two-door commercial undercounter refrigerator, closed solid doors, black kick grille, no visible brand',14),
 ('HC-MATERIAL-HANDLING','Two-Tier Stainless Service Trolley',['100 kg capacity','150 kg capacity','200 kg capacity','250 kg capacity'],[4200,5100,6200,7600],18,'EA','a polished stainless steel two-shelf catering service trolley on four black swivel castors with curved push handle',7),
 ('HC-LINENS','White Cotton Hotel Bedsheet',['Single 150 × 230 cm','Double 220 × 250 cm','Queen 240 × 270 cm','King 270 × 280 cm'],[310,490,580,690],5,'EA','a neatly folded white cotton hotel bedsheet with a clearly visible woven cotton texture, one soft fold opening',5),
 ('HC-TABLEWARE','304 Stainless Steel Dinner Plate',['240 mm diameter','260 mm diameter','280 mm diameter','300 mm diameter'],[125,150,180,215],12,'EA','a round polished stainless steel restaurant dinner plate with a shallow recessed centre and broad rolled rim',5),
 ('HC-VENTILATION','Industrial Wall Exhaust Fan',['250 mm sweep','300 mm sweep','350 mm sweep','400 mm sweep'],[1850,2350,2950,3650],18,'EA','an industrial wall-mounted exhaust fan with square grey metal housing, five metal blades and protective circular grille',7),
 ('HC-BARWARE','Stainless Cocktail Shaker',['350 ml','550 ml','750 ml','1000 ml'],[245,310,390,490],18,'EA','a brushed stainless steel three-piece cobbler cocktail shaker, tapered body with strainer lid and cap, fully assembled',5),
 ('HC-BATHROOM','Double-Shelf Hotel Towel Rack',['450 mm width','600 mm width','750 mm width','900 mm width'],[920,1150,1450,1790],18,'EA','a chrome stainless steel wall-mounted hotel towel rack, two open shelves made of tubular bars, mounting plates visible',7),
 ('HC-ELECTRICAL','Square LED Ceiling Panel — Neutral White',['12 W','18 W','24 W','30 W'],[290,390,520,690],18,'EA','a square recessed slim white LED ceiling panel light, frosted diffuser, visible thin rim, shown unlit with small driver alongside',5),
 ('HC-FIRE-SECURITY','ABC Dry-Powder Fire Extinguisher',['2 kg','4 kg','6 kg','9 kg'],[850,1250,1700,2250],18,'EA','a red portable dry-powder fire extinguisher, black hose, pressure gauge, squeeze handle and safety pin, no readable certification labels',7),
 ('HC-ARCHITECTURE','Teak-Look WPC Deck Tile',['300 × 300 mm','400 × 400 mm','500 × 500 mm','600 × 600 mm'],[110,190,295,425],18,'EA','a square interlocking teak-brown wood-plastic composite deck tile with parallel textured slats and black snap-fit base visible along one edge',10),
 ('HC-POS-AV','80 mm Thermal Receipt Printer',['150 mm/s USB','200 mm/s USB + LAN','250 mm/s USB + LAN','300 mm/s USB + LAN'],[3100,3900,4800,5900],18,'EA','a compact matte black 80 mm thermal receipt printer with lid, feed button and a short blank receipt emerging, no brand',7),
 ('HC-BAKERY','Commercial Planetary Mixer',['7 L bowl','10 L bowl','15 L bowl','20 L bowl'],[16500,21500,28500,37000],18,'EA','a countertop commercial planetary bakery mixer, grey enamel metal body, polished stainless mixing bowl, wire safety cage and dough hook',14),
 ('HC-OUTDOOR','Beige Patio Umbrella',['2.0 m canopy','2.5 m canopy','3.0 m canopy','3.5 m canopy'],[2900,3900,5200,6900],18,'EA','a fully open beige round outdoor café patio umbrella with centre pole, sturdy circular weighted stand and realistic fabric ribs',10),
 ('HC-DAIRY-MEAT','Fresh Paneer — Foodservice Pack',['1 kg pack','2 kg pack','5 kg pack','10 kg pack'],[240,470,1150,2250],5,'PACK','fresh white Indian paneer, one smooth block and a few neatly cut cubes on a plain chilled food tray, natural crumbly edges, no packaging text',1),
 ('HC-FRESH-PRODUCE','Grade A Tomatoes — Kitchen Crate',['5 kg crate','10 kg crate','15 kg crate','20 kg crate'],[120,235,345,450],0,'PACK','a green vented foodservice produce crate filled with fresh ripe red tomatoes, realistic natural skins and a few green stems',1),
 ('HC-GRAINS-SPICES','1121 Basmati Rice — Catering Pack',['1 kg pack','5 kg pack','10 kg pack','25 kg pack'],[78,380,740,1775],5,'PACK','uncooked extra-long-grain basmati rice spilling gently from a plain unbranded kraft catering bag with a small wooden scoop',3),
 ('HC-FLORIST','Fresh Marigold Garland Bundle',['1 kg bundle','2 kg bundle','5 kg bundle','10 kg bundle'],[160,310,750,1450],0,'PACK','fresh orange and yellow Indian marigold flower garlands neatly coiled, detailed individual petals, a little green cotton tying thread',1),
 ('HC-WORKWEAR','White Cotton Chef Coat',['Small','Medium','Large','Extra Large'],[480,500,520,550],5,'EA','a clean white double-breasted chef jacket with fabric knot buttons and long sleeves, laid flat neatly, no person or logo',5),
 ('HC-HOUSEKEEPING','Neutral Floor Cleaner Concentrate',['1 L bottle','2 L can','5 L can','20 L can'],[78,150,350,1290],18,'PACK','a white five-litre rectangular HDPE janitorial cleaner can with integrated handle and blue screw cap, plain unbranded blank label',3),
 ('HC-PACKAGING','Airtight Food Storage Container',['1 L','2 L','5 L','10 L'],[95,145,250,420],18,'EA','a transparent rectangular reusable polypropylene food storage container with a translucent lid and four blue locking clips, empty',5),
 ('HC-WELLNESS','White Spa Bath Towel — 70 × 140 cm',['400 GSM','500 GSM','600 GSM','700 GSM'],[210,270,340,420],5,'EA','a luxurious thick white cotton spa bath towel neatly folded, terry loops and woven border sharply visible, no accessories',5),
 ('HC-BEVERAGES','Assam CTC Tea — Hospitality Pack',['500 g pack','1 kg pack','2 kg pack','5 kg pack'],[95,185,360,875],5,'PACK','a plain unbranded brown kraft pouch of dark Assam CTC tea granules, a small wooden scoop showing the fine dark tea grains',3),
 ('HC-ART-DECOR','Terracotta Tabletop Planter',['6 inch diameter','8 inch diameter','10 inch diameter','12 inch diameter'],[95,150,230,340],12,'EA','an empty handcrafted warm terracotta plant pot with drainage saucer, subtle natural clay texture and clean cylindrical tapered shape',7),
 ('HC-ECO','Bamboo Dish Brush — Natural Fibre',['Single brush','Pack of 2','Pack of 4','Pack of 6'],[55,105,200,285],18,'PACK','a natural bamboo-handled dishwashing brush with round wooden head and dense pale plant-fibre bristles, sustainable kitchen cleaning product',5),
]


PHOTO_STYLE = ('One photorealistic ecommerce product photograph, square composition. '
 'Subject: {subject}. Real materials and accurate physical construction, professional hospitality-supply catalogue photography, '
 'warm-white seamless studio background, soft natural shadows, full product entirely inside frame with generous margins, '
 'sharp material texture and realistic colour. No text, logo, watermark, human model, infographic, illustration, outline drawing, '
 'geometric placeholder or diagram. Synthetic illustrative demo product photograph, not an actual manufacturer or certification claim.')


def photo_jobs():
    jobs=[]
    for i,(name,material,sizes,cost,carton,shape) in enumerate(FAMILIES):
        subject=f'{name}, made from {material}, representative {sizes[1]} foodservice size'
        if name=='Single Wall Hot Cup':subject='a plain white single-wall disposable paper hot-drink cup, upright, approximately 250 ml'
        jobs.append({'key':f'NH-{i+1:02d}','family':name,'prompt':PHOTO_STYLE.format(subject=subject)})
    for cat,name,sizes,costs,tax,uom,subject,lead in EXPANSION:
        jobs.append({'key':cat,'family':name,'prompt':PHOTO_STYLE.format(subject=subject)})
    return jobs


def new_products():
    for cat,name,sizes,costs,tax,uom,subject,lead in EXPANSION:
        for n,(spec,cost) in enumerate(zip(sizes,costs),1):
            yield {'code':f'DEMO-{cat}-{n:02d}','name':f'{name} — {spec}','category_code':cat,'family_key':cat,
                'uom_code':uom,'variant_description':spec,'standard_cost':str(cost),
                'standard_selling_price':str((D(cost)/D('.72')).quantize(D('.01'))),'gst_rate':tax,
                'minimum_margin':15,'publish_to_ecommerce':True,'commerce_policy':{'out_of_stock':'allow_backorder','backorder_lead_days':lead},
                'description':f'{name}. Specification: {spec}. Price per complete {"pack/bundle/crate" if uom=="PACK" else "unit"}. '
                    'Fictional India demo item. Prices and GST are indicative assumptions requiring validation before real trade. '
                    'AI-generated representative family photograph; exact dimensions, pack quantity and certification are not established by the image. '
                    'Stock and dispatch are subject to confirmation; no opening inventory is created.'}
