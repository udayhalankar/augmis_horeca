"""The HORECA starter catalogue: one listing per product, with sizes, packs, colours and weights as options (Magento / WooCommerce style).
Different kinds, materials or fuels are separate products (see SPLIT at the end).

Each listing becomes either a simple product (no options) or a configurable product whose option combinations each get their
own SKU, so each can carry its own price and stock. Items are generic: no brands, suppliers or prices. HSN codes are
heading-level suggestions only where the whole listing shares one; GST rates are left for the accounts team.

Single-use plastic items banned in India since 1 July 2022 (plastic cutlery, straws, stirrers, plates, cups and glasses,
thermocol, carry bags under 120 micron) are deliberately left out."""
import re
from dataclasses import dataclass, field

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
    ('HM-KIT-SMALL', 'Kitchen hand tools & smallwares', 'HM-KIT'),
    ('HM-KIT-KNIFE', 'Knives & cutting boards', 'HM-KIT'),
    ('HM-KIT-STORE', 'Food storage', 'HM-KIT'),
    ('HM-CKW', 'Cookware & bakeware', ''),
    ('HM-CKW-POT', 'Pots, pans & Indian cookware', 'HM-CKW'),
    ('HM-CKW-GN', 'Gastronorm & steam table pans', 'HM-CKW'),
    ('HM-CKW-BAKE', 'Bakeware', 'HM-CKW'),
    ('HM-EQP', 'Kitchen equipment', ''),
    ('HM-EQP-COOK', 'Cooking line (ranges, fryers, griddles, tandoor)', 'HM-EQP'),
    ('HM-EQP-OVEN', 'Ovens (combi, convection, pizza, deck, microwave)', 'HM-EQP'),
    ('HM-EQP-PREP', 'Food preparation machines', 'HM-EQP'),
    ('HM-EQP-BAKE', 'Bakery equipment', 'HM-EQP'),
    ('HM-EQP-SNACK', 'Snack & fast-food equipment', 'HM-EQP'),
    ('HM-EQP-HOLD', 'Food holding & warming', 'HM-EQP'),
    ('HM-EQP-WASH', 'Dishwashing & laundry machines', 'HM-EQP'),
    ('HM-EQP-FAB', 'Stainless steel fabrication', 'HM-EQP'),
    ('HM-REF', 'Refrigeration & ice', ''),
    ('HM-REF-COLD', 'Refrigerators, freezers & chillers', 'HM-REF'),
    ('HM-REF-DISP', 'Display & bar refrigeration', 'HM-REF'),
    ('HM-REF-ICE', 'Ice machines', 'HM-REF'),
    ('HM-BEV', 'Coffee, bar & beverage equipment', ''),
    ('HM-BEV-COFFEE', 'Coffee & tea machines', 'HM-BEV'),
    ('HM-BEV-DRINK', 'Juicers, blenders & drink dispensers', 'HM-BEV'),
    ('HM-CLN', 'Cleaning & hygiene', ''),
    ('HM-CLN-CHEM', 'Cleaning chemicals', 'HM-CLN'),
    ('HM-CLN-TOOL', 'Cleaning tools', 'HM-CLN'),
    ('HM-CLN-WASH', 'Washroom supplies', 'HM-CLN'),
    ('HM-CLN-MACH', 'Cleaning machines', 'HM-CLN'),
    ('HM-CND', 'Condiment sachets & portion packs', ''),
    ('HM-TBL', 'Tableware & glassware', ''),
    ('HM-TBL-GLASS', 'Glassware', 'HM-TBL'),
    ('HM-TBL-CROCK', 'Crockery', 'HM-TBL'),
    ('HM-TBL-STEEL', 'Cutlery & steel serveware', 'HM-TBL'),
    ('HM-TBL-DECOR', 'Table linen & décor', 'HM-TBL'),
    ('HM-BAR', 'Bar supplies', ''),
    ('HM-FOH', 'Front of house & service', ''),
    ('HM-FUR', 'Restaurant furniture', ''),
    ('HM-FUR-SEAT', 'Chairs, stools & sofas', 'HM-FUR'),
    ('HM-FUR-TABLE', 'Tables', 'HM-FUR'),
    ('HM-FUR-OUT', 'Outdoor furniture', 'HM-FUR'),
    ('HM-STR', 'Storage & transport', ''),
    ('HM-STR-RACK', 'Shelving & racks', 'HM-STR'),
    ('HM-STR-CART', 'Trolleys & carts', 'HM-STR'),
    ('HM-HTL', 'Hotel supplies', ''),
    ('HM-HTL-ROOM', 'Guestroom amenities', 'HM-HTL'),
    ('HM-HTL-BATH', 'Bathroom amenities & toiletries', 'HM-HTL'),
    ('HM-HTL-BFIX', 'Bathroom fixtures & accessories', 'HM-HTL'),
    ('HM-HTL-LINEN', 'Bed & bath linen', 'HM-HTL'),
    ('HM-HTL-FURN', 'Guestroom furniture', 'HM-HTL'),
    ('HM-HTL-LIGHT', 'Lighting, fans & climate', 'HM-HTL'),
    ('HM-HTL-HK', 'Housekeeping & operations', 'HM-HTL'),
    ('HM-HTL-SAFE', 'Safety & security', 'HM-HTL'),
    ('HM-HTL-BANQ', 'Banquet & buffet', 'HM-HTL'),
    ('HM-HTL-OUT', 'Outdoor, pool & spa', 'HM-HTL'),
    ('HM-HTL-FIT', 'Fitness equipment', 'HM-HTL'),
]

CK, RE, CF, HO, BR, BK, CT = 'Cloud kitchen', 'Restaurant', 'Café', 'Hotel', 'Bar', 'Bakery', 'Caterer'
FB = f'{CK}, {RE}, {CF}'
ALL = f'{CK}, {RE}, {CF}, {HO}'
KITCHEN = f'{RE}, {CK}, {HO}, {CT}'


@dataclass
class Listing:
    sub: str
    name: str
    options: list = field(default_factory=list)   # [(option name, [values])]; every combination is one SKU
    unit: str = 'EA'
    hsn: str = ''
    buyers: str = ALL
    desc: str = ''


LISTINGS: list[Listing] = []


def L(sub, name, options=None, unit='EA', hsn='', buyers=ALL, desc=''):
    LISTINGS.append(Listing(sub, name, list(options or []), unit, hsn, buyers, desc))


SLEEVE_CARTON = ('Pack', ['50 pcs', '500 pcs (carton)'])
HUNDRED_CARTON = ('Pack', ['100 pcs', '1000 pcs (carton)'])

# ---------------------------------------------------------------- Takeaway & delivery packaging
L('HM-PKG-PP', 'PP round container with lid', [('Capacity', ['100 ml', '250 ml', '300 ml', '500 ml', '650 ml', '750 ml', '1000 ml']), SLEEVE_CARTON], 'PACK', '3923', f'{CK}, {RE}',
  'Microwave-safe, leak-resistant, food-grade polypropylene.')
L('HM-PKG-PP', 'PP rectangular container with lid', [('Capacity', ['250 ml', '500 ml', '650 ml', '750 ml', '1000 ml']), SLEEVE_CARTON], 'PACK', '3923', f'{CK}, {RE}')
L('HM-PKG-PP', 'PP compartment meal tray with lid', [('Compartments', ['2', '3', '5 (thali)']), SLEEVE_CARTON], 'PACK', '3923', f'{CK}, {RE}')
L('HM-PKG-PP', 'PP biryani handi container', [('Capacity', ['500 ml', '750 ml', '1000 ml']), SLEEVE_CARTON], 'PACK', '3923', f'{CK}, {RE}')
L('HM-PKG-PP', 'Black base microwave container with clear lid', [('Capacity', ['500 ml', '750 ml', '1000 ml']), SLEEVE_CARTON], 'PACK', '3923', f'{CK}, {RE}')
L('HM-PKG-PP', 'Clear PET salad bowl with lid', [('Capacity', ['500 ml', '750 ml', '1000 ml']), SLEEVE_CARTON], 'PACK', '3923', f'{CK}, {CF}')
L('HM-PKG-PP', 'Clear PET dessert cup with dome lid', [('Capacity', ['150 ml', '250 ml', '350 ml']), SLEEVE_CARTON], 'PACK', '3923', f'{CF}, {BK}')
L('HM-PKG-PP', 'Hinged clear clamshell box', [('Size', ['Small (pastry)', 'Medium (burger)', 'Large (meal)']), SLEEVE_CARTON], 'PACK', '3923', f'{CF}, {BK}, {CK}')
L('HM-PKG-FOIL', 'Aluminium foil container with lid', [('Capacity', ['250 ml', '450 ml', '660 ml', '750 ml', '1000 ml', '1500 ml']), HUNDRED_CARTON], 'PACK', '7615', f'{CK}, {RE}')
L('HM-PKG-FOIL', 'Aluminium foil round container with lid', [('Diameter', ['7 inch', '8 inch', '9 inch'])], 'PACK', '7615', f'{CK}, {RE}, {BK}', 'Pack of 50.')
L('HM-PKG-FOIL', 'Aluminium foil gastronorm tray with lid', [('Size', ['Half size', 'Full size'])], 'PACK', '7615', f'{CT}, {HO}, {RE}', 'Pack of 50. For catering and buffet.')
L('HM-PKG-ECO', 'Bagasse clamshell box', [('Size', ['6 inch', '8 inch', '9 inch', '9 inch 3-compartment']), SLEEVE_CARTON], 'PACK', '4823', f'{CK}, {RE}, {CF}')
L('HM-PKG-ECO', 'Bagasse round container with lid', [('Capacity', ['500 ml', '750 ml', '1000 ml']), SLEEVE_CARTON], 'PACK', '4823', f'{CK}, {RE}')
L('HM-PKG-ECO', 'Bagasse rectangular container with lid', [('Capacity', ['500 ml', '750 ml', '1000 ml']), SLEEVE_CARTON], 'PACK', '4823', f'{CK}, {RE}')
L('HM-PKG-ECO', 'Bagasse compartment meal tray', [('Compartments', ['4', '5']), SLEEVE_CARTON], 'PACK', '4823', f'{CK}, {RE}, {CT}')
L('HM-PKG-ECO', 'Kraft paper bowl with lid', [('Capacity', ['500 ml', '750 ml', '1000 ml', '1300 ml']), SLEEVE_CARTON], 'PACK', '4823', f'{CK}, {RE}, {CF}')
L('HM-PKG-ECO', 'Kraft noodle box', [('Capacity', ['16 oz', '26 oz', '32 oz']), SLEEVE_CARTON], 'PACK', '4819', f'{CK}, {RE}')
L('HM-PKG-ECO', 'Kraft salad box with window', [('Size', ['Medium', 'Large']), SLEEVE_CARTON], 'PACK', '4819', f'{CK}, {CF}')
L('HM-PKG-BOX', 'Pizza box (corrugated)', [('Size', ['7 inch', '10 inch', '12 inch', '14 inch'])], 'PACK', '4819', f'{CK}, {RE}', 'Pack of 100.')
L('HM-PKG-BOX', 'Burger box (paperboard)', [('Size', ['Regular', 'Large'])], 'PACK', '4819', f'{CK}, {RE}, {CF}', 'Pack of 100.')
L('HM-PKG-BOX', 'Cake box with window', [('Size', ['0.5 kg', '1 kg', '2 kg'])], 'PACK', '4819', f'{BK}, {CF}', 'Pack of 50.')
L('HM-PKG-BOX', 'Sweet box', [('Size', ['250 g', '500 g', '1 kg'])], 'PACK', '4819', f'{BK}, {RE}', 'Pack of 100.')
L('HM-PKG-BOX', 'Pastry box', [('Holds', ['1 piece', '2 pieces', '4 pieces', '6 pieces'])], 'PACK', '4819', f'{BK}, {CF}', 'Pack of 100.')
L('HM-PKG-BOX', 'Donut box', [('Holds', ['2 donuts', '6 donuts', '12 donuts'])], 'PACK', '4819', f'{BK}, {CF}', 'Pack of 100.')
L('HM-PKG-BOX', 'Kraft takeaway box', [('Size', ['Small', 'Medium', 'Large'])], 'PACK', '4819', f'{CK}, {RE}', 'Pack of 100.')
L('HM-PKG-BOX', 'Wrap / roll sleeve (paper)', [], 'PACK', '4819', f'{CK}, {RE}', 'Pack of 100.')
L('HM-PKG-BOX', 'French fries scoop (paper)', [('Size', ['Small', 'Medium', 'Large'])], 'PACK', '4819', f'{CK}, {RE}, {CF}', 'Pack of 100.')
L('HM-PKG-BOX', 'Sandwich wedge box (kraft with window)', [], 'PACK', '4819', f'{CF}, {BK}', 'Pack of 100.')
L('HM-PKG-BOX', 'Corrugated delivery outer carton (shipper)', [('Size', ['Small', 'Medium', 'Large'])], 'PACK', '4819', f'{CK}, {RE}', 'Pack of 25.')
L('HM-PKG-DIP', 'Dip / sauce cup with lid', [('Capacity', ['30 ml', '50 ml', '100 ml']), HUNDRED_CARTON], 'PACK', '3923', f'{CK}, {RE}')
L('HM-PKG-DIP', 'Paper portion cup', [('Capacity', ['1 oz', '2 oz', '4 oz']), HUNDRED_CARTON], 'PACK', '4823', f'{CK}, {RE}, {CF}')
L('HM-PKG-DIP', 'Kraft stand-up zip pouch', [('Size', ['100 g', '250 g', '500 g', '1 kg'])], 'PACK', '3923', f'{CF}, {BK}', 'Pack of 100.')
L('HM-PKG-DIP', 'Laminated soup / gravy pouch', [('Capacity', ['250 ml', '500 ml'])], 'PACK', '3923', f'{CK}, {RE}', 'Pack of 100.')
L('HM-PKG-DIP', 'Tamper-proof sticker seal', [('Pack', ['500 stickers (roll)', '1000 stickers (roll)'])], 'PACK', '4821', f'{CK}, {RE}')
L('HM-PKG-DIP', 'Cup sealing film roll', [('Width', ['90 mm cups', '95 mm cups'])], 'EA', '3920', f'{CF}, {CK}', 'For cup sealing machines.')

