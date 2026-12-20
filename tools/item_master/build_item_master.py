"""Build the starter HORECA item master: a review workbook plus import-ready CSVs.

    python tools/item_master/build_item_master.py docs/item-master

Items are generic (no brands, suppliers or prices). HSN codes are suggestions at heading level and
GST rates are left for the accounts team to confirm. Single-use plastic items banned in India since
1 July 2022 (plastic cutlery, straws, stirrers, plates, cups and glasses, thermocol, carry bags under
120 micron) are deliberately left out.
"""
import csv
import sys
from pathlib import Path

# (code, name, parent code or '')
CATEGORIES = [
    ('HM-PKG', 'Takeaway & delivery packaging', ''),
    ('HM-PKG-PP', 'Plastic food containers (reusable PP)', 'HM-PKG'),
    ('HM-PKG-FOIL', 'Aluminium foil containers', 'HM-PKG'),
    ('HM-PKG-ECO', 'Bagasse & eco packaging', 'HM-PKG'),
    ('HM-PKG-BOX', 'Paper boxes & cartons', 'HM-PKG'),
    ('HM-PKG-DIP', 'Dip cups, pouches & seals', 'HM-PKG'),
    ('HM-CUP', 'Cups, lids & straws', ''),
    ('HM-CUP-PAPER', 'Paper cups & glasses', 'HM-CUP'),
    ('HM-CUP-LID', 'Lids, sleeves & carriers', 'HM-CUP'),
    ('HM-CUP-STRAW', 'Paper straws & wooden stirrers', 'HM-CUP'),
    ('HM-DSP', 'Disposable tableware', ''),
    ('HM-DSP-PLATE', 'Paper, bagasse & leaf plates and bowls', 'HM-DSP'),
    ('HM-DSP-CUT', 'Wooden & compostable cutlery', 'HM-DSP'),
    ('HM-DSP-TIS', 'Napkins & tissues', 'HM-DSP'),
    ('HM-BAG', 'Bags', ''),
    ('HM-BAG-PAPER', 'Paper bags', 'HM-BAG'),
    ('HM-BAG-CARRY', 'Carry & delivery bags', 'HM-BAG'),
    ('HM-BAG-WASTE', 'Garbage & storage bags', 'HM-BAG'),
    ('HM-WRP', 'Wraps, films & labels', ''),
    ('HM-WRP-FILM', 'Foil, cling film & baking paper', 'HM-WRP'),
    ('HM-WRP-LBL', 'Labels, tapes & printing rolls', 'HM-WRP'),
    ('HM-KIT', 'Kitchen consumables & smallwares', ''),
    ('HM-KIT-PPE', 'Gloves, caps & aprons', 'HM-KIT'),
    ('HM-KIT-SMALL', 'Kitchen smallwares', 'HM-KIT'),
    ('HM-KIT-STORE', 'Food storage', 'HM-KIT'),
    ('HM-CLN', 'Cleaning & hygiene', ''),
    ('HM-CLN-CHEM', 'Cleaning chemicals', 'HM-CLN'),
    ('HM-CLN-TOOL', 'Cleaning tools', 'HM-CLN'),
    ('HM-CLN-WASH', 'Washroom supplies', 'HM-CLN'),
    ('HM-CND', 'Condiment sachets & portion packs', ''),
    ('HM-TBL', 'Tableware & glassware', ''),
    ('HM-TBL-GLASS', 'Glassware', 'HM-TBL'),
    ('HM-TBL-CROCK', 'Crockery', 'HM-TBL'),
    ('HM-TBL-STEEL', 'Cutlery & steel serveware', 'HM-TBL'),
    ('HM-BAR', 'Bar supplies', ''),
    ('HM-FOH', 'Front of house & service', ''),
    ('HM-HTL', 'Hotel supplies', ''),
    ('HM-HTL-ROOM', 'Guestroom amenities', 'HM-HTL'),
    ('HM-HTL-BATH', 'Bathroom amenities & toiletries', 'HM-HTL'),
    ('HM-HTL-LINEN', 'Bed & bath linen', 'HM-HTL'),
    ('HM-HTL-FURN', 'Guestroom furniture & lighting', 'HM-HTL'),
    ('HM-HTL-HK', 'Housekeeping & operations', 'HM-HTL'),
    ('HM-HTL-SAFE', 'Safety & security', 'HM-HTL'),
    ('HM-HTL-BANQ', 'Banquet & buffet', 'HM-HTL'),
    ('HM-HTL-OUT', 'Outdoor, pool & spa', 'HM-HTL'),
]