# ---------------------------------------------------------------- Cups, lids & straws
L('HM-CUP-PAPER', 'Paper cup single wall', [('Capacity', ['65 ml (tea)', '110 ml', '150 ml', '200 ml', '250 ml', '350 ml']), SLEEVE_CARTON], 'PACK', '4823', FB)
L('HM-CUP-PAPER', 'Paper cup double wall (hot)', [('Capacity', ['8 oz', '12 oz', '16 oz']), ('Pack', ['25 pcs', '500 pcs (carton)'])], 'PACK', '4823', f'{CF}, {CK}, {RE}')
L('HM-CUP-PAPER', 'Ripple wall coffee cup', [('Capacity', ['8 oz', '12 oz', '16 oz']), ('Pack', ['25 pcs', '500 pcs (carton)'])], 'PACK', '4823', f'{CF}, {CK}')
L('HM-CUP-PAPER', 'Paper cold drink cup', [('Capacity', ['12 oz', '16 oz', '22 oz']), SLEEVE_CARTON], 'PACK', '4823', f'{CF}, {CK}')
L('HM-CUP-PAPER', 'Paper soup cup with lid', [('Capacity', ['250 ml', '350 ml', '500 ml']), SLEEVE_CARTON], 'PACK', '4823', f'{CK}, {RE}')
L('HM-CUP-PAPER', 'Paper ice-cream cup', [('Capacity', ['60 ml', '100 ml', '150 ml']), SLEEVE_CARTON], 'PACK', '4823', f'{CF}, {BK}')
L('HM-CUP-PAPER', 'Kulhad (clay cup)', [('Capacity', ['80 ml', '100 ml', '200 ml (lassi)'])], 'PACK', '6912', f'{CF}, {RE}', 'Pack of 50.')
L('HM-CUP-PAPER', 'Clear PET cold beverage cup (thick, reusable grade)', [('Capacity', ['350 ml', '500 ml', '700 ml']), SLEEVE_CARTON], 'PACK', '3923', f'{CF}, {CK}')
L('HM-CUP-LID', 'Sip lid for hot cups', [('Fits', ['80 mm (8 oz)', '90 mm (12–16 oz)']), HUNDRED_CARTON], 'PACK', '3923', f'{CF}, {CK}')
L('HM-CUP-LID', 'Lid for cold cups', [('Type', ['Dome', 'Flat with straw slot']), ('Fits', ['90 mm', '95 mm']), HUNDRED_CARTON], 'PACK', '3923', f'{CF}, {CK}')
L('HM-CUP-LID', 'Paper cup sleeve', [('Fits', ['8 oz', '12–16 oz'])], 'PACK', '4823', CF, 'Pack of 100.')
L('HM-CUP-LID', 'Paper cup carrier', [('Holds', ['2 cups', '4 cups'])], 'PACK', '4823', f'{CF}, {CK}', 'Pack of 100.')
L('HM-CUP-STRAW', 'Paper straw (wrapped)', [('Diameter', ['6 mm', '8 mm', '12 mm (bubble tea)']), ('Pack', ['100 pcs', '2500 pcs (carton)'])], 'PACK', '4823', f'{CF}, {BR}, {RE}')
L('HM-CUP-STRAW', 'Wooden coffee stirrer', [('Length', ['140 mm', '190 mm']), ('Pack', ['1000 pcs', '10000 pcs (carton)'])], 'PACK', '4421', CF)
L('HM-CUP-STRAW', 'Bamboo straw (reusable)', [], 'PACK', '4602', f'{CF}, {BR}, {HO}', 'Pack of 10 with cleaning brush.')

# ---------------------------------------------------------------- Disposable tableware
L('HM-DSP-PLATE', 'Paper plate', [('Size', ['7 inch', '9 inch', '10 inch', '12 inch']), ('Finish', ['Plain', 'Silver-coated']), SLEEVE_CARTON], 'PACK', '4823', f'{CT}, {RE}')
L('HM-DSP-PLATE', 'Bagasse plate', [('Size', ['6 inch', '7 inch', '9 inch', '10 inch', '10 inch 3-compartment']), SLEEVE_CARTON], 'PACK', '4823', f'{CT}, {RE}, {CK}')
L('HM-DSP-PLATE', 'Bagasse bowl', [('Capacity', ['180 ml', '240 ml', '360 ml', '500 ml']), SLEEVE_CARTON], 'PACK', '4823', f'{CT}, {RE}, {CK}')
L('HM-DSP-PLATE', 'Areca leaf plate', [('Size', ['6 inch', '8 inch', '10 inch', '12 inch']), ('Shape', ['Round', 'Square'])], 'PACK', '4602', f'{CT}, {RE}', 'Pack of 25.')
L('HM-DSP-PLATE', 'Paper bowl', [('Capacity', ['150 ml', '250 ml', '350 ml']), SLEEVE_CARTON], 'PACK', '4823', f'{CT}, {RE}, {CF}')
L('HM-DSP-PLATE', 'Paper boat tray (chaat / snacks)', [('Size', ['Small', 'Medium', 'Large']), SLEEVE_CARTON], 'PACK', '4823', f'{RE}, {CF}, {CT}')
L('HM-DSP-PLATE', 'Paper donna (cup bowl)', [('Size', ['Small', 'Large'])], 'PACK', '4823', f'{RE}, {CT}', 'Pack of 100.')
L('HM-DSP-CUT', 'Wooden cutlery', [('Item', ['Spoon', 'Fork', 'Knife', 'Ice-cream spoon']), ('Pack', ['100 pcs', '2000 pcs (carton)'])], 'PACK', '4419', FB)
L('HM-DSP-CUT', 'Wooden cutlery kit (spoon, fork, napkin)', [], 'PACK', '4419', f'{CK}, {RE}', 'Pack of 100 kits.')
L('HM-DSP-CUT', 'CPLA compostable cutlery', [('Item', ['Spoon', 'Fork', 'Knife']), ('Pack', ['50 pcs', '1000 pcs (carton)'])], 'PACK', '3923', f'{CK}, {RE}, {CF}')
L('HM-DSP-CUT', 'Bamboo chopsticks (wrapped pair)', [], 'PACK', '4419', f'{CK}, {RE}', 'Pack of 100 pairs.')
L('HM-DSP-CUT', 'Wooden skewer', [('Length', ['4 inch', '6 inch', '8 inch', '12 inch'])], 'PACK', '4421', f'{RE}, {CT}, {BR}', 'Pack of 100.')
L('HM-DSP-CUT', 'Wooden toothpick (wrapped)', [], 'PACK', '4421', ALL, 'Pack of 1000.')
L('HM-DSP-TIS', 'Paper napkin', [('Size', ['25 x 25 cm (cocktail)', '30 x 30 cm', '40 x 40 cm (dinner)']), ('Ply', ['1-ply', '2-ply']), ('Pack', ['100 pcs', '2400 pcs (carton)'])],
  'PACK', '4818', ALL)
L('HM-DSP-TIS', 'Tissue paper box (face tissue)', [('Pack', ['1 box', '30 boxes (carton)'])], 'PACK', '4818', ALL)
L('HM-DSP-TIS', 'Kitchen towel roll 2-ply', [('Pack', ['2 rolls', '24 rolls (carton)'])], 'PACK', '4818', ALL)
L('HM-DSP-TIS', 'Toilet roll', [('Type', ['Standard 2-ply', 'Jumbo roll']), ('Pack', ['10 rolls', '48 rolls (carton)'])], 'PACK', '4818', ALL)
L('HM-DSP-TIS', 'M-fold hand towel', [('Pack', ['150 sheets', '20 packs (carton)'])], 'PACK', '4818', ALL)
L('HM-DSP-TIS', 'Wet wipes (individually packed)', [], 'PACK', '3401', ALL, 'Pack of 100.')

# ---------------------------------------------------------------- Bags
L('HM-BAG-PAPER', 'Kraft paper bag flat', [('Size', ['Small 6 x 8 inch', 'Medium 8 x 10 inch', 'Large 10 x 12 inch'])], 'PACK', '4819', FB, 'Pack of 100.')
L('HM-BAG-PAPER', 'Kraft paper bag with handle', [('Handle', ['Twisted', 'Flat']), ('Size', ['Small', 'Medium', 'Large'])], 'PACK', '4819', FB, 'Pack of 100.')
L('HM-BAG-PAPER', 'Brown SOS bag (square bottom)', [('Size', ['0.5 kg', '1 kg', '2 kg', '5 kg'])], 'PACK', '4819', FB, 'Pack of 100.')
L('HM-BAG-PAPER', 'Greaseproof sandwich / burger bag', [], 'PACK', '4819', FB, 'Pack of 100.')
L('HM-BAG-PAPER', 'Paper bread bag (long)', [], 'PACK', '4819', f'{BK}, {CF}', 'Pack of 100.')
L('HM-BAG-CARRY', 'Non-woven carry bag (75 GSM)', [('Size', ['Small', 'Medium', 'Large']), ('Style', ['W-cut', 'Box bag for meal boxes'])], 'PACK', '6305', f'{CK}, {RE}', 'Pack of 100.')
L('HM-BAG-CARRY', 'Plastic carry bag 120 micron and above (compliant)', [('Size', ['Small', 'Medium', 'Large'])], 'PACK', '3923', f'{CK}, {RE}', 'Pack of 100.')
L('HM-BAG-CARRY', 'Compostable carry bag (certified)', [('Size', ['Small', 'Medium', 'Large'])], 'PACK', '3923', f'{CK}, {RE}', 'Pack of 100.')
L('HM-BAG-CARRY', 'Insulated delivery bag (reusable)', [('Size', ['Small (2 meals)', 'Medium (6 meals)', 'Large (pizza / 12 meals)'])], 'EA', '4202', f'{CK}, {RE}')
L('HM-BAG-CARRY', 'Thermal pouch with zip (reusable)', [], 'PACK', '3923', f'{CK}, {RE}', 'Pack of 50.')
L('HM-BAG-WASTE', 'Garbage bag', [('Size', ['Small 17 x 19 inch', 'Medium 19 x 21 inch', 'Large 24 x 32 inch', 'Extra large 30 x 37 inch']), ('Type', ['Black', 'Biodegradable'])],
  'PACK', '3923', ALL, 'Pack of 30.')
L('HM-BAG-WASTE', 'Zip lock bag', [('Size', ['Small', 'Medium', 'Large'])], 'PACK', '3923', ALL, 'Pack of 100.')
L('HM-BAG-WASTE', 'Vacuum sealer bag roll', [('Width', ['20 cm', '28 cm'])], 'EA', '3920', f'{RE}, {CK}, {HO}')
L('HM-BAG-WASTE', 'Ice bag', [], 'PACK', '3923', f'{BR}, {HO}, {CT}', 'Pack of 100.')

# ---------------------------------------------------------------- Wraps, films & labels
L('HM-WRP-FILM', 'Aluminium foil roll', [('Length', ['9 m', '25 m', '72 m']), ('Width', ['30 cm', '45 cm'])], 'EA', '7607', ALL)
L('HM-WRP-FILM', 'Cling film roll', [('Width', ['30 cm', '45 cm']), ('Length', ['300 m', '1500 m'])], 'EA', '3920', ALL)
L('HM-WRP-FILM', 'Butter paper', [('Type', ['Roll', 'Sheets 10 x 10 inch'])], 'EA', '4806', ALL)
L('HM-WRP-FILM', 'Baking parchment paper roll', [], 'EA', '4806', f'{BK}, {RE}, {HO}')
L('HM-WRP-FILM', 'Food wrapping paper (burger / wrap)', [('Size', ['25 x 25 cm', '30 x 30 cm'])], 'PACK', '4806', f'{CK}, {RE}', 'Pack of 500 sheets.')
L('HM-WRP-FILM', 'Silicone baking mat', [('Size', ['Half sheet', 'Full sheet'])], 'EA', '3924', f'{BK}, {HO}')
L('HM-WRP-LBL', 'Thermal paper billing roll', [('Width', ['57 mm', '79 mm']), ('Pack', ['10 rolls', '100 rolls (carton)'])], 'PACK', '4811', ALL, 'Also used as KOT printer rolls.')
L('HM-WRP-LBL', 'Food label sticker roll', [('Type', ['Date / item label', 'Day-of-week colour set'])], 'EA', '4821', ALL)
L('HM-WRP-LBL', 'Packing tape', [('Type', ['Brown 2 inch', 'Clear 2 inch', 'Masking 1 inch'])], 'PACK', '3919', ALL, 'Pack of 6 rolls.')
L('HM-WRP-LBL', 'Food-safe marker pen', [], 'PACK', '9608', ALL, 'Pack of 10.')