CK, RE, CF, HO, BR = 'Cloud kitchen', 'Restaurant', 'Café', 'Hotel', 'Bar'
ALL_FB = f'{CK}, {RE}, {CF}'

# (subcategory, name, unit, pack, HSN, buyers)
ITEMS: list[tuple[str, str, str, str, str, str]] = []


def add(sub, names, unit, pack, hsn, buyers=ALL_FB):
    for n in names:
        ITEMS.append((sub, n, unit, pack, hsn, buyers))


def sizes(base, values, fmt='{b} {v}'):
    return [fmt.format(b=base, v=v) for v in values]


# Takeaway packaging
add('HM-PKG-PP', sizes('PP round container with lid', ['100 ml', '250 ml', '300 ml', '500 ml', '650 ml', '750 ml', '1000 ml']), 'PACK', '50 pcs', '3923', f'{CK}, {RE}')
add('HM-PKG-PP', sizes('PP rectangular container with lid', ['250 ml', '500 ml', '650 ml', '750 ml', '1000 ml']), 'PACK', '50 pcs', '3923', f'{CK}, {RE}')
add('HM-PKG-PP', ['PP 2-compartment meal tray with lid', 'PP 3-compartment meal tray with lid', 'PP 5-compartment thali tray with lid',
                  'PP biryani handi container 1000 ml', 'PP microwave-safe black base container 750 ml', 'Clear PET salad bowl with lid 750 ml',
                  'Clear PET dessert cup with dome lid 250 ml', 'Hinged clear clamshell box (burger / pastry)'], 'PACK', '50 pcs', '3923', f'{CK}, {RE}')
add('HM-PKG-FOIL', sizes('Aluminium foil container with lid', ['250 ml', '450 ml', '660 ml', '750 ml', '1000 ml', '1500 ml']), 'PACK', '100 pcs', '7615', f'{CK}, {RE}')
add('HM-PKG-FOIL', ['Aluminium foil round container 8 inch with lid', 'Aluminium foil tray half-size (gastronorm) with lid'], 'PACK', '50 pcs', '7615', f'{CK}, {RE}, {HO}')
add('HM-PKG-ECO', ['Bagasse clamshell box 6 inch', 'Bagasse clamshell box 8 inch', 'Bagasse clamshell box 9 inch 3-compartment',
                   'Bagasse round container with lid 500 ml', 'Bagasse round container with lid 750 ml', 'Bagasse rectangular container with lid 750 ml',
                   'Bagasse 4-compartment meal tray', 'Bagasse 5-compartment meal tray', 'Kraft paper bowl with lid 500 ml', 'Kraft paper bowl with lid 750 ml',
                   'Kraft paper bowl with lid 1000 ml', 'Kraft noodle box 26 oz', 'Kraft salad box with window'], 'PACK', '50 pcs', '4823', f'{CK}, {RE}, {CF}')
add('HM-PKG-BOX', ['Pizza box 7 inch (corrugated)', 'Pizza box 10 inch (corrugated)', 'Pizza box 12 inch (corrugated)'], 'PACK', '100 pcs', '4819', f'{CK}, {RE}')
add('HM-PKG-BOX', ['Burger box (paperboard)', 'Wrap / roll sleeve (paper)', 'French fries scoop (paper)', 'Sandwich wedge box (kraft with window)',
                   'Cake box 0.5 kg with window', 'Cake box 1 kg with window', 'Sweet box 250 g', 'Sweet box 500 g', 'Sweet box 1 kg',
                   'Pastry box single', 'Donut box 6 pieces', 'Kraft takeaway box medium', 'Corrugated delivery outer carton (shipper)'], 'PACK', '100 pcs', '4819', f'{CK}, {RE}, {CF}')
add('HM-PKG-DIP', sizes('Dip / sauce cup with lid', ['30 ml', '50 ml', '100 ml']), 'PACK', '100 pcs', '3923', f'{CK}, {RE}')
add('HM-PKG-DIP', ['Paper portion cup 2 oz', 'Kraft stand-up zip pouch 250 g', 'Kraft stand-up zip pouch 500 g', 'Laminated soup / gravy pouch 500 ml',
                   'Tamper-proof sticker seal', 'Cup sealing film roll (for sealing machine)'], 'PACK', '100 pcs', '', f'{CK}, {RE}, {CF}')