# ---------------------------------------------------------------- Kitchen consumables & smallwares
L('HM-KIT-PPE', 'Nitrile gloves powder-free', [('Size', ['S', 'M', 'L', 'XL']), ('Colour', ['Blue', 'Black'])], 'PACK', '4015', ALL, 'Box of 100.')
L('HM-KIT-PPE', 'Latex gloves', [('Size', ['S', 'M', 'L'])], 'PACK', '4015', ALL, 'Box of 100.')
L('HM-KIT-PPE', 'Transparent food-handling gloves', [], 'PACK', '3926', ALL, 'Pack of 100.')
L('HM-KIT-PPE', 'Hair net / bouffant cap', [('Colour', ['White', 'Blue'])], 'PACK', '6505', ALL, 'Pack of 100.')
L('HM-KIT-PPE', 'Disposable chef cap', [], 'PACK', '6505', KITCHEN, 'Pack of 100.')
L('HM-KIT-PPE', 'Disposable face mask', [], 'PACK', '6307', ALL, 'Pack of 50.')
L('HM-KIT-PPE', 'Disposable apron', [], 'PACK', '3926', ALL, 'Pack of 100.')
L('HM-KIT-PPE', 'Heat-resistant oven gloves (pair)', [('Length', ['Standard', 'Long (elbow)'])], 'EA', '6116', KITCHEN)
L('HM-KIT-PPE', 'Cut-resistant glove', [('Size', ['M', 'L'])], 'EA', '6116', KITCHEN)
L('HM-KIT-PPE', 'Chef coat', [('Size', ['S', 'M', 'L', 'XL', 'XXL']), ('Colour', ['White', 'Black'])], 'EA', '6211', KITCHEN)
L('HM-KIT-PPE', 'Kitchen apron (cotton)', [('Style', ['Bib', 'Waist']), ('Colour', ['Black', 'Denim', 'White'])], 'EA', '6211', ALL)
L('HM-KIT-PPE', 'Anti-slip kitchen shoes', [('Size', ['6', '7', '8', '9', '10', '11'])], 'EA', '6402', KITCHEN)
L('HM-KIT-SMALL', 'Stainless steel ladle', [('Capacity', ['60 ml', '120 ml', '240 ml'])], 'EA', '7323', KITCHEN)
L('HM-KIT-SMALL', 'Stainless steel serving spoon', [('Type', ['Solid', 'Slotted', 'Perforated'])], 'EA', '8215', KITCHEN)
L('HM-KIT-SMALL', 'Skimmer / jhara', [('Diameter', ['12 cm', '16 cm', '20 cm'])], 'EA', '7323', KITCHEN)
L('HM-KIT-SMALL', 'Turner / spatula', [('Type', ['Solid', 'Slotted', 'Fish turner', 'Offset'])], 'EA', '8215', KITCHEN)
L('HM-KIT-SMALL', 'Kitchen tongs', [('Length', ['9 inch', '12 inch', '16 inch'])], 'EA', '8215', KITCHEN)
L('HM-KIT-SMALL', 'Whisk', [('Length', ['10 inch', '14 inch', '18 inch'])], 'EA', '8215', f'{KITCHEN}, {BK}')
L('HM-KIT-SMALL', 'Strainer / sieve', [('Diameter', ['15 cm', '20 cm', '25 cm']), ('Mesh', ['Fine', 'Coarse'])], 'EA', '7323', KITCHEN)
L('HM-KIT-SMALL', 'Colander', [('Diameter', ['24 cm', '32 cm', '40 cm'])], 'EA', '7323', KITCHEN)
L('HM-KIT-SMALL', 'Mixing bowl (stainless steel)', [('Capacity', ['1.5 L', '3 L', '5 L', '8 L', '13 L'])], 'EA', '7323', f'{KITCHEN}, {BK}')
L('HM-KIT-SMALL', 'Measuring cup set', [('Material', ['Stainless steel', 'Plastic'])], 'EA', '7323', f'{KITCHEN}, {BK}')
L('HM-KIT-SMALL', 'Measuring spoon set', [], 'EA', '8215', f'{KITCHEN}, {BK}')
L('HM-KIT-SMALL', 'Portion scoop (ice-cream / rice)', [('Size', ['#8 (120 ml)', '#16 (60 ml)', '#24 (40 ml)', '#40 (24 ml)'])], 'EA', '8215', ALL)
L('HM-KIT-SMALL', 'Food thermometer', [('Type', ['Probe (digital)', 'Infrared', 'Fridge / freezer'])], 'EA', '9025', ALL)
L('HM-KIT-SMALL', 'Kitchen timer', [], 'EA', '9106', KITCHEN)
L('HM-KIT-SMALL', 'Kitchen weighing scale', [('Capacity', ['5 kg', '10 kg', '30 kg', '100 kg (platform)'])], 'EA', '8423', f'{KITCHEN}, {BK}')
L('HM-KIT-SMALL', 'Grater (box / flat)', [('Type', ['Box', 'Flat', 'Zester'])], 'EA', '8205', KITCHEN)
L('HM-KIT-SMALL', 'Vegetable peeler', [], 'EA', '8215', KITCHEN)
L('HM-KIT-SMALL', 'Kitchen scissors', [], 'EA', '8213', KITCHEN)
L('HM-KIT-SMALL', 'Piping bag', [('Type', ['Disposable (roll of 100)', 'Reusable'])], 'EA', '3926', f'{BK}, {CF}')
L('HM-KIT-SMALL', 'Piping nozzle set', [], 'EA', '7323', f'{BK}, {CF}')
L('HM-KIT-SMALL', 'Sauce squeeze bottle', [('Capacity', ['250 ml', '500 ml', '750 ml']), ('Colour', ['Clear', 'Red', 'Yellow'])], 'EA', '3923', ALL)
L('HM-KIT-SMALL', 'Oil dispenser bottle', [('Capacity', ['500 ml', '1 L'])], 'EA', '7013', KITCHEN)
L('HM-KIT-SMALL', 'Spice container set', [('Pieces', ['6', '9', '12'])], 'EA', '7323', KITCHEN)
L('HM-KIT-SMALL', 'Masala dabba (spice box)', [], 'EA', '7323', KITCHEN)
L('HM-KIT-SMALL', 'Gas lighter (kitchen)', [], 'EA', '9613', KITCHEN)
L('HM-KIT-SMALL', 'Chapati / roti press', [], 'EA', '7323', KITCHEN)
L('HM-KIT-SMALL', 'Pizza cutter wheel', [], 'EA', '8211', f'{RE}, {CK}')
L('HM-KIT-SMALL', 'Pizza peel', [('Material', ['Aluminium', 'Wood'])], 'EA', '7615', f'{RE}, {CK}')
L('HM-KIT-KNIFE', 'Chef knife', [('Blade', ['6 inch', '8 inch', '10 inch'])], 'EA', '8211', KITCHEN)
L('HM-KIT-KNIFE', 'Kitchen knife', [('Type', ['Paring', 'Utility', 'Bread (serrated)', 'Boning', 'Cleaver'])], 'EA', '8211', KITCHEN)
L('HM-KIT-KNIFE', 'Knife sharpener', [('Type', ['Honing steel', 'Whetstone', 'Pull-through'])], 'EA', '8214', KITCHEN)
L('HM-KIT-KNIFE', 'Knife set with roll bag', [], 'EA', '8211', KITCHEN)
L('HM-KIT-KNIFE', 'Chopping board (HDPE)', [('Colour', ['Red (raw meat)', 'Blue (fish)', 'Green (vegetables)', 'Yellow (poultry)', 'White (dairy / bakery)', 'Brown (cooked)']),
                                             ('Size', ['45 x 30 cm', '60 x 40 cm'])], 'EA', '3924', KITCHEN, 'Colour-coded to avoid cross-contamination.')
L('HM-KIT-KNIFE', 'Chopping board rack', [], 'EA', '7323', KITCHEN)
L('HM-KIT-STORE', 'Food storage container with lid', [('Capacity', ['2 L', '5 L', '10 L', '20 L']), ('Material', ['Polycarbonate (clear)', 'Polypropylene'])], 'EA', '3924', ALL)
L('HM-KIT-STORE', 'Ingredient bin with lid', [('Capacity', ['40 L', '80 L', '120 L'])], 'EA', '3924', f'{KITCHEN}, {BK}')
L('HM-KIT-STORE', 'Dough proofing box', [], 'EA', '3924', f'{BK}, {RE}')
L('HM-KIT-STORE', 'Plastic crate (vegetables)', [('Size', ['Small', 'Large'])], 'EA', '3923', KITCHEN)
L('HM-KIT-STORE', 'Airtight dry-goods container', [('Capacity', ['1 L', '2.5 L', '5 L'])], 'EA', '3924', ALL)

# ---------------------------------------------------------------- Cookware & bakeware
L('HM-CKW-POT', 'Stock pot with lid', [('Capacity', ['10 L', '20 L', '32 L', '50 L', '100 L']), ('Material', ['Stainless steel', 'Aluminium'])], 'EA', '7323', KITCHEN)
L('HM-CKW-POT', 'Sauce pan', [('Capacity', ['1.5 L', '3 L', '5 L']), ('Material', ['Stainless steel (induction)', 'Aluminium'])], 'EA', '7323', KITCHEN)
L('HM-CKW-POT', 'Frying pan', [('Diameter', ['24 cm', '28 cm', '32 cm']), ('Coating', ['Non-stick', 'Stainless steel', 'Cast iron'])], 'EA', '7323', KITCHEN)
L('HM-CKW-POT', 'Kadai (deep wok)', [('Diameter', ['30 cm', '40 cm', '50 cm', '60 cm']), ('Material', ['Iron', 'Aluminium', 'Tri-ply stainless steel'])], 'EA', '7323', KITCHEN)
L('HM-CKW-POT', 'Chinese wok', [('Diameter', ['14 inch', '16 inch', '18 inch'])], 'EA', '7323', KITCHEN, 'Carbon steel, for high-pressure wok burners.')
L('HM-CKW-POT', 'Tawa (flat griddle pan)', [('Diameter', ['30 cm', '40 cm', '60 cm']), ('Material', ['Iron', 'Non-stick'])], 'EA', '7323', KITCHEN)
L('HM-CKW-POT', 'Handi / biryani deg', [('Capacity', ['5 L', '10 L', '20 L', '40 L']), ('Material', ['Aluminium', 'Copper-bottom'])], 'EA', '7615', KITCHEN)
L('HM-CKW-POT', 'Pressure cooker (commercial)', [('Capacity', ['10 L', '20 L', '35 L'])], 'EA', '7615', KITCHEN)
L('HM-CKW-POT', 'Idli steamer (commercial)', [('Plates', ['4 plates', '6 plates', '8 plates'])], 'EA', '7323', f'{RE}, {CK}, {HO}')
L('HM-CKW-POT', 'Cookware set', [('Pieces', ['5', '10'])], 'EA', '7323', f'{HO}, {RE}')
L('HM-CKW-GN', 'Gastronorm pan (stainless steel)', [('Size', ['1/1', '1/2', '1/3', '1/4', '1/6', '1/9']), ('Depth', ['65 mm', '100 mm', '150 mm'])], 'EA', '7323', f'{HO}, {RE}, {CT}',
  'Fits bain-maries, salad counters and combi ovens.')
L('HM-CKW-GN', 'Gastronorm pan lid', [('Size', ['1/1', '1/2', '1/3', '1/4', '1/6']), ('Type', ['Plain', 'With ladle notch'])], 'EA', '7323', f'{HO}, {RE}, {CT}')
L('HM-CKW-GN', 'Perforated gastronorm pan', [('Size', ['1/1', '1/2']), ('Depth', ['40 mm', '65 mm'])], 'EA', '7323', f'{HO}, {RE}')
L('HM-CKW-BAKE', 'Sheet / bun pan (aluminium)', [('Size', ['Quarter', 'Half', 'Full'])], 'EA', '7615', f'{BK}, {HO}, {RE}')
L('HM-CKW-BAKE', 'Cake tin', [('Shape', ['Round', 'Square']), ('Size', ['6 inch', '8 inch', '10 inch', '12 inch'])], 'EA', '7615', f'{BK}, {CF}, {HO}')
L('HM-CKW-BAKE', 'Muffin / cupcake tray', [('Cups', ['6', '12', '24'])], 'EA', '7323', f'{BK}, {CF}')
L('HM-CKW-BAKE', 'Bread loaf tin', [('Size', ['400 g', '800 g'])], 'EA', '7323', BK)
L('HM-CKW-BAKE', 'Pizza pan', [('Diameter', ['9 inch', '12 inch', '14 inch']), ('Type', ['Solid', 'Perforated'])], 'EA', '7615', f'{RE}, {CK}')
L('HM-CKW-BAKE', 'Cooling rack', [('Size', ['Half sheet', 'Full sheet'])], 'EA', '7323', f'{BK}, {HO}')
L('HM-CKW-BAKE', 'Silicone baking mould', [('Shape', ['Muffin', 'Savarin', 'Half sphere', 'Mini loaf'])], 'EA', '3924', f'{BK}, {CF}')
L('HM-CKW-BAKE', 'Rolling pin', [('Material', ['Wood', 'Stainless steel'])], 'EA', '4419', f'{BK}, {RE}')
L('HM-CKW-BAKE', 'Bench / dough scraper', [], 'EA', '8215', BK)
L('HM-CKW-BAKE', 'Cake turntable', [], 'EA', '7323', f'{BK}, {CF}')

# ---------------------------------------------------------------- Kitchen equipment
L('HM-EQP-COOK', 'Commercial gas range', [('Burners', ['1', '2', '3', '4', '6']), ('Type', ['Indian (high pressure)', 'Continental', 'With oven'])], 'EA', '7321', KITCHEN)
L('HM-EQP-COOK', 'Chinese wok range', [('Burners', ['1', '2', '3'])], 'EA', '7321', f'{RE}, {CK}', 'High-pressure burners with water tap and drain.')
L('HM-EQP-COOK', 'Induction cooktop (commercial)', [('Power', ['3.5 kW', '5 kW', '8 kW']), ('Type', ['Flat', 'Wok'])], 'EA', '8516', KITCHEN)
L('HM-EQP-COOK', 'Deep fat fryer', [('Fuel', ['Electric', 'Gas']), ('Tank', ['Single 8 L', 'Double 8 + 8 L', 'Floor-standing 25 L'])], 'EA', '8419', KITCHEN)
L('HM-EQP-COOK', 'Pressure fryer', [('Fuel', ['Electric', 'Gas'])], 'EA', '8419', f'{RE}, {CK}')
L('HM-EQP-COOK', 'Griddle plate', [('Fuel', ['Electric', 'Gas']), ('Width', ['60 cm', '90 cm', '120 cm'])], 'EA', '8419', KITCHEN)
L('HM-EQP-COOK', 'Char-grill / barbecue grill', [('Fuel', ['Gas', 'Charcoal', 'Electric']), ('Width', ['60 cm', '90 cm'])], 'EA', '8419', f'{RE}, {HO}')
L('HM-EQP-COOK', 'Salamander', [('Fuel', ['Electric', 'Gas']), ('Type', ['Fixed', 'Lift-up'])], 'EA', '8419', f'{RE}, {HO}')
L('HM-EQP-COOK', 'Tandoor', [('Fuel', ['Charcoal', 'Gas', 'Electric']), ('Size', ['Small (24 inch)', 'Medium (30 inch)', 'Large (36 inch)'])], 'EA', '8417', f'{RE}, {CK}, {HO}')
L('HM-EQP-COOK', 'Tilting bratt pan', [('Capacity', ['80 L', '120 L'])], 'EA', '8419', f'{HO}, {CT}')
L('HM-EQP-COOK', 'Boiling pan / bulk cooker', [('Capacity', ['50 L', '100 L', '150 L']), ('Fuel', ['Gas', 'Steam', 'Electric'])], 'EA', '8419', f'{HO}, {CT}')
L('HM-EQP-COOK', 'Commercial rice cooker / steamer', [('Capacity', ['10 kg', '25 kg', '50 kg']), ('Fuel', ['Electric', 'Gas', 'Steam'])], 'EA', '8419', f'{HO}, {CT}, {RE}')
L('HM-EQP-COOK', 'Dosa plate (tawa range)', [('Width', ['3 ft', '4 ft', '5 ft'])], 'EA', '8419', f'{RE}, {HO}')
L('HM-EQP-COOK', 'Pasta cooker', [('Fuel', ['Electric', 'Gas'])], 'EA', '8419', f'{RE}, {HO}')
L('HM-EQP-OVEN', 'Combi oven', [('Trays', ['6 x GN 1/1', '10 x GN 1/1', '20 x GN 1/1']), ('Power', ['Electric', 'Gas'])], 'EA', '8419', f'{HO}, {RE}, {CT}')
L('HM-EQP-OVEN', 'Convection oven', [('Trays', ['4 trays', '6 trays', '10 trays']), ('Steam', ['Without steam', 'With steam'])], 'EA', '8514', f'{BK}, {HO}, {CF}')
L('HM-EQP-OVEN', 'Deck oven', [('Decks', ['1 deck', '2 decks', '3 decks']), ('Trays per deck', ['1 tray', '2 trays', '3 trays']), ('Fuel', ['Electric', 'Gas'])], 'EA', '8417', f'{BK}, {HO}')
L('HM-EQP-OVEN', 'Pizza oven', [('Type', ['Electric deck', 'Gas deck', 'Conveyor', 'Wood-fired'])], 'EA', '8417', f'{RE}, {CK}')
L('HM-EQP-OVEN', 'Commercial microwave oven', [('Power', ['1000 W', '1800 W', '3000 W'])], 'EA', '8516', ALL)
L('HM-EQP-OVEN', 'High-speed / rapid-cook oven', [], 'EA', '8516', f'{CF}, {CK}')
L('HM-EQP-OVEN', 'Rotisserie oven', [('Spits', ['4', '6', '8'])], 'EA', '8419', f'{RE}, {CK}')
L('HM-EQP-OVEN', 'Shawarma machine', [('Burners', ['2', '3', '4']), ('Fuel', ['Gas', 'Electric'])], 'EA', '8419', f'{RE}, {CK}')
L('HM-EQP-PREP', 'Wet grinder (commercial)', [('Capacity', ['5 L', '10 L', '15 L', '20 L']), ('Type', ['Tilting', 'Table-top'])], 'EA', '8509', f'{RE}, {HO}, {CK}', 'For idli and dosa batter.')
L('HM-EQP-PREP', 'Mixer grinder (commercial)', [('Jar', ['3 L', '5 L', '10 L'])], 'EA', '8509', KITCHEN)
L('HM-EQP-PREP', 'Pulveriser / masala grinder', [('Motor', ['2 HP', '3 HP', '5 HP'])], 'EA', '8437', f'{RE}, {CT}')
L('HM-EQP-PREP', 'Planetary mixer', [('Capacity', ['5 L', '10 L', '20 L', '40 L', '60 L'])], 'EA', '8438', f'{BK}, {HO}, {RE}')
L('HM-EQP-PREP', 'Vegetable cutting machine', [('Type', ['Table-top', 'Floor-standing'])], 'EA', '8438', KITCHEN)
L('HM-EQP-PREP', 'Potato peeler', [('Capacity', ['5 kg per batch', '10 kg per batch', '20 kg per batch'])], 'EA', '8438', KITCHEN)
L('HM-EQP-PREP', 'Onion peeler', [], 'EA', '8438', f'{CT}, {HO}')
L('HM-EQP-PREP', 'Meat mincer', [('Size', ['#12', '#22', '#32'])], 'EA', '8438', f'{RE}, {HO}, {CK}')
L('HM-EQP-PREP', 'Meat slicer', [('Blade', ['250 mm', '300 mm', '350 mm'])], 'EA', '8438', f'{HO}, {RE}')
L('HM-EQP-PREP', 'Bone saw', [], 'EA', '8438', f'{HO}, {RE}')
L('HM-EQP-PREP', 'Food processor / cutter mixer', [('Bowl', ['3 L', '5 L', '8 L'])], 'EA', '8509', KITCHEN)
L('HM-EQP-PREP', 'Commercial blender', [('Jar', ['1.5 L', '2 L']), ('Type', ['Standard', 'With sound cover'])], 'EA', '8509', f'{CF}, {BR}, {HO}')
L('HM-EQP-PREP', 'Immersion / stick blender', [('Shaft', ['300 mm', '400 mm', '500 mm'])], 'EA', '8509', KITCHEN)
L('HM-EQP-PREP', 'Vacuum packing machine', [('Type', ['Table-top', 'Chamber'])], 'EA', '8422', f'{RE}, {CK}, {HO}')
L('HM-EQP-PREP', 'Sous-vide cooker', [], 'EA', '8516', f'{RE}, {HO}')
L('HM-EQP-PREP', 'Chapati / roti making machine', [('Output', ['600 per hour', '1000 per hour', '2000 per hour'])], 'EA', '8438', f'{CT}, {HO}, {CK}')
L('HM-EQP-BAKE', 'Spiral dough mixer', [('Capacity', ['20 L', '40 L', '80 L'])], 'EA', '8438', f'{BK}, {RE}')
L('HM-EQP-BAKE', 'Dough sheeter', [('Type', ['Table-top', 'Floor-standing'])], 'EA', '8438', f'{BK}, {RE}')
L('HM-EQP-BAKE', 'Dough divider / rounder', [], 'EA', '8438', BK)
L('HM-EQP-BAKE', 'Proofer', [('Trays', ['16 trays', '32 trays'])], 'EA', '8419', BK)
L('HM-EQP-BAKE', 'Bread slicer', [], 'EA', '8438', f'{BK}, {HO}')
L('HM-EQP-BAKE', 'Cake / pastry display counter', [('Type', ['Chilled', 'Ambient']), ('Length', ['3 ft', '4 ft', '5 ft', '6 ft'])], 'EA', '8418', f'{BK}, {CF}')
L('HM-EQP-SNACK', 'Sandwich / contact grill', [('Plates', ['Single', 'Double']), ('Surface', ['Ribbed', 'Flat'])], 'EA', '8516', f'{CF}, {CK}')
L('HM-EQP-SNACK', 'Pop-up toaster (commercial)', [('Slots', ['2', '4', '6'])], 'EA', '8516', f'{CF}, {HO}')
L('HM-EQP-SNACK', 'Conveyor toaster', [], 'EA', '8516', f'{HO}, {CF}')
L('HM-EQP-SNACK', 'Waffle maker', [('Type', ['Belgian', 'Bubble', 'Stick'])], 'EA', '8516', f'{CF}, {HO}')
L('HM-EQP-SNACK', 'Crêpe maker', [('Plates', ['Single', 'Double'])], 'EA', '8516', f'{CF}, {HO}')
L('HM-EQP-SNACK', 'Hot dog machine', [('Type', ['Roller', 'Steamer'])], 'EA', '8516', f'{CF}, {CK}')
L('HM-EQP-SNACK', 'Popcorn machine', [('Kettle', ['4 oz', '8 oz', '16 oz'])], 'EA', '8419', f'{CF}, {HO}')
L('HM-EQP-SNACK', 'Chocolate fountain', [('Tiers', ['3', '5'])], 'EA', '8419', f'{HO}, {CT}')
L('HM-EQP-SNACK', 'Cotton candy machine', [], 'EA', '8438', f'{HO}, {CT}')
L('HM-EQP-HOLD', 'Bain-marie (hot food counter)', [('Size', ['3 x GN 1/1', '4 x GN 1/1', '6 x GN 1/1']), ('Type', ['Dry heat', 'Wet (water bath)'])], 'EA', '8419', f'{HO}, {RE}, {CT}')
L('HM-EQP-HOLD', 'Hot food display warmer', [('Width', ['60 cm', '90 cm', '120 cm'])], 'EA', '8419', f'{CF}, {RE}')
L('HM-EQP-HOLD', 'Heat lamp / food warmer lamp', [('Bulbs', ['1', '2', '3'])], 'EA', '8516', f'{RE}, {HO}')
L('HM-EQP-HOLD', 'Plate warmer cabinet', [], 'EA', '8419', f'{HO}, {RE}')
L('HM-EQP-HOLD', 'Insulated food carrier', [('Holds', ['1 x GN 1/1', '2 x GN 1/1', '4 x GN 1/1'])], 'EA', '3924', f'{CT}, {HO}')
L('HM-EQP-HOLD', 'Salad counter (chilled)', [('Size', ['3 x GN 1/1', '5 x GN 1/1'])], 'EA', '8418', f'{HO}, {RE}')
L('HM-EQP-WASH', 'Commercial dishwasher', [('Type', ['Under-counter', 'Hood type (pass-through)', 'Rack conveyor'])], 'EA', '8422', f'{RE}, {HO}, {CT}')
L('HM-EQP-WASH', 'Glass washer', [], 'EA', '8422', f'{BR}, {HO}')
L('HM-EQP-WASH', 'Dishwasher rack', [('Type', ['Plate', 'Glass (16 compartment)', 'Cutlery'])], 'EA', '3924', f'{RE}, {HO}')
L('HM-EQP-WASH', 'Commercial washing machine (washer-extractor)', [('Capacity', ['10 kg', '15 kg', '25 kg'])], 'EA', '8450', HO)
L('HM-EQP-WASH', 'Commercial tumble dryer', [('Capacity', ['10 kg', '15 kg', '25 kg']), ('Heating', ['Electric', 'Gas', 'Steam'])], 'EA', '8451', HO)
L('HM-EQP-WASH', 'Flatwork ironer / roller iron', [('Width', ['1.6 m', '2 m', '2.5 m'])], 'EA', '8451', HO)
L('HM-EQP-WASH', 'Steam press / ironing table', [], 'EA', '8451', HO)
L('HM-EQP-FAB', 'Stainless steel work table', [('Size', ['4 x 2 ft', '5 x 2.5 ft', '6 x 2.5 ft']), ('Type', ['With undershelf', 'With undershelf and backsplash', 'Cabinet base'])],
  'EA', '9403', KITCHEN)
L('HM-EQP-FAB', 'Stainless steel sink', [('Bowls', ['1', '2', '3']), ('Drainboard', ['Without', 'One side', 'Both sides'])], 'EA', '7324', KITCHEN)
L('HM-EQP-FAB', 'Hand wash sink (knee / foot operated)', [], 'EA', '7324', KITCHEN)
L('HM-EQP-FAB', 'Kitchen exhaust hood', [('Length', ['6 ft', '8 ft', '10 ft', '12 ft']), ('Type', ['Wall', 'Island'])], 'EA', '8414', KITCHEN)
L('HM-EQP-FAB', 'Pot rack / pot shelf', [], 'EA', '9403', KITCHEN)
L('HM-EQP-FAB', 'Pass-through / pickup counter', [('Type', ['Plain', 'Heated'])], 'EA', '9403', f'{RE}, {HO}')
L('HM-EQP-FAB', 'Grease trap', [('Capacity', ['50 L', '100 L', '200 L'])], 'EA', '7310', KITCHEN)

# ---------------------------------------------------------------- Refrigeration & ice
L('HM-REF-COLD', 'Reach-in refrigerator', [('Doors', ['1 door', '2 doors', '4 doors']), ('Door', ['Solid', 'Glass'])], 'EA', '8418', ALL)
L('HM-REF-COLD', 'Reach-in freezer', [('Doors', ['1 door', '2 doors', '4 doors'])], 'EA', '8418', ALL)
L('HM-REF-COLD', 'Under-counter refrigerator / freezer', [('Length', ['3 ft', '4 ft', '5 ft', '6 ft']), ('Mode', ['Chiller', 'Freezer', 'Dual temperature'])], 'EA', '8418', KITCHEN)
L('HM-REF-COLD', 'Refrigerated prep table (pizza / sandwich)', [('Length', ['3 ft', '4 ft', '5 ft', '6 ft'])], 'EA', '8418', f'{RE}, {CK}, {CF}')
L('HM-REF-COLD', 'Deep freezer (chest)', [('Capacity', ['200 L', '300 L', '400 L', '500 L']), ('Lid', ['Hard top', 'Glass top'])], 'EA', '8418', ALL)
L('HM-REF-COLD', 'Blast chiller / shock freezer', [('Trays', ['3 trays', '5 trays', '10 trays'])], 'EA', '8418', f'{HO}, {CT}, {BK}')
L('HM-REF-COLD', 'Walk-in cold room', [('Size', ['6 x 6 ft', '8 x 8 ft', '10 x 10 ft']), ('Mode', ['Chiller', 'Freezer'])], 'EA', '8418', f'{HO}, {CT}, {CK}')
L('HM-REF-COLD', 'Refrigerator (large / fridge-freezer)', [('Capacity', ['350 L', '500 L', '650 L'])], 'EA', '8418', f'{HO}, {CF}')
L('HM-REF-DISP', 'Visi cooler (beverage display)', [('Doors', ['1 door', '2 doors', '3 doors'])], 'EA', '8418', f'{CF}, {RE}, {BR}')
L('HM-REF-DISP', 'Back bar bottle cooler', [('Doors', ['1 door', '2 doors', '3 doors'])], 'EA', '8418', f'{BR}, {HO}')
L('HM-REF-DISP', 'Ice-cream display freezer (dipping cabinet)', [('Pans', ['8 pans', '12 pans', '16 pans'])], 'EA', '8418', f'{CF}, {BK}')
L('HM-REF-DISP', 'Wine cooler', [('Bottles', ['24', '48', '120'])], 'EA', '8418', f'{BR}, {HO}, {RE}')
L('HM-REF-DISP', 'Mini bar refrigerator (guestroom)', [('Capacity', ['30 L', '40 L', '60 L']), ('Type', ['Absorption (silent)', 'Compressor'])], 'EA', '8418', HO)
L('HM-REF-DISP', 'Sushi / seafood display showcase', [('Length', ['4 ft', '6 ft'])], 'EA', '8418', f'{RE}, {HO}')
L('HM-REF-ICE', 'Ice cube machine', [('Output', ['30 kg per day', '50 kg per day', '100 kg per day', '200 kg per day']), ('Type', ['Under-counter', 'Modular with bin'])],
  'EA', '8418', f'{BR}, {HO}, {RE}, {CF}')