# Cups, lids, straws
add('HM-CUP-PAPER', sizes('Paper cup single wall', ['65 ml (tea)', '110 ml', '150 ml', '200 ml', '250 ml', '350 ml']), 'PACK', '50 pcs', '4823')
add('HM-CUP-PAPER', sizes('Paper cup double wall (hot)', ['8 oz', '12 oz', '16 oz']), 'PACK', '25 pcs', '4823', f'{CF}, {CK}, {RE}')
add('HM-CUP-PAPER', ['Ripple wall coffee cup 8 oz', 'Ripple wall coffee cup 12 oz', 'Paper cold drink cup 16 oz', 'Paper soup cup with lid 350 ml',
                     'Paper ice-cream cup 100 ml', 'Kulhad (clay cup) 100 ml'], 'PACK', '50 pcs', '', f'{CF}, {CK}, {RE}')
add('HM-CUP-PAPER', ['Clear PET cold beverage cup 350 ml (thick, reusable grade)', 'Clear PET cold beverage cup 500 ml (thick, reusable grade)'], 'PACK', '50 pcs', '3923', f'{CF}, {CK}')
add('HM-CUP-LID', ['Sip lid 80 mm (for 8 oz)', 'Sip lid 90 mm (for 12–16 oz)', 'Dome lid for cold cup', 'Flat lid with straw slot', 'Paper cup sleeve',
                   'Paper cup carrier 2 cups', 'Paper cup carrier 4 cups'], 'PACK', '100 pcs', '', f'{CF}, {CK}')
add('HM-CUP-STRAW', ['Paper straw 6 mm (wrapped)', 'Paper straw 8 mm (wrapped)', 'Paper straw 12 mm (bubble tea)', 'Wooden coffee stirrer 140 mm',
                     'Bamboo straw (reusable)'], 'PACK', '100 pcs', '', f'{CF}, {BR}, {RE}')

# Disposable tableware
add('HM-DSP-PLATE', ['Paper plate 7 inch', 'Paper plate 9 inch', 'Paper plate 10 inch', 'Silver-coated paper plate 10 inch', 'Bagasse plate 7 inch',
                     'Bagasse plate 10 inch', 'Bagasse 3-compartment plate', 'Bagasse bowl 180 ml', 'Bagasse bowl 360 ml', 'Areca leaf plate 6 inch',
                     'Areca leaf plate 10 inch', 'Paper bowl 150 ml', 'Paper bowl 250 ml', 'Paper boat tray (chaat / snacks)', 'Paper donna (cup bowl)'],
    'PACK', '50 pcs', '')
add('HM-DSP-CUT', ['Wooden spoon 160 mm', 'Wooden fork 160 mm', 'Wooden knife 160 mm', 'Wooden ice-cream spoon', 'Wooden cutlery kit (spoon, fork, napkin)',
                   'CPLA compostable spoon', 'CPLA compostable fork', 'Bamboo chopsticks (wrapped pair)', 'Wooden skewer 6 inch', 'Wooden toothpick (wrapped)'],
    'PACK', '100 pcs', '')
add('HM-DSP-TIS', ['Paper napkin 1-ply 30x30 cm', 'Paper napkin 2-ply 30x30 cm', 'Cocktail napkin 25x25 cm', 'Dinner napkin 40x40 cm (2-ply)',
                   'Tissue paper box (face tissue)', 'Kitchen towel roll 2-ply', 'Toilet roll 2-ply', 'M-fold hand towel', 'Jumbo toilet roll',
                   'Wet wipes (individually packed)'], 'PACK', '100 pcs', '', f'{ALL_FB}, {HO}')

# Bags
add('HM-BAG-PAPER', sizes('Kraft paper bag flat', ['small 6x8 inch', 'medium 8x10 inch', 'large 10x12 inch']), 'PACK', '100 pcs', '4819')
add('HM-BAG-PAPER', ['Kraft paper bag with twisted handle small', 'Kraft paper bag with twisted handle large', 'Kraft paper bag with flat handle medium',
                     'Brown SOS bag (square bottom) 1 kg', 'Brown SOS bag (square bottom) 2 kg', 'Greaseproof sandwich / burger bag', 'Paper bread bag (long)'],
    'PACK', '100 pcs', '4819')