L('HM-REF-ICE', 'Flake ice machine', [('Output', ['100 kg per day', '200 kg per day', '500 kg per day'])], 'EA', '8418', f'{HO}, {RE}')
L('HM-REF-ICE', 'Ice crusher', [], 'EA', '8509', f'{BR}, {CF}')

# ---------------------------------------------------------------- Coffee, bar & beverage equipment
L('HM-BEV-COFFEE', 'Espresso coffee machine', [('Groups', ['1 group', '2 group', '3 group']), ('Dosing', ['Semi-automatic', 'Volumetric'])], 'EA', '8419', f'{CF}, {HO}, {RE}')
L('HM-BEV-COFFEE', 'Bean-to-cup coffee machine', [('Output', ['Up to 100 cups a day', 'Up to 250 cups a day'])], 'EA', '8419', f'{HO}, {CF}')
L('HM-BEV-COFFEE', 'Coffee grinder', [('Type', ['On-demand', 'With doser'])], 'EA', '8509', CF)
L('HM-BEV-COFFEE', 'Filter coffee decoction maker (South Indian)', [('Capacity', ['2 L', '5 L', '10 L'])], 'EA', '8419', f'{RE}, {HO}, {CF}')
L('HM-BEV-COFFEE', 'Tea / coffee vending machine', [('Options', ['2 options', '4 options'])], 'EA', '8476', f'{HO}, {CF}')
L('HM-BEV-COFFEE', 'Tea / coffee urn (boiler)', [('Capacity', ['10 L', '20 L', '30 L'])], 'EA', '8516', f'{HO}, {CT}, {CF}')
L('HM-BEV-COFFEE', 'Hot water boiler / dispenser', [('Capacity', ['10 L', '20 L', '40 L'])], 'EA', '8516', f'{CF}, {HO}')
L('HM-BEV-COFFEE', 'Milk frother / steamer', [], 'EA', '8516', CF)
L('HM-BEV-COFFEE', 'Coffee tamper and knock box set', [], 'EA', '8215', CF)
L('HM-BEV-COFFEE', 'Milk pitcher (stainless steel)', [('Capacity', ['350 ml', '600 ml', '1 L'])], 'EA', '7323', CF)
L('HM-BEV-COFFEE', 'In-room coffee machine', [('Type', ['Capsule / pod', 'Drip'])], 'EA', '8516', HO)
L('HM-BEV-DRINK', 'Commercial juicer', [('Type', ['Citrus (automatic)', 'Centrifugal', 'Cold press']) ], 'EA', '8509', f'{CF}, {HO}')
L('HM-BEV-DRINK', 'Sugarcane juice machine', [], 'EA', '8435', CF)
L('HM-BEV-DRINK', 'Slush / granita machine', [('Bowls', ['1 x 12 L', '2 x 12 L', '3 x 12 L'])], 'EA', '8418', f'{CF}, {HO}')
L('HM-BEV-DRINK', 'Soft-serve ice-cream machine', [('Type', ['Table-top', 'Floor-standing'])], 'EA', '8418', f'{CF}, {BK}')
L('HM-BEV-DRINK', 'Soda / post-mix dispenser', [('Valves', ['4', '6', '8'])], 'EA', '8418', f'{RE}, {BR}, {CF}')
L('HM-BEV-DRINK', 'Beer dispenser / tower', [('Taps', ['1', '2', '3'])], 'EA', '8418', BR)
L('HM-BEV-DRINK', 'Beverage dispenser (juice jar)', [('Capacity', ['5 L', '8 L']), ('Jars', ['1', '2', '3'])], 'EA', '7013', f'{HO}, {CT}')
L('HM-BEV-DRINK', 'Water dispenser (hot and cold)', [('Type', ['Bottle top', 'Bottom load', 'Point-of-use (purifier)'])], 'EA', '8418', ALL)
L('HM-BEV-DRINK', 'Water purifier (commercial RO)', [('Output', ['25 L per hour', '50 L per hour', '100 L per hour'])], 'EA', '8421', ALL)

# ---------------------------------------------------------------- Cleaning & hygiene
L('HM-CLN-CHEM', 'Dishwash liquid', [('Size', ['1 L', '5 L', '20 L'])], 'EA', '3402', ALL)
L('HM-CLN-CHEM', 'Dishwash bar', [('Size', ['200 g', '500 g'])], 'PACK', '3401', ALL, 'Pack of 10.')
L('HM-CLN-CHEM', 'Dishwasher detergent (machine)', [('Size', ['5 L', '20 L'])], 'EA', '3402', f'{RE}, {HO}')
L('HM-CLN-CHEM', 'Rinse aid (machine)', [('Size', ['5 L', '20 L'])], 'EA', '3402', f'{RE}, {HO}')
L('HM-CLN-CHEM', 'Floor cleaner', [('Size', ['1 L', '5 L', '20 L'])], 'EA', '3402', ALL)
L('HM-CLN-CHEM', 'Surface sanitiser (food-contact safe)', [('Size', ['1 L', '5 L'])], 'EA', '3808', ALL)
L('HM-CLN-CHEM', 'Hand wash liquid', [('Size', ['500 ml (pump)', '5 L refill'])], 'EA', '3401', ALL)
L('HM-CLN-CHEM', 'Hand sanitiser', [('Size', ['500 ml (pump)', '5 L refill'])], 'EA', '3808', ALL)
L('HM-CLN-CHEM', 'Glass cleaner', [('Size', ['500 ml (spray)', '5 L'])], 'EA', '3405', ALL)
L('HM-CLN-CHEM', 'Kitchen degreaser', [('Size', ['1 L', '5 L'])], 'EA', '3402', KITCHEN)
L('HM-CLN-CHEM', 'Toilet cleaner', [('Size', ['1 L', '5 L'])], 'EA', '3402', ALL)
L('HM-CLN-CHEM', 'Phenyl / disinfectant', [('Size', ['1 L', '5 L'])], 'EA', '3808', ALL)
L('HM-CLN-CHEM', 'Bleach (sodium hypochlorite)', [('Size', ['1 L', '5 L'])], 'EA', '2828', ALL)
L('HM-CLN-CHEM', 'Oven and grill cleaner', [('Size', ['1 L', '5 L'])], 'EA', '3402', KITCHEN)
L('HM-CLN-CHEM', 'Fruit and vegetable wash', [('Size', ['1 L', '5 L'])], 'EA', '3402', KITCHEN)
L('HM-CLN-CHEM', 'Laundry detergent (commercial)', [('Form', ['Powder 25 kg', 'Liquid 20 L'])], 'EA', '3402', HO)
L('HM-CLN-CHEM', 'Laundry soap bar', [], 'PACK', '3401', HO, 'Pack of 25.')
L('HM-CLN-CHEM', 'Fabric softener', [('Size', ['5 L', '20 L'])], 'EA', '3809', HO)
L('HM-CLN-TOOL', 'Scrub pad', [('Type', ['Green scrub', 'Steel scrubber', 'Sponge scrub'])], 'PACK', '6805', ALL, 'Pack of 10.')
L('HM-CLN-TOOL', 'Microfibre cloth', [('Colour', ['Blue', 'Green', 'Yellow', 'Red'])], 'PACK', '6307', ALL, 'Pack of 10. Colour-code by area.')
L('HM-CLN-TOOL', 'Kitchen duster cloth', [], 'PACK', '6307', ALL, 'Pack of 12.')
L('HM-CLN-TOOL', 'Floor mop', [('Type', ['Flat mop', 'Wet mop with bucket and wringer', 'Mop refill'])], 'EA', '9603', ALL)
L('HM-CLN-TOOL', 'Floor wiper (squeegee)', [('Width', ['18 inch', '24 inch'])], 'EA', '9603', ALL)
L('HM-CLN-TOOL', 'Broom', [('Type', ['Soft (grass)', 'Hard (coconut)', 'Push broom'])], 'EA', '9603', ALL)
L('HM-CLN-TOOL', 'Toilet brush with holder', [], 'EA', '9603', ALL)
L('HM-CLN-TOOL', 'Dustpan with brush', [], 'EA', '9603', ALL)
L('HM-CLN-TOOL', 'Dustbin', [('Capacity', ['10 L', '20 L', '30 L', '60 L', '120 L (wheeled)']), ('Type', ['Swing lid', 'Pedal'])], 'EA', '3924', ALL)
L('HM-CLN-TOOL', 'Wet floor caution sign', [], 'EA', '3926', ALL)
L('HM-CLN-TOOL', 'Window cleaning kit', [], 'EA', '9603', f'{HO}, {RE}')
L('HM-CLN-WASH', 'Air freshener', [('Type', ['Spray', 'Automatic dispenser refill', 'Gel'])], 'EA', '3307', ALL)
L('HM-CLN-WASH', 'Urinal cubes', [], 'PACK', '3307', ALL, 'Pack of 1 kg.')
L('HM-CLN-WASH', 'Dispenser (wall-mounted)', [('Type', ['Hand towel', 'Toilet roll (jumbo)', 'Liquid soap', 'Touchless sanitiser'])], 'EA', '3924', ALL)
L('HM-CLN-WASH', 'Sanitary bin with lid', [('Type', ['Pedal', 'Touchless'])], 'EA', '3924', ALL)
L('HM-CLN-WASH', 'Hand dryer', [('Type', ['Warm air', 'High-speed jet'])], 'EA', '8516', f'{HO}, {RE}')
L('HM-CLN-MACH', 'Commercial vacuum cleaner', [('Type', ['Dry', 'Wet and dry', 'Backpack', 'Handheld'])], 'EA', '8508', f'{HO}, {RE}')
L('HM-CLN-MACH', 'Floor scrubber dryer', [('Type', ['Walk-behind', 'Ride-on', 'Robotic'])], 'EA', '8479', f'{HO}, {RE}')
L('HM-CLN-MACH', 'Floor polisher / buffer', [('Disc', ['17 inch', '20 inch'])], 'EA', '8479', HO)
L('HM-CLN-MACH', 'Carpet extractor', [], 'EA', '8508', HO)
L('HM-CLN-MACH', 'High-pressure washer', [], 'EA', '8424', f'{HO}, {RE}')

# ---------------------------------------------------------------- Condiments
L('HM-CND', 'Sauce sachet', [('Flavour', ['Tomato ketchup', 'Chilli sauce', 'Mayonnaise', 'Mustard', 'Mint chutney']), ('Pack', ['100 sachets', '1000 sachets (carton)'])],
  'PACK', '2103', f'{CK}, {RE}, {CF}, {HO}')
L('HM-CND', 'Sugar sachet', [('Type', ['White 5 g', 'Brown 5 g', 'Sugar-free']), ('Pack', ['100 sachets', '1000 sachets (carton)'])], 'PACK', '1701', f'{CF}, {HO}, {RE}')
L('HM-CND', 'Seasoning sachet', [('Flavour', ['Salt 1 g', 'Pepper 0.5 g', 'Oregano', 'Chilli flakes'])], 'PACK', '0910', f'{CK}, {RE}, {CF}', 'Pack of 100.')
L('HM-CND', 'Portion pack', [('Item', ['Butter 10 g', 'Jam 15 g', 'Honey 15 g', 'Coffee creamer'])], 'PACK', '', f'{HO}, {CF}', 'Pack of 100.')
L('HM-CND', 'Tea bags (individually wrapped)', [('Type', ['Black tea', 'Green tea', 'Masala chai', 'Herbal'])], 'PACK', '0902', f'{HO}, {CF}', 'Pack of 100.')