add('HM-BAG-CARRY', ['Non-woven carry bag small (75 GSM)', 'Non-woven carry bag large (75 GSM)', 'Non-woven box bag for meal boxes',
                     'Plastic carry bag 120 micron and above (compliant)', 'Compostable carry bag (certified)', 'Insulated delivery bag (reusable)',
                     'Thermal pouch with zip (reusable)'], 'PACK', '100 pcs', '', f'{CK}, {RE}')
add('HM-BAG-WASTE', ['Garbage bag small 17x19 inch', 'Garbage bag medium 19x21 inch', 'Garbage bag large 24x32 inch', 'Garbage bag extra large 30x37 inch',
                     'Biodegradable garbage bag medium', 'Zip lock bag small', 'Zip lock bag medium', 'Zip lock bag large', 'Vacuum sealer bag roll',
                     'Ice bag'], 'PACK', '30 pcs', '', f'{ALL_FB}, {HO}')

# Wraps, films, labels
add('HM-WRP-FILM', ['Aluminium foil roll 9 m', 'Aluminium foil roll 72 m', 'Cling film roll 30 cm x 300 m', 'Cling film roll 45 cm x 300 m',
                    'Butter paper roll', 'Butter paper sheets 10x10 inch', 'Baking parchment paper roll', 'Food wrapping paper (burger / wrap)',
                    'Silicone baking mat'], 'EA', '1 roll', '', f'{ALL_FB}, {HO}')
add('HM-WRP-LBL', ['Thermal paper billing roll 79 mm', 'Thermal paper billing roll 57 mm', 'KOT printer roll', 'Food label sticker (date / item) roll',
                   'Day-of-week colour label set', 'Brown packing tape 2 inch', 'Clear packing tape 2 inch', 'Masking tape 1 inch', 'Food-safe marker pen'],
    'EA', '1 roll', '', f'{ALL_FB}, {HO}')

# Kitchen consumables
add('HM-KIT-PPE', ['Nitrile gloves powder-free (M)', 'Nitrile gloves powder-free (L)', 'Transparent food-handling gloves', 'Latex gloves (M)',
                   'Hair net / bouffant cap', 'Disposable chef cap', 'Disposable face mask', 'Disposable apron', 'Heat-resistant oven gloves (pair)',
                   'Cut-resistant glove'], 'PACK', '100 pcs', '', f'{ALL_FB}, {HO}')
add('HM-KIT-SMALL', ['Piping bag disposable', 'Gas lighter (kitchen)', 'Scrub-proof chopping board (colour-coded set)', 'Stainless steel ladle',
                     'Stainless steel serving spoon', 'Kitchen tongs', 'Food thermometer probe', 'Measuring cup set', 'Measuring spoon set',
                     'Portion scoop (ice-cream / rice)', 'Kitchen scissors', 'Chef knife 8 inch', 'Vegetable peeler', 'Strainer / sieve', 'Whisk',
                     'Gastronorm pan 1/1', 'Gastronorm pan 1/3', 'Sauce squeeze bottle 500 ml', 'Oil dispenser bottle', 'Spice container set'],
    'EA', '1 pc', '', f'{ALL_FB}, {HO}')
add('HM-KIT-STORE', ['Food storage container 5 L with lid', 'Food storage container 10 L with lid', 'Food storage container 20 L with lid',
                     'Ingredient bin with lid', 'Dough proofing box', 'Plastic crate (vegetables)'], 'EA', '1 pc', '', f'{ALL_FB}, {HO}')

# Cleaning
add('HM-CLN-CHEM', ['Dishwash liquid 5 L', 'Dishwash bar', 'Dishwasher detergent (machine) 5 L', 'Rinse aid (machine) 5 L', 'Floor cleaner 5 L',
                    'Surface sanitiser (food-contact safe) 5 L', 'Hand wash liquid 5 L', 'Hand sanitiser 5 L', 'Glass cleaner 5 L', 'Kitchen degreaser 5 L',
                    'Toilet cleaner 5 L', 'Phenyl 5 L', 'Oven & grill cleaner 5 L', 'Fruit & vegetable wash 5 L'], 'EA', '1 can', '', f'{ALL_FB}, {HO}')
add('HM-CLN-TOOL', ['Scrub pad (green)', 'Steel scrubber', 'Sponge scrub', 'Microfibre cloth', 'Kitchen duster cloth', 'Floor mop (flat)', 'Mop refill',
                    'Wet mop with bucket and wringer', 'Floor wiper (squeegee)', 'Broom (soft)', 'Toilet brush', 'Dustpan', 'Dustbin with lid 20 L',
                    'Pedal dustbin 30 L', 'Wet floor caution sign'], 'EA', '1 pc', '', f'{ALL_FB}, {HO}')
add('HM-CLN-WASH', ['Air freshener spray', 'Urinal cubes', 'Hand towel dispenser', 'Soap dispenser (wall)', 'Toilet roll dispenser',
                    'Sanitary bin with lid'], 'EA', '1 pc', '', f'{ALL_FB}, {HO}')

# Condiments
add('HM-CND', ['Tomato ketchup sachet 8 g', 'Chilli sauce sachet 8 g', 'Mayonnaise sachet 10 g', 'Mustard sachet', 'Sugar sachet 5 g',
               'Sugar-free sachet', 'Salt sachet 1 g', 'Pepper sachet 0.5 g', 'Oregano seasoning sachet', 'Chilli flakes sachet', 'Mint chutney portion pack',
               'Butter portion pack 10 g', 'Jam portion pack', 'Honey portion pack', 'Coffee creamer portion', 'Tea bags (individually wrapped)'],
    'PACK', '100 pcs', '', f'{CK}, {RE}, {CF}, {HO}')

# Tableware
add('HM-TBL-GLASS', ['Water tumbler 300 ml', 'Highball glass 350 ml', 'Juice glass 250 ml', 'Beer mug 400 ml', 'Wine glass 300 ml', 'Whisky glass (rocks) 300 ml',
                     'Shot glass 30 ml', 'Cocktail / martini glass', 'Mason jar glass with handle', 'Glass water jug 1.5 L'], 'EA', '6 pcs', '7013', f'{RE}, {BR}, {HO}, {CF}')
add('HM-TBL-CROCK', ['Dinner plate 10.5 inch (porcelain)', 'Quarter plate 7.5 inch', 'Soup bowl', 'Rice bowl', 'Dessert bowl', 'Pasta plate', 'Tea cup and saucer',
                     'Coffee mug', 'Serving platter oval', 'Melamine plate 10 inch', 'Melamine bowl'], 'EA', '1 pc', '', f'{RE}, {HO}, {CF}')
add('HM-TBL-STEEL', ['Table spoon (steel)', 'Dessert spoon (steel)', 'Table fork (steel)', 'Table knife (steel)', 'Tea spoon (steel)', 'Steel thali plate',
                     'Steel katori (small bowl)', 'Steel water glass', 'Steel serving bucket (balti)', 'Copper-finish serving handi', 'Sizzler plate with wooden base'],
    'EA', '12 pcs', '', f'{RE}, {HO}')

# Bar
add('HM-BAR', ['Cocktail shaker (Boston)', 'Bar jigger 30/60 ml', 'Bar spoon', 'Hawthorne strainer', 'Muddler', 'Ice bucket with tongs', 'Ice scoop',
               'Bottle opener', 'Wine opener (waiter\'s friend)', 'Pour spout', 'Bar mat', 'Coasters (paper)', 'Cocktail picks (bamboo)', 'Bar towel',
               'Speed rail bottle rack'], 'EA', '1 pc', '', f'{BR}, {RE}, {HO}')

# Front of house
add('HM-FOH', ['Menu card holder (acrylic)', 'Table number stand', 'Bill folder', 'Table tent card stand', 'Napkin holder', 'Toothpick holder',
               'Salt and pepper shaker set', 'Sugar dispenser', 'Condiment caddy', 'Tray (non-slip serving)', 'Waiter order pad (KOT book)',
               'Reserved table sign', 'Water bottle 500 ml (packaged)', 'Water bottle 1 L (packaged)'], 'EA', '1 pc', '', f'{RE}, {CF}, {HO}')