# ---------------------------------------------------------------- Tableware & glassware
L('HM-TBL-GLASS', 'Water tumbler', [('Capacity', ['200 ml', '300 ml', '350 ml'])], 'PACK', '7013', f'{RE}, {HO}, {CF}', 'Pack of 6.')
L('HM-TBL-GLASS', 'Highball / Collins glass', [('Capacity', ['300 ml', '350 ml', '420 ml'])], 'PACK', '7013', f'{BR}, {HO}', 'Pack of 6.')
L('HM-TBL-GLASS', 'Juice glass', [('Capacity', ['200 ml', '250 ml'])], 'PACK', '7013', f'{HO}, {CF}', 'Pack of 6.')
L('HM-TBL-GLASS', 'Beer glass', [('Type', ['Mug 400 ml', 'Pilsner 350 ml', 'Pint 500 ml'])], 'PACK', '7013', f'{BR}, {RE}', 'Pack of 6.')
L('HM-TBL-GLASS', 'Wine glass', [('Type', ['Red wine', 'White wine', 'Champagne flute'])], 'PACK', '7013', f'{BR}, {HO}, {RE}', 'Pack of 6.')
L('HM-TBL-GLASS', 'Whisky / rocks glass', [('Capacity', ['250 ml', '300 ml'])], 'PACK', '7013', f'{BR}, {HO}', 'Pack of 6.')
L('HM-TBL-GLASS', 'Shot glass', [('Capacity', ['30 ml', '60 ml'])], 'PACK', '7013', BR, 'Pack of 12.')
L('HM-TBL-GLASS', 'Cocktail glass', [('Type', ['Martini', 'Margarita', 'Coupe', 'Hurricane'])], 'PACK', '7013', BR, 'Pack of 6.')
L('HM-TBL-GLASS', 'Mason jar glass with handle', [('Capacity', ['350 ml', '500 ml'])], 'PACK', '7013', f'{CF}, {RE}', 'Pack of 6.')
L('HM-TBL-GLASS', 'Glass water jug / carafe', [('Capacity', ['1 L', '1.5 L'])], 'EA', '7013', f'{RE}, {HO}')
L('HM-TBL-GLASS', 'Glassware set (guestroom)', [('Pieces', ['2', '4', '6'])], 'EA', '7013', HO)
L('HM-TBL-CROCK', 'Dinner plate (porcelain)', [('Size', ['9 inch', '10.5 inch', '12 inch']), ('Style', ['Round rimmed', 'Coupe', 'Square'])], 'EA', '6911', f'{RE}, {HO}')
L('HM-TBL-CROCK', 'Quarter / side plate (porcelain)', [('Size', ['6 inch', '7.5 inch'])], 'EA', '6911', f'{RE}, {HO}, {CF}')
L('HM-TBL-CROCK', 'Porcelain bowl', [('Type', ['Soup bowl', 'Rice bowl', 'Dessert bowl', 'Dip bowl / ramekin', 'Pasta plate'])], 'EA', '6911', f'{RE}, {HO}')
L('HM-TBL-CROCK', 'Tea cup and saucer', [('Capacity', ['90 ml', '180 ml', '250 ml (cappuccino)'])], 'EA', '6911', f'{CF}, {HO}, {RE}')
L('HM-TBL-CROCK', 'Coffee mug', [('Capacity', ['250 ml', '350 ml'])], 'EA', '6911', f'{CF}, {HO}')
L('HM-TBL-CROCK', 'Tea set (teapot, cups and saucers)', [('Cups', ['2', '4', '6'])], 'EA', '6911', f'{HO}, {CF}')
L('HM-TBL-CROCK', 'Coffee pot / server', [('Capacity', ['1 L', '1.5 L', '2 L'])], 'EA', '7323', f'{HO}, {CT}')
L('HM-TBL-CROCK', 'Serving platter', [('Shape', ['Oval', 'Rectangular', 'Round']), ('Size', ['12 inch', '14 inch', '16 inch'])], 'EA', '6911', f'{RE}, {HO}, {CT}')
L('HM-TBL-CROCK', 'Melamine plate', [('Size', ['7 inch', '10 inch', '12 inch'])], 'EA', '3924', f'{RE}, {CT}')
L('HM-TBL-CROCK', 'Melamine bowl', [('Capacity', ['250 ml', '500 ml', '1 L'])], 'EA', '3924', f'{RE}, {CT}')
L('HM-TBL-CROCK', 'Charger plate', [('Finish', ['Gold', 'Silver', 'Black', 'Rattan'])], 'EA', '6911', f'{HO}, {CT}')
L('HM-TBL-STEEL', 'Steel cutlery', [('Item', ['Table spoon', 'Dessert spoon', 'Table fork', 'Table knife', 'Tea spoon', 'Steak knife']), ('Finish', ['Mirror', 'Matte'])],
  'PACK', '8215', f'{RE}, {HO}', 'Pack of 12.')
L('HM-TBL-STEEL', 'Steel thali plate', [('Size', ['10 inch', '12 inch', '14 inch']), ('Type', ['Plain', 'Compartment'])], 'EA', '7323', f'{RE}, {HO}')
L('HM-TBL-STEEL', 'Steel katori (small bowl)', [('Capacity', ['100 ml', '150 ml', '200 ml'])], 'PACK', '7323', f'{RE}, {HO}', 'Pack of 12.')
L('HM-TBL-STEEL', 'Steel water glass', [('Capacity', ['250 ml', '350 ml'])], 'PACK', '7323', f'{RE}, {HO}', 'Pack of 12.')
L('HM-TBL-STEEL', 'Steel serving bucket (balti)', [('Capacity', ['500 ml', '1 L', '2 L'])], 'EA', '7323', f'{RE}, {CT}')
L('HM-TBL-STEEL', 'Copper-finish serving handi', [('Capacity', ['300 ml', '500 ml', '1 L'])], 'EA', '7323', f'{RE}, {HO}')
L('HM-TBL-STEEL', 'Sizzler plate with wooden base', [('Shape', ['Round', 'Oval'])], 'EA', '7323', RE)
L('HM-TBL-STEEL', 'Serving tray (stainless steel)', [('Size', ['Small', 'Medium', 'Large'])], 'EA', '7323', ALL)
L('HM-TBL-DECOR', 'Table cloth', [('Size', ['4-seater', '6-seater', 'Banquet round']), ('Colour', ['White', 'Ivory', 'Black'])], 'EA', '6302', f'{RE}, {HO}, {CT}')
L('HM-TBL-DECOR', 'Cloth napkin', [('Colour', ['White', 'Ivory', 'Black', 'Maroon'])], 'PACK', '6302', f'{RE}, {HO}', 'Pack of 12.')
L('HM-TBL-DECOR', 'Placemat', [('Material', ['Fabric', 'Vinyl', 'Rattan', 'Paper (disposable)'])], 'PACK', '6302', f'{RE}, {HO}', 'Pack of 12.')
L('HM-TBL-DECOR', 'Table runner', [], 'EA', '6302', f'{RE}, {HO}, {CT}')
L('HM-TBL-DECOR', 'Candle holder', [('Type', ['Tea light', 'Pillar', 'Hurricane'])], 'EA', '7013', f'{RE}, {HO}')
L('HM-TBL-DECOR', 'Bud vase', [], 'EA', '7013', f'{RE}, {HO}')

# ---------------------------------------------------------------- Bar supplies
L('HM-BAR', 'Cocktail shaker', [('Type', ['Boston', 'Cobbler (3-piece)'])], 'EA', '7323', f'{BR}, {RE}, {HO}')
L('HM-BAR', 'Bar jigger', [('Measure', ['30 / 60 ml', '25 / 50 ml'])], 'EA', '7323', BR)
L('HM-BAR', 'Bar tool', [('Item', ['Bar spoon', 'Hawthorne strainer', 'Fine strainer', 'Muddler', 'Ice tongs', 'Ice scoop', 'Bottle opener', "Waiter's friend wine opener"])],
  'EA', '8215', f'{BR}, {RE}, {HO}')
L('HM-BAR', 'Ice bucket', [('Type', ['With tongs', 'Wine bucket', 'Ice bucket set with tray'])], 'EA', '7323', f'{BR}, {HO}')
L('HM-BAR', 'Pour spout', [], 'PACK', '3923', BR, 'Pack of 12.')
L('HM-BAR', 'Bar mat', [('Size', ['Small', 'Long (service rail)'])], 'EA', '4016', BR)
L('HM-BAR', 'Coasters', [('Material', ['Paper (disposable)', 'Cork', 'Leatherette'])], 'PACK', '4823', f'{BR}, {RE}, {HO}', 'Pack of 100 (paper) or 12.')
L('HM-BAR', 'Cocktail picks (bamboo)', [], 'PACK', '4421', BR, 'Pack of 100.')
L('HM-BAR', 'Bar towel', [], 'PACK', '6302', BR, 'Pack of 12.')
L('HM-BAR', 'Speed rail bottle rack', [('Length', ['24 inch', '32 inch'])], 'EA', '7323', BR)
L('HM-BAR', 'Bar / beverage cart', [], 'EA', '9403', f'{HO}, {BR}')

# ---------------------------------------------------------------- Front of house
L('HM-FOH', 'Menu card holder', [('Type', ['Acrylic table stand', 'Leatherette folder', 'Room-service menu holder'])], 'EA', '3926', f'{RE}, {CF}, {HO}')
L('HM-FOH', 'Table number stand', [], 'PACK', '3926', f'{RE}, {CF}', 'Pack of 10.')
L('HM-FOH', 'Bill folder', [], 'EA', '4202', f'{RE}, {CF}, {HO}')
L('HM-FOH', 'Table tent card stand', [], 'PACK', '3926', f'{RE}, {CF}', 'Pack of 10.')
L('HM-FOH', 'Napkin holder', [], 'EA', '7323', f'{RE}, {CF}')
L('HM-FOH', 'Toothpick holder', [], 'EA', '7323', RE)
L('HM-FOH', 'Salt and pepper shaker set', [('Material', ['Glass', 'Stainless steel', 'Wood'])], 'EA', '7013', f'{RE}, {HO}')
L('HM-FOH', 'Sugar dispenser', [], 'EA', '7013', f'{CF}, {RE}')
L('HM-FOH', 'Condiment caddy', [], 'EA', '3924', f'{RE}, {CF}')
L('HM-FOH', 'Non-slip serving tray', [('Shape', ['Round 14 inch', 'Round 16 inch', 'Rectangular'])], 'EA', '3924', ALL)
L('HM-FOH', 'Waiter order pad (KOT book)', [], 'PACK', '4820', f'{RE}, {CF}', 'Pack of 10 books.')
L('HM-FOH', 'Reserved table sign', [], 'PACK', '3926', RE, 'Pack of 10.')
L('HM-FOH', 'Packaged drinking water', [('Size', ['250 ml', '500 ml', '1 L', '20 L jar'])], 'PACK', '2201', ALL, 'Case of 24 (20 L sold per jar).')
L('HM-FOH', 'Restaurant pager system', [('Pagers', ['10', '20'])], 'EA', '8531', f'{CF}, {RE}')
L('HM-FOH', 'Queue / stanchion post', [], 'EA', '7326', f'{HO}, {RE}')
L('HM-FOH', 'Menu card (printed, laminated)', [], 'EA', '4911', f'{RE}, {HO}', 'Made to order.')

# ---------------------------------------------------------------- Restaurant furniture
L('HM-FUR-SEAT', 'Restaurant dining chair', [('Material', ['Wood', 'Metal', 'Upholstered']), ('Colour', ['Natural', 'Walnut', 'Black'])], 'EA', '9401', f'{RE}, {CF}, {HO}')
L('HM-FUR-SEAT', 'Bar stool', [('Height', ['Counter 24 inch', 'Bar 30 inch']), ('Back', ['Backless', 'With back'])], 'EA', '9401', f'{BR}, {CF}, {RE}')
L('HM-FUR-SEAT', 'Banquet chair', [('Frame', ['Steel', 'Aluminium', 'Chiavari'])], 'EA', '9401', f'{HO}, {CT}')
L('HM-FUR-SEAT', 'Chair cover', [('Type', ['Banquet (with sash)', 'Spandex'])], 'EA', '6304', f'{HO}, {CT}')
L('HM-FUR-SEAT', 'Booth / sofa seating', [('Length', ['4 ft', '6 ft']), ('Type', ['Single-sided', 'Double-sided'])], 'EA', '9401', f'{RE}, {CF}')
L('HM-FUR-SEAT', 'High chair (kids)', [('Material', ['Wood', 'Plastic'])], 'EA', '9401', f'{RE}, {HO}')
L('HM-FUR-SEAT', 'Lounge sofa', [('Seats', ['1', '2', '3'])], 'EA', '9401', f'{HO}, {CF}')
L('HM-FUR-SEAT', 'Lounge / reclining chair', [('Type', ['Lounge chair', 'Recliner'])], 'EA', '9401', f'{HO}, {CF}')
L('HM-FUR-SEAT', 'Massage chair', [], 'EA', '9019', HO)
L('HM-FUR-TABLE', 'Restaurant dining table', [('Seats', ['2', '4', '6', '8']), ('Top', ['Wood', 'Granite / stone', 'Laminate'])], 'EA', '9403', f'{RE}, {CF}, {HO}')
L('HM-FUR-TABLE', 'Banquet table (foldable)', [('Shape', ['Rectangular 6 ft', 'Round 5 ft', 'Round 6 ft'])], 'EA', '9403', f'{HO}, {CT}')
L('HM-FUR-TABLE', 'Café table', [('Shape', ['Round', 'Square']), ('Height', ['Dining', 'Bar height'])], 'EA', '9403', f'{CF}, {BR}')
L('HM-FUR-TABLE', 'Table base (cast iron)', [('Type', ['Single', 'Cross'])], 'EA', '7325', f'{RE}, {CF}')
L('HM-FUR-TABLE', 'Reception / concierge desk', [], 'EA', '9403', f'{HO}, {RE}')
L('HM-FUR-TABLE', 'Display cabinet (glass)', [], 'EA', '9403', f'{HO}, {RE}, {BK}')
L('HM-FUR-TABLE', 'Room divider screen', [], 'EA', '9403', f'{HO}, {RE}')
L('HM-FUR-OUT', 'Outdoor dining set', [('Seats', ['2', '4', '6']), ('Material', ['Wicker', 'Aluminium', 'Teak'])], 'EA', '9403', f'{RE}, {HO}, {CF}')
L('HM-FUR-OUT', 'Outdoor chair', [('Type', ['Garden chair', 'Lounge chair']), ('Material', ['Wicker', 'Aluminium', 'Plastic'])], 'EA', '9401', f'{RE}, {HO}')
L('HM-FUR-OUT', 'Outdoor sofa set', [('Seats', ['3', '5'])], 'EA', '9401', HO)
L('HM-FUR-OUT', 'Outdoor coffee table', [], 'EA', '9403', HO)
L('HM-FUR-OUT', 'Patio umbrella', [('Type', ['Centre pole', 'Cantilever']), ('Size', ['2.7 m', '3 m', '3.5 m'])], 'EA', '6601', f'{RE}, {HO}, {CF}')
L('HM-FUR-OUT', 'Outdoor patio heater', [('Fuel', ['Gas', 'Electric'])], 'EA', '7321', f'{RE}, {HO}')
L('HM-FUR-OUT', 'Outdoor fire pit', [], 'EA', '7321', HO)

# ---------------------------------------------------------------- Storage & transport
L('HM-STR-RACK', 'Storage rack', [('Material', ['Stainless steel', 'Aluminium', 'Epoxy-coated wire']), ('Size', ['3 x 1.5 x 6 ft', '4 x 1.5 x 6 ft', '5 x 2 x 6 ft']), ('Shelves', ['4', '5'])],
  'EA', '9403', ALL)