# Hotel supplies (generic names drawn from the hotel supplies list; suppliers, sites and prices removed)
add('HM-HTL-ROOM', ['Room fragrance diffuser', 'Electric kettle (guestroom)', 'Tea and coffee tray set', 'Mini bar refrigerator', 'Electronic room safe',
                    'Hair dryer (guestroom)', 'Iron and ironing board', 'Luggage rack (foldable)', 'Coat hangers (wooden)', 'Laundry bag',
                    'Do Not Disturb door hanger', 'Guest information folder', 'Notepad and pen set', 'Guest slippers (disposable, pair)', 'Bathrobe',
                    'Shoe horn', 'Shoe shine kit', 'Sewing kit', 'Guest umbrella', 'Water bottle holder', 'Room thermostat', 'Air purifier (room)',
                    'Mobile charging station', 'Clock radio', 'Room heater (portable)', 'Portable fan'], 'EA', '1 pc', '', HO)
add('HM-HTL-BATH', ['Shampoo bottle 30 ml (guest)', 'Conditioner bottle 30 ml (guest)', 'Shower gel bottle 30 ml (guest)', 'Body lotion bottle 30 ml (guest)',
                    'Soap bar 25 g (guest)', 'Dental kit (toothbrush and paste)', 'Shaving kit', 'Shower cap', 'Vanity kit (cotton buds, pads)',
                    'Comb', 'Bath salts', 'Shampoo bulk refill 5 L', 'Hand wash bulk refill 5 L', 'Wall-mounted shampoo / gel dispenser',
                    'Bath mat', 'Shower curtain with hooks', 'Towel rack', 'Bathrobe hook', 'Soap dish', 'Vanity mirror (magnifying)',
                    'Toilet paper holder', 'Hand dryer (washroom)'], 'EA', '1 pc', '', HO)
add('HM-HTL-LINEN', ['Bed sheet king (cotton)', 'Bed sheet queen (cotton)', 'Bed sheet single (cotton)', 'Duvet cover king', 'Duvet insert king',
                     'Pillow (hollow fibre)', 'Pillow (memory foam)', 'Pillow cover', 'Pillow protector', 'Mattress protector (waterproof) king',
                     'Bed runner', 'Bed skirt', 'Throw blanket', 'Bath towel', 'Hand towel', 'Face towel', 'Pool towel', 'Spa robe',
                     'Blackout curtain', 'Table cloth', 'Cloth napkin'], 'EA', '1 pc', '', HO)
add('HM-HTL-FURN', ['King bed frame', 'Mattress king (pocket spring)', 'Mattress queen', 'Bedside table', 'Work desk', 'Desk chair', 'Armchair',
                    'Coffee table', 'Wardrobe', 'Luggage bench', 'Bedside lamp', 'Desk lamp', 'Reading light', 'Wall art (framed)', 'Wall clock',
                    'Full-length mirror', 'Room divider', 'Sofa (lounge)', 'Lobby lounge chair', 'Reception desk', 'TV console'], 'EA', '1 pc', '', HO)
add('HM-HTL-HK', ['Housekeeping cart', 'Laundry cart', 'Luggage trolley (bell cart)', 'Commercial vacuum cleaner', 'Floor scrubber', 'Carpet cleaner',
                  'Window cleaning kit', 'Linen trolley', 'Umbrella stand', 'Key card (RFID)', 'Key card holder', 'Electronic door lock',
                  'Staff uniform', 'Two-way radio', 'Luggage tag', 'Luggage scale'], 'EA', '1 pc', '', HO)
add('HM-HTL-SAFE', ['Fire extinguisher (ABC) 4 kg', 'Fire extinguisher (CO2) 4.5 kg', 'Smoke detector', 'Emergency exit sign (illuminated)',
                    'Emergency light', 'Fire evacuation plan poster', 'First aid kit', 'CCTV camera', 'Metal detector (handheld)', 'Fire blanket',
                    'Safety signage set'], 'EA', '1 pc', '', HO)
add('HM-HTL-BANQ', ['Chafing dish (rectangular)', 'Chafing dish (round)', 'Chafing fuel can', 'Buffet riser', 'Banquet table (foldable)', 'Banquet chair',
                    'Chair cover', 'Food warmer (electric)', 'Beverage dispenser', 'Room service tray', 'Room service trolley', 'High chair (kids)'],
    'EA', '1 pc', '', f'{HO}, {RE}')
add('HM-HTL-OUT', ['Pool lounger', 'Patio umbrella', 'Outdoor dining set', 'Garden chair', 'Outdoor heater', 'Pool cleaning kit', 'Sauna bench',
                   'Spa massage table', 'Massage oil 5 L'], 'EA', '1 pc', '', HO)