L('HM-STR-RACK', 'Dunnage rack (floor stand)', [('Length', ['3 ft', '4 ft'])], 'EA', '9403', KITCHEN)
L('HM-STR-RACK', 'Wall shelf (stainless steel)', [('Length', ['3 ft', '4 ft', '5 ft'])], 'EA', '9403', KITCHEN)
L('HM-STR-RACK', 'Plate / dish rack', [], 'EA', '9403', KITCHEN)
L('HM-STR-RACK', 'Wine rack', [('Bottles', ['12', '24', '48'])], 'EA', '9403', f'{BR}, {HO}')
L('HM-STR-CART', 'Sheet pan trolley (bakery rack)', [('Trays', ['10', '15', '20'])], 'EA', '8716', f'{BK}, {HO}')
L('HM-STR-CART', 'Service trolley', [('Shelves', ['2', '3']), ('Material', ['Stainless steel', 'Polypropylene'])], 'EA', '8716', ALL)
L('HM-STR-CART', 'Bus / clearing cart with bins', [], 'EA', '8716', f'{RE}, {HO}')
L('HM-STR-CART', 'Platform trolley', [('Capacity', ['150 kg', '300 kg'])], 'EA', '8716', ALL)
L('HM-STR-CART', 'Gas cylinder trolley', [], 'EA', '8716', KITCHEN)
L('HM-STR-CART', 'Room service trolley', [('Type', ['Plain', 'With hot box'])], 'EA', '8716', HO)
L('HM-STR-CART', 'Mobile ingredient bin', [], 'EA', '3924', f'{BK}, {RE}')

# ---------------------------------------------------------------- Hotel supplies
L('HM-HTL-ROOM', 'Room fragrance diffuser', [('Type', ['Reed diffuser', 'Electric (automatic)']), ('Fragrance', ['Lavender', 'Jasmine', 'Sandalwood', 'Citrus'])], 'EA', '3307', HO)
L('HM-HTL-ROOM', 'Fragrance sachet', [], 'PACK', '3307', HO, 'Pack of 10.')
L('HM-HTL-ROOM', 'Scented candle', [('Size', ['Small', 'Large'])], 'PACK', '3406', HO, 'Pack of 10.')
L('HM-HTL-ROOM', 'Electric kettle (guestroom)', [('Capacity', ['0.8 L', '1 L', '1.2 L'])], 'EA', '8516', HO)
L('HM-HTL-ROOM', 'Tea and coffee tray set', [('Material', ['Wood', 'Leatherette', 'Melamine'])], 'EA', '4419', HO)
L('HM-HTL-ROOM', 'Thermos flask', [('Capacity', ['500 ml', '1 L'])], 'EA', '9617', HO)
L('HM-HTL-ROOM', 'Electronic room safe', [('Size', ['Laptop size', 'Compact'])], 'EA', '8303', HO)
L('HM-HTL-ROOM', 'Hair dryer', [('Type', ['Hand-held', 'Wall-mounted'])], 'EA', '8516', HO)
L('HM-HTL-ROOM', 'Steam iron', [], 'EA', '8516', HO)
L('HM-HTL-ROOM', 'Dry iron', [], 'EA', '8516', HO)
L('HM-HTL-ROOM', 'Ironing board (compact)', [], 'EA', '9403', HO)
L('HM-HTL-ROOM', 'Wall-mounted ironing board', [], 'EA', '9403', HO)
L('HM-HTL-ROOM', 'Luggage rack', [('Type', ['Foldable', 'Bench', 'Wall-mounted']), ('Finish', ['Wood', 'Chrome', 'Leather straps'])], 'EA', '9403', HO)
L('HM-HTL-ROOM', 'Luggage cover', [], 'EA', '4202', HO)
L('HM-HTL-ROOM', 'Coat hangers', [('Material', ['Wood', 'Velvet', 'Anti-theft'])], 'PACK', '4421', HO, 'Pack of 10.')
L('HM-HTL-ROOM', 'Laundry bag', [('Material', ['Cotton (reusable)', 'Non-woven', 'Plastic (disposable)'])], 'PACK', '6305', HO, 'Pack of 50.')
L('HM-HTL-ROOM', 'Laundry basket', [('Material', ['Plastic', 'Wicker'])], 'EA', '3924', HO)
L('HM-HTL-ROOM', 'Door hanger sign', [('Message', ['Do Not Disturb', 'Please make up room', 'Two-sided'])], 'PACK', '4911', HO, 'Pack of 50.')
L('HM-HTL-ROOM', 'Guest information folder', [], 'EA', '4820', HO)
L('HM-HTL-ROOM', 'Notepad and pen set', [], 'PACK', '4820', HO, 'Pack of 50.')
L('HM-HTL-ROOM', 'Guestroom calendar', [], 'EA', '4910', HO)
L('HM-HTL-ROOM', 'Guest slippers', [('Type', ['Disposable (closed toe)', 'Disposable (open toe)', 'Reusable (terry)']), ('Size', ['Standard', 'Large'])], 'PACK', '6405', HO, 'Pack of 50 pairs.')
L('HM-HTL-ROOM', 'Shoe horn', [('Material', ['Plastic', 'Metal', 'Wood'])], 'EA', '3926', HO)
L('HM-HTL-ROOM', 'Shoe shine kit', [], 'PACK', '3405', HO, 'Pack of 50.')
L('HM-HTL-HK', 'Shoe shine machine', [], 'EA', '8509', HO, 'Commercial shoe polisher for guest services.')
L('HM-HTL-ROOM', 'Sewing kit', [], 'PACK', '9605', HO, 'Pack of 100.')
L('HM-HTL-ROOM', 'Guest umbrella', [('Type', ['Compact', 'Golf (large)'])], 'EA', '6601', HO)
L('HM-HTL-ROOM', 'Water bottle holder', [], 'EA', '3924', HO)
L('HM-HTL-ROOM', 'Tissue box cover', [('Material', ['Leatherette', 'Wood', 'Acrylic'])], 'EA', '4202', HO)
L('HM-HTL-ROOM', 'Welcome basket', [], 'EA', '4602', HO, 'Made up to order.')
L('HM-HTL-ROOM', 'Mobile charging station', [], 'EA', '8504', HO)
L('HM-HTL-ROOM', 'Clock radio', [], 'EA', '8527', HO)
L('HM-HTL-ROOM', 'Desk clock', [], 'EA', '9105', HO)
L('HM-HTL-BATH', 'Shampoo', [('Size', ['30 ml (guest)', '50 ml (guest)', '300 ml', '500 ml', '5 L refill'])], 'EA', '3305', HO)
L('HM-HTL-BATH', 'Conditioner', [('Size', ['30 ml (guest)', '50 ml (guest)', '300 ml', '500 ml', '5 L refill'])], 'EA', '3305', HO)
L('HM-HTL-BATH', 'Shower gel', [('Size', ['30 ml (guest)', '50 ml (guest)', '300 ml', '500 ml', '5 L refill'])], 'EA', '3401', HO)
L('HM-HTL-BATH', 'Body lotion', [('Size', ['30 ml (guest)', '50 ml (guest)', '300 ml'])], 'EA', '3304', HO)
L('HM-HTL-BATH', 'Guest soap bar', [('Weight', ['15 g', '25 g', '40 g']), ('Type', ['Standard', 'Organic / herbal'])], 'PACK', '3401', HO, 'Pack of 100.')
L('HM-HTL-BATH', 'Dental kit (toothbrush and paste)', [], 'PACK', '9603', HO, 'Pack of 100.')
L('HM-HTL-BATH', 'Shaving kit', [], 'PACK', '8212', HO, 'Pack of 100.')
L('HM-HTL-BATH', 'Vanity kit (cotton buds, pads)', [], 'PACK', '5601', HO, 'Pack of 100.')
L('HM-HTL-BATH', 'Personal care kit', [('Contents', ['Basic (dental, comb, soap)', 'Full (dental, shaving, vanity, sewing)'])], 'PACK', '', HO, 'Pack of 50.')
L('HM-HTL-BATH', 'Shower cap', [], 'PACK', '3926', HO, 'Pack of 100.')
L('HM-HTL-BATH', 'Comb', [], 'PACK', '9615', HO, 'Pack of 100.')
L('HM-HTL-BATH', 'Bath salts', [('Fragrance', ['Lavender', 'Eucalyptus', 'Rose'])], 'PACK', '3307', HO, 'Pack of 24 sachets.')
L('HM-HTL-BATH', 'Hand wash bulk refill', [('Size', ['5 L', '20 L'])], 'EA', '3401', HO)
L('HM-HTL-BFIX', 'Wall-mounted amenity dispenser', [('Chambers', ['1', '2', '3'])], 'EA', '3924', HO, 'For shampoo, conditioner and shower gel.')
L('HM-HTL-BFIX', 'Shower curtain with hooks', [('Material', ['Polyester (waterproof)', 'PEVA']), ('Colour', ['White', 'Beige'])], 'EA', '6303', HO)
L('HM-HTL-BFIX', 'Towel rack', [('Type', ['Wall-mounted bar', 'Shelf with bar', 'Freestanding']), ('Finish', ['Stainless steel', 'Chrome', 'Matte black'])], 'EA', '7324', HO)
L('HM-HTL-BFIX', 'Towel warmer', [('Type', ['Wall-mounted', 'Freestanding'])], 'EA', '8516', HO)
L('HM-HTL-BFIX', 'Robe / towel hook', [('Hooks', ['1', '2'])], 'EA', '8302', HO)
L('HM-HTL-BFIX', 'Soap dish', [], 'EA', '7324', HO)
L('HM-HTL-BFIX', 'Toilet paper holder', [('Type', ['Single', 'Double', 'With shelf'])], 'EA', '7324', HO)
L('HM-HTL-BFIX', 'Bathroom shelf', [('Type', ['Glass shelf', 'Shower corner shelf', 'Under-sink organiser'])], 'EA', '7324', HO)
L('HM-HTL-BFIX', 'Shower caddy', [], 'EA', '7324', HO)
L('HM-HTL-BFIX', 'Shower chair', [], 'EA', '9401', HO)
L('HM-HTL-BFIX', 'Handheld shower head', [('Finish', ['Chrome', 'Matte black'])], 'EA', '8481', HO)
L('HM-HTL-BFIX', 'Vanity mirror', [('Type', ['Magnifying (wall)', 'LED backlit', 'Plain'])], 'EA', '7009', HO)
L('HM-HTL-BFIX', 'Toilet seat (soft close)', [], 'EA', '3922', HO)
L('HM-HTL-BFIX', 'Vanity sink', [('Bowls', ['Single', 'Double'])], 'EA', '6910', HO)
L('HM-HTL-BFIX', 'Bathroom dustbin', [('Capacity', ['5 L', '8 L'])], 'EA', '3924', HO)
L('HM-HTL-LINEN', 'Bed sheet (cotton percale)', [('Bed', ['Single', 'Double', 'Queen', 'King']), ('Thread count', ['200 TC', '300 TC', '400 TC'])], 'EA', '6302', HO)
L('HM-HTL-LINEN', 'Duvet cover', [('Bed', ['Single', 'Queen', 'King'])], 'EA', '6302', HO)
L('HM-HTL-LINEN', 'Duvet insert', [('Bed', ['Single', 'Queen', 'King']), ('Fill', ['Microfibre', 'Down alternative'])], 'EA', '9404', HO)
L('HM-HTL-LINEN', 'Bed linen set', [('Bed', ['Double', 'Queen', 'King']), ('Fabric', ['Cotton', 'Egyptian cotton', 'Anti-allergy'])], 'EA', '6302', HO,
  'Sheet, duvet cover and pillow covers.')
L('HM-HTL-LINEN', 'Pillow', [('Fill', ['Hollow fibre', 'Memory foam', 'Down and feather']), ('Size', ['Standard', 'King'])], 'EA', '9404', HO)
L('HM-HTL-LINEN', 'Decorative cushion', [('Size', ['16 x 16 inch', '18 x 18 inch'])], 'EA', '9404', HO)
L('HM-HTL-LINEN', 'Pillow cover / pillowcase', [('Size', ['Standard', 'King'])], 'PACK', '6302', HO, 'Pack of 2.')
L('HM-HTL-LINEN', 'Pillow protector (waterproof)', [('Size', ['Standard', 'King'])], 'PACK', '6302', HO, 'Pack of 2.')
L('HM-HTL-LINEN', 'Mattress protector (waterproof)', [('Bed', ['Single', 'Queen', 'King'])], 'EA', '6302', HO)
L('HM-HTL-LINEN', 'Mattress topper / pad', [('Bed', ['Single', 'Queen', 'King'])], 'EA', '9404', HO)
L('HM-HTL-LINEN', 'Bed runner / bedspread', [('Type', ['Bed runner', 'Bedspread']), ('Bed', ['Queen', 'King'])], 'EA', '6304', HO)
L('HM-HTL-LINEN', 'Bed skirt', [('Bed', ['Queen', 'King'])], 'EA', '6302', HO)
L('HM-HTL-LINEN', 'Throw blanket', [], 'EA', '6301', HO)
L('HM-HTL-LINEN', 'Electric blanket', [('Bed', ['Single', 'Double'])], 'EA', '6301', HO)
L('HM-HTL-LINEN', 'Towel', [('Type', ['Bath towel', 'Hand towel', 'Face towel', 'Pool towel', 'Bath sheet']), ('GSM', ['500 GSM', '600 GSM', '700 GSM'])], 'EA', '6302', HO,
  'White, 100% cotton. Embroidered logo on request.')
L('HM-HTL-LINEN', 'Bath mat', [('Type', ['Terry cloth', 'Cotton (rubber-backed)'])], 'EA', '6302', HO)
L('HM-HTL-LINEN', 'Bathrobe', [('Fabric', ['Cotton terry', 'Waffle', 'Microfibre', 'Fleece']), ('Size', ['M', 'L', 'XL'])], 'EA', '6302', HO)
L('HM-HTL-LINEN', 'Spa robe', [('Size', ['M', 'L', 'XL'])], 'EA', '6302', HO)
L('HM-HTL-LINEN', 'Bathrobe storage bag', [], 'EA', '6305', HO)
L('HM-HTL-LINEN', 'Room curtains', [('Type', ['Blackout', 'Thermal', 'Sheer']), ('Height', ['7 ft', '9 ft'])], 'EA', '6303', HO)
L('HM-HTL-LINEN', 'Curtain tieback', [], 'PACK', '6307', HO, 'Pack of 2.')
L('HM-HTL-FURN', 'Bed frame', [('Size', ['Single', 'Double', 'Queen', 'King']), ('Material', ['Wood', 'Upholstered'])], 'EA', '9403', HO)
L('HM-HTL-FURN', 'Headboard (upholstered)', [('Size', ['Queen', 'King'])], 'EA', '9403', HO)
L('HM-HTL-FURN', 'Mattress', [('Size', ['Single', 'Double', 'Queen', 'King']), ('Type', ['Pocket spring', 'Memory foam', 'Bonnell spring', 'Pillow-top'])], 'EA', '9404', HO)
L('HM-HTL-FURN', 'Bedside table', [('Type', ['Open shelf', 'With drawer']), ('Finish', ['Walnut', 'Oak', 'White'])], 'EA', '9403', HO)
L('HM-HTL-FURN', 'Work desk', [('Width', ['3 ft', '4 ft'])], 'EA', '9403', HO)
L('HM-HTL-FURN', 'Desk chair', [], 'EA', '9401', HO)
L('HM-HTL-FURN', 'Armchair', [], 'EA', '9401', HO)
L('HM-HTL-FURN', 'Coffee table', [('Top', ['Wood', 'Glass'])], 'EA', '9403', HO)
L('HM-HTL-FURN', 'Side table', [], 'EA', '9403', HO)
L('HM-HTL-FURN', 'Wardrobe', [('Doors', ['2', '3'])], 'EA', '9403', HO)
L('HM-HTL-FURN', 'Dresser (chest of drawers)', [('Drawers', ['3', '4', '6'])], 'EA', '9403', HO)
L('HM-HTL-FURN', 'TV console', [], 'EA', '9403', HO)
L('HM-HTL-FURN', 'Full-length mirror', [], 'EA', '7009', HO)
L('HM-HTL-FURN', 'Wall art (framed print)', [('Size', ['Small', 'Medium', 'Large'])], 'EA', '4911', HO)
L('HM-HTL-FURN', 'Wall clock', [], 'EA', '9105', HO)
L('HM-HTL-FURN', 'Rug / room carpet', [('Size', ['Bedside 2 x 4 ft', '4 x 6 ft', '6 x 9 ft', 'Made to measure'])], 'EA', '5703', HO)
L('HM-HTL-FURN', 'Coat rack', [('Type', ['Freestanding', 'Wall-mounted'])], 'EA', '9403', HO)
L('HM-HTL-LIGHT', 'Bedside / table lamp', [('Type', ['Bedside', 'Desk', 'Reading (wall)'])], 'EA', '9405', HO)
L('HM-HTL-LIGHT', 'Ceiling / wall light fixture', [('Type', ['Ceiling flush', 'Wall sconce', 'Pendant', 'Chandelier'])], 'EA', '9405', f'{HO}, {RE}')
L('HM-HTL-LIGHT', 'Ceiling fan', [('Sweep', ['900 mm', '1200 mm', '1400 mm'])], 'EA', '8414', f'{HO}, {RE}')
L('HM-HTL-LIGHT', 'Portable fan', [('Type', ['Pedestal', 'Table', 'Tower'])], 'EA', '8414', HO)
L('HM-HTL-LIGHT', 'Room heater', [('Type', ['Fan heater', 'Oil-filled radiator', 'Wall-mounted'])], 'EA', '8516', HO)
L('HM-HTL-LIGHT', 'Air conditioner (split)', [('Capacity', ['1 ton', '1.5 ton', '2 ton'])], 'EA', '8415', f'{HO}, {RE}')
L('HM-HTL-LIGHT', 'Air purifier', [('Room size', ['Up to 300 sq ft', 'Up to 600 sq ft'])], 'EA', '8421', HO)
L('HM-HTL-LIGHT', 'Room thermostat (digital)', [], 'EA', '9032', HO)
L('HM-HTL-LIGHT', 'Fireplace (electric / bio-ethanol)', [], 'EA', '8516', HO)
L('HM-HTL-HK', 'Housekeeping cart', [('Size', ['Compact', 'Standard', 'Large with linen bag'])], 'EA', '8716', HO)
L('HM-HTL-HK', 'Laundry / linen cart', [('Material', ['Plastic', 'Canvas', 'Stainless steel'])], 'EA', '8716', HO)
L('HM-HTL-HK', 'Luggage trolley (bell cart)', [('Finish', ['Brass', 'Chrome', 'Stainless steel'])], 'EA', '8716', HO)
L('HM-HTL-HK', 'Lobby luggage storage rack', [], 'EA', '9403', HO)
L('HM-HTL-HK', 'Umbrella stand', [], 'EA', '7323', f'{HO}, {RE}')
L('HM-HTL-HK', 'Key card', [('Type', ['RFID card', 'Magnetic stripe card', 'RFID wristband / fob']), ('Print', ['Plain', 'Custom printed'])], 'PACK', '8523', HO, 'Pack of 100.')
L('HM-HTL-HK', 'Key card holder / sleeve', [], 'PACK', '4817', HO, 'Pack of 100.')
L('HM-HTL-HK', 'Key card encoder system', [], 'EA', '8471', HO)
L('HM-HTL-HK', 'Key box (reception)', [('Hooks', ['50', '100'])], 'EA', '8303', HO)
L('HM-HTL-HK', 'Electronic door lock', [('Type', ['RFID card', 'Keypad', 'Mobile key'])], 'EA', '8301', HO)
L('HM-HTL-HK', 'Staff uniform', [('Role', ['Housekeeping', 'Front office', 'F&B service', 'Kitchen']), ('Size', ['S', 'M', 'L', 'XL'])], 'EA', '6211', f'{HO}, {RE}')
L('HM-HTL-HK', 'Two-way radio (walkie-talkie)', [], 'EA', '8517', f'{HO}, {RE}')
L('HM-HTL-HK', 'Luggage tag', [], 'PACK', '4821', HO, 'Pack of 100.')
L('HM-HTL-HK', 'Luggage scale (digital)', [], 'EA', '8423', HO)
L('HM-HTL-HK', 'Directional signage board', [], 'EA', '9405', HO, 'Made to order.')
L('HM-HTL-HK', 'Portable sound system', [], 'EA', '8518', f'{HO}, {RE}')
L('HM-HTL-HK', 'Self check-in kiosk', [], 'EA', '8471', HO)
L('HM-HTL-HK', 'Postage stamp / document dispenser', [], 'EA', '8472', HO)
L('HM-HTL-SAFE', 'Fire extinguisher', [('Type', ['ABC dry powder', 'CO2', 'Water mist', 'K-class (kitchen)']), ('Capacity', ['2 kg', '4 kg', '6 kg', '9 kg'])], 'EA', '8424', ALL)
L('HM-HTL-SAFE', 'Fire blanket', [], 'EA', '6307', ALL)
L('HM-HTL-SAFE', 'Fire hose reel', [], 'EA', '8424', HO)
L('HM-HTL-SAFE', 'Fire alarm system', [('Zones', ['2 zones', '4 zones', '8 zones'])], 'EA', '8531', f'{HO}, {RE}')
L('HM-HTL-SAFE', 'Smoke detector', [('Type', ['Standalone (battery)', 'Wired (addressable)']), ('Pack', ['1 pc', '5 pcs'])], 'EA', '8531', ALL)
L('HM-HTL-SAFE', 'Gas leak detector', [], 'EA', '9027', KITCHEN)
L('HM-HTL-SAFE', 'Emergency exit sign (illuminated)', [], 'EA', '9405', ALL)
L('HM-HTL-SAFE', 'Emergency light', [('Type', ['LED rechargeable', 'Twin spot'])], 'EA', '8513', ALL)
L('HM-HTL-SAFE', 'Fire evacuation plan poster', [], 'EA', '4911', HO, 'Made to order for each floor.')
L('HM-HTL-SAFE', 'Safety signage set', [], 'EA', '3926', ALL)
L('HM-HTL-SAFE', 'Fire escape ladder', [('Length', ['2 floors', '3 floors'])], 'EA', '7326', HO)
L('HM-HTL-SAFE', 'Fire exit door', [], 'EA', '7308', HO)
L('HM-HTL-SAFE', 'First aid kit', [('Size', ['Small (room)', 'Standard', 'Industrial'])], 'EA', '3006', ALL)
L('HM-HTL-SAFE', 'CCTV camera', [('Type', ['Dome', 'Bullet', 'PTZ']), ('Resolution', ['2 MP', '4 MP'])], 'EA', '8525', ALL)
L('HM-HTL-SAFE', 'CCTV recorder (NVR)', [('Channels', ['8', '16', '32'])], 'EA', '8521', ALL)
L('HM-HTL-SAFE', 'Motion-detection alarm system', [], 'EA', '8531', HO)
L('HM-HTL-SAFE', 'Metal detector', [('Type', ['Handheld', 'Door frame (walk-through)'])], 'EA', '9031', HO)
L('HM-HTL-SAFE', 'Security barrier / bollard', [], 'EA', '7326', HO)
L('HM-HTL-SAFE', 'Safe deposit locker (front desk)', [('Lockers', ['10', '20', '30'])], 'EA', '8303', HO)
L('HM-HTL-BANQ', 'Chafing dish', [('Shape', ['Rectangular', 'Round']), ('Heat', ['Fuel', 'Electric']), ('Capacity', ['4 L', '8 L'])], 'EA', '7323', f'{HO}, {CT}',
  'Stand, water pan, food pan and lid.')
L('HM-HTL-BANQ', 'Chafing dish stand', [], 'EA', '7323', f'{HO}, {CT}')
L('HM-HTL-BANQ', 'Chafing fuel', [('Burn time', ['2 hours', '4 hours', '6 hours'])], 'PACK', '3606', f'{HO}, {CT}', 'Pack of 24 cans.')
L('HM-HTL-BANQ', 'Buffet riser / display stand', [('Material', ['Acrylic', 'Wood', 'Stainless steel'])], 'EA', '3926', f'{HO}, {CT}')
L('HM-HTL-BANQ', 'Buffet serving tongs and spoons set', [], 'EA', '8215', f'{HO}, {CT}')
L('HM-HTL-BANQ', 'Beverage dispenser (insulated)', [('Capacity', ['5 L', '10 L', '20 L'])], 'EA', '3924', f'{HO}, {CT}')
L('HM-HTL-BANQ', 'Room service tray', [('Type', ['Non-slip (plastic)', 'Silver-plated', 'Wooden'])], 'EA', '3924', HO)
L('HM-HTL-BANQ', 'Table skirting', [('Length', ['14 ft', '21 ft'])], 'EA', '6302', f'{HO}, {CT}')
L('HM-HTL-OUT', 'Pool lounger', [('Material', ['Aluminium', 'Wicker', 'Teak'])], 'EA', '9401', HO)
L('HM-HTL-OUT', 'Pool cleaning kit', [('Type', ['Manual kit', 'Electric robotic cleaner'])], 'EA', '8479', HO)
L('HM-HTL-OUT', 'Sauna bench', [], 'EA', '9403', HO)
L('HM-HTL-OUT', 'Spa massage table', [('Type', ['Fixed', 'Portable'])], 'EA', '9402', HO)
L('HM-HTL-OUT', 'Massage oil', [('Size', ['1 L', '5 L'])], 'EA', '3304', HO)
L('HM-HTL-FIT', 'Treadmill (commercial)', [], 'EA', '9506', HO)
L('HM-HTL-FIT', 'Exercise cycle', [('Type', ['Upright', 'Recumbent'])], 'EA', '9506', HO)
L('HM-HTL-FIT', 'Elliptical cross-trainer', [], 'EA', '9506', HO)
L('HM-HTL-FIT', 'Dumbbell set with rack', [('Weight', ['2.5-10 kg', '2.5-25 kg'])], 'EA', '9506', HO)
L('HM-HTL-FIT', 'Multi-gym station', [], 'EA', '9506', HO)
L('HM-HTL-FIT', 'Yoga / exercise mat', [('Colour', ['Black', 'Blue', 'Purple'])], 'EA', '9506', HO)
L('HM-HTL-OUT', 'Bicycle (guest use)', [], 'EA', '8712', HO)


# ---------------------------------------------------------------- Separate products, not variants
# Options whose values are different products (a silver-plated tray and a wooden tray are bought, stocked and approved separately)
# become their own listings. Options that only change size, pack, count, colour, finish, scent or weight stay as variants.
SPLIT = {'Type', 'Item', 'Material', 'Fuel', 'Heating', 'Heat', 'Style', 'Mode', 'Flavour', 'Top', 'Fill', 'Fabric', 'Form', 'Coating',
         'Contents', 'Role', 'Frame', 'Steam', 'Dosing', 'Back', 'Door', 'Lid', 'Surface', 'Message'}
# Item lists named as products in their own right; anything else becomes "Listing (Value)".
ITEM_NAMES = {
    'Wooden cutlery': lambda v: f'Wooden {v.lower()}',
    'CPLA compostable cutlery': lambda v: f'CPLA compostable {v.lower()}',
    'Steel cutlery': lambda v: f'{v} (stainless steel)',
    'Portion pack': lambda v: f'{v.split(" ")[0]} portion pack{v[len(v.split(" ")[0]):]}' if v[0].isupper() and v != 'Coffee creamer' else 'Coffee creamer portion pack',
    'Bar tool': lambda v: v,
}


def _plain(value):
    value = re.sub(r'\s*\(([^)]*)\)', r' \1', value).strip()
    return value if len(value) > 1 and (value[1].isupper() or value[1] == '-') else value[:1].lower() + value[1:]


def _named(name, values):
    if len(values) == 1 and name in ITEM_NAMES:
        return ITEM_NAMES[name](values[0])
    extra = ', '.join(_plain(v) for v in values)
    return f'{name[:-1]}, {extra})' if name.endswith(')') else f'{name} ({extra})'


def _split(listings):
    out = []
    for x in listings:
        parts = [o for o in x.options if o[0] in SPLIT]
        if not parts:
            out.append(x)
            continue
        keep = [o for o in x.options if o[0] not in SPLIT]
        combos = [[]]
        for _, values in parts:
            combos = [c + [v] for c in combos for v in values]
        out += [Listing(x.sub, _named(x.name, c), list(keep), x.unit, x.hsn, x.buyers, x.desc) for c in combos]
    return out


LISTINGS[:] = _split(LISTINGS)