def build(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    names = {c: n for c, n, _ in CATEGORIES}
    parent = {c: p for c, _, p in CATEGORIES}
    seen, rows, counters = set(), [], {}
    for sub, name, unit, pack, hsn, buyers in ITEMS:
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        counters[sub] = counters.get(sub, 0) + 1
        code = f'{sub}-{counters[sub]:03d}'
        rows.append({'code': code, 'name': name, 'category_code': parent[sub] or sub, 'subcategory_code': sub if parent[sub] else '',
                     'unit': unit, 'pack': pack, 'hsn': hsn, 'buyers': buyers})

    with open(out / 'product-categories.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['source_key', 'code', 'name', 'parent_code'])
        for c, n, p in sorted(CATEGORIES, key=lambda r: (r[2] != '', r[0])):   # parents first
            w.writerow([c, c, n, p])
    with open(out / 'products.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['source_key', 'code', 'name', 'description', 'category_code', 'subcategory_code', 'uom_code', 'purchase_uom_code', 'sales_uom_code',
                    'hsn_sac', 'item_type', 'catalogue_status', 'procurement_eligible', 'sales_eligible'])
        for r in rows:
            w.writerow([r['code'], r['code'], r['name'], f"Pack: {r['pack']}. Typical buyers: {r['buyers']}.", r['category_code'], r['subcategory_code'],
                        r['unit'], r['unit'], r['unit'], r['hsn'], 'stock_goods', 'draft', 'true', 'true'])

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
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

    notes = wb.active
    notes.title = 'Read me'
    lines = [
        'HORECA starter item master',
        f'{len(rows)} items in {sum(1 for c in CATEGORIES if c[2] == "")} categories and {sum(1 for c in CATEGORIES if c[2])} subcategories.',
        '',
        'What it is: generic items that restaurants, cloud kitchens, cafés, bars and hotels buy often. No brands, suppliers or prices.',
        'Pack size is the usual trade pack; change it to match your suppliers. One row per size, so each size can carry its own price and stock.',
        'HSN: a suggested 4-digit heading only where the whole group shares one; blank where items differ. GST rate: left blank on purpose. The accounts team must confirm both (several rates changed in the Sept 2025 GST revision).',
        'Left out on purpose: single-use plastic items banned in India since 1 July 2022 (plastic cutlery, straws, stirrers, plates, cups, glasses,',
        '  thermocol items, plastic carry bags under 120 micron). Wooden, paper, bagasse and CPLA alternatives are included instead.',
        'Hotel items come from the hotel supplies list, cleaned up and de-duplicated; the supplier names, websites, phone numbers and price ranges were removed.',
        '',
        'Import order (Data migration page): 1) product-categories.csv  2) products.csv.',
        'Products import as draft (not sold until approved). Units used: EA, PACK, KG, L, CTN must exist in Units of measure.',
    ]
    for line in lines:
        notes.append([line])
    notes['A1'].font = Font(bold=True, size=14)
    notes.column_dimensions['A'].width = 150
    for row in notes.iter_rows():
        row[0].alignment = Alignment(wrap_text=False)

    sheet(wb.create_sheet('Items'), ['Code', 'Item', 'Category', 'Subcategory', 'Unit', 'Pack size', 'Suggested HSN', 'GST rate (confirm)', 'Typical buyers'],
          [[r['code'], r['name'], names[r['category_code']], names.get(r['subcategory_code'], ''), r['unit'], r['pack'], r['hsn'], '', r['buyers']] for r in rows],
          [18, 58, 32, 40, 7, 11, 14, 17, 44])
    counts = {}
    for r in rows:
        counts[r['subcategory_code'] or r['category_code']] = counts.get(r['subcategory_code'] or r['category_code'], 0) + 1
    sheet(wb.create_sheet('Categories'), ['Code', 'Name', 'Parent', 'Items'],
          [[c, n, names.get(p, ''), counts.get(c, sum(v for k, v in counts.items() if parent.get(k) == c))] for c, n, p in CATEGORIES], [16, 44, 32, 8])
    wb.save(out / 'HORECA-item-master.xlsx')
    return len(rows)


if __name__ == '__main__':
    target = Path(sys.argv[1] if len(sys.argv) > 1 else 'docs/item-master')
    print(f'{build(target)} items written to {target}')
