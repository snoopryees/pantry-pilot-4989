"""Make synthetic Walmart Canada receipt photos, with exact labels, to teach Donut to read codes.

    python receipt_reader/synth.py 400              # -> data/synthetic/ (images + ground_truth.json)
    python receipt_reader/synth.py 3 --preview      # a few, also shown side by side in preview.png
    python receipt_reader/synth.py 0 --test 200     # held-out test set -> data/synthetic_test/

The test set (--test) is never trained on. So it measures reading rather than memory, it's drawn
with a different seed, fonts the training receipts never use (TEST_FONTS) and product names they
never use (TEST_FOODS), and whole receipts of every length (read_auto tiles the long ones). Its
labels also give each receipt's printed date, so the date can be scored too.

Weighed lines (loose produce, and meat weighed in store with a 2xxxxx code) keep their weight in
the labels ("0.896 kg @ $8.11 /kg"); train.py turns it into CORD's cnt and unitprice.

Real Walmart Canada receipts are scarce, and the reader's weak spot is the digits of the item
codes, so these receipts are drawn to look like the real ones in data/raw (two layouts and code
formats, see parse_receipt_code) and then made to look like phone photos: curl, perspective,
tilt, faded thermal print, blur, uneven light, JPEG, a desk behind. The labels come from what was
drawn, so they're always right. prepare_data.py --synthetic adds them to the training set only;
the score stays on real receipts.

Codes use real company prefixes (Great Value 628915, 627735, Canadian 06x ranges...) with random
digits after, so they look right without being real products. That's enough: the model only
has to learn to read what's printed.
"""

import argparse
import json
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from try_cord_v2 import AUTO_OVERLAP, tile_boxes

ML = Path(__file__).resolve().parent.parent
OUT = ML / "data" / "synthetic"
OUT_TEST = ML / "data" / "synthetic_test"
FONTS = [Path("C:/Windows/Fonts") / f for f in ("consola.ttf", "cour.ttf", "courbd.ttf")] + [
    Path("C:/Windows/Fonts/CascadiaMono.ttf")
]
# Test receipts only: monospace fonts the training receipts never use.
TEST_FONTS = [Path("C:/Windows/Fonts") / f for f in ("lucon.ttf", "consolab.ttf", "couri.ttf")]
TEST_SEED = 20261119
PAPER_WIDTH = 576  # dots across an 80 mm thermal roll
COLUMNS = 42

# First digits of the 11-digit UPC body: Walmart's own brands and common Canadian/US makers.
# Never take these (or names) from the test receipts in prepare_data.TEST: that leaks the answers.
# These come from training receipts, the Winnipeg receipt (not used for scoring) and the app's
# demo data. Great Value Canada is 628915, Walmart Canada's other own brands 627735 and 681131.
PREFIXES = ["628915", "627735", "681131", "681147", "055872", "068700", "059000", "064200",
            "063100", "065773", "078742", "007874", "001312", "003120", "002100", "004450",
            "084041", "061611", "060383", "062639", "064420", "066721", "068100", "056800"]
BRANDS = ["GV", "GV", "GV", "MS", "EQ", "KFT", "HEINZ", "MPL LF", "DEMP", "CAMP", "NESTLE", "DOLE",
          "OLD DTCH", "QUAKER", "KELL", "PC", "SELECT", "BLACK DMND", "LACTANTIA", "NATREL", "OASIS"]
FOODS = ["MILK 2%", "HOMO MILK", "SKIM MILK", "BUTTER", "EGGS LG", "EGGS DOZEN", "WHITE BRD",
         "WW BREAD", "BAGELS", "CHEDDAR", "MOZZ SHRD", "YOGURT", "GREEK YOG", "CHK DRUMS",
         "CHK THIGHS", "GRND BEEF", "PORK CHOP", "BACON", "SALAMI", "HAM SLCD", "SPAGHETTI",
         "PENNE", "ROTINI", "MAC CHS", "RICE", "OATMEAL", "CEREAL", "FLOUR", "BRN SUGAR",
         "COFFEE", "TEA BAGS", "OJ", "APPLE JCE", "COLA 12PK", "CHIPS", "COOKIES", "CRACKERS",
         "SOUP", "BEANS", "TOM SAUCE", "KETCHUP", "MUSTARD", "MAYO", "PNT BUTTER", "STRWB JAM",
         "HONEY", "SALT", "OLIVE OIL", "FRZ PIZZA", "ICE CREAM", "FRZ BERRIES", "PEAS", "CORN",
         "SALMON", "TUNA", "HUMMUS", "SALSA", "TORTILLAS", "GRANOLA", "CAULIFLWR", "SPINACH",
         "LETTUCE", "CHRY TOMATOES", "CUCUMBER", "PEPPERS", "ONIONS", "POTATOES", "CARROTS", "GRAPES"]
# Test receipts only: grocery names the training receipts never print.
TEST_FOODS = ["SOUR CREAM", "COTTAGE CHS", "PITA BREAD", "NAAN", "RAMEN", "KIMCHI", "TOFU",
              "CHICKPEAS", "BASMATI RICE", "COCONUT MILK", "PEANUTS", "MAPLE SYRUP", "PEROGIES",
              "LENTILS", "BEEF JERKY", "ALMOND MILK", "CREAM CHS", "WAFFLES", "PANCAKE MIX",
              "FISH STICKS", "SAUERKRAUT", "MISO PASTE", "DUMPLINGS", "SARDINES", "HALLOUMI"]
SIZES = ["", "", "1L", "2L", "4L", "500G", "1KG", "570", "12PK", "12", "250G", "900G", "2X"]
NON_FOOD = ["REUSABLE BAG", "ZPR SANDW", "DISH SOAP", "PAPER TWL", "BATH TISSUE", "LAUNDRY DET",
            "AA BATTERY", "SHAMPOO", "TOOTHPASTE", "FOIL WRAP", "TRASH BAGS", "SPONGES", "MIXING BWL",
            "SLIPPERS", "SOCKS", "TOY CAR", "PHONE CBL", "CANDLE", "MUG", "PLATES",
            "DOG TREATS", "CAT FOOD", "DOG BISCUIT", "PET LITTER"]
# Meat and fish weighed in the store: a 2xxxxx code (5 digits of item, then zeros) and a weight.
# Not the names on the real test receipts (GROUND PK, PK BELLIES...): that would leak answers.
WEIGHED = [("GRND BEEF", 8.0, 13.0), ("CHK BREAST", 11.0, 18.0), ("BEEF STEAK", 18.0, 35.0),
           ("PORK SHLDR", 5.5, 9.0), ("SALMON FLT", 20.0, 32.0), ("TILAPIA", 9.0, 14.0),
           ("PORK CHOPS", 7.0, 12.0), ("CHK WINGS", 8.0, 13.0), ("BEEF ROAST", 14.0, 24.0),
           ("TURKEY BRST", 10.0, 16.0)]
PRODUCE = [("BANANAS", "4011"), ("TOMATO ROMA", "4087"), ("SWEET CORN", "4589"),
           ("AVOCADO", "4046"), ("RED APPLES", "4016"), ("ORANGES", "4012"), ("LEMONS", "4053"),
           ("ONIONS YEL", "4093"), ("POTATO RSST", "4072"), ("ORG BANANAS", "94011")]
STORES = [("BC", "V", "GST", 0.05, "PST", 0.07), ("ON", "L", "HST", 0.13, None, 0),
          ("AB", "T", "GST", 0.05, None, 0), ("MB", "R", "GST", 0.05, "PST", 0.07)]
CITIES = {"BC": ["LANGLEY", "BURNABY", "SURREY", "NEW WESTMINSTER", "COQUITLAM", "RICHMOND"],
          "ON": ["BRAMPTON", "MISSISSAUGA", "TORONTO", "OTTAWA", "HAMILTON"],
          "AB": ["CALGARY", "EDMONTON"], "MB": ["WINNIPEG", "BRANDON"]}


def abbreviate(text: str, width: int = 12) -> str:
    """Walmart-style: uppercase, at most 12 characters, long words shortened."""
    words = text.upper().split()
    while len(" ".join(words)) > width and any(len(w) > 3 for w in words):
        longest = max(range(len(words)), key=lambda i: len(words[i]))
        word = words[longest]
        shorter = word[0] + "".join(c for c in word[1:] if c not in "AEIOU")
        words[longest] = shorter if len(shorter) < len(word) else word[:-1]
    return " ".join(words)[:width].strip()


def check_digit(digits: str) -> str:
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(digits.zfill(12)))
    return str(-total % 10)


def printed_code(upc11: str, canadian: bool) -> str:
    """Newer Canadian form: the UPC with 0 for its check digit. US form: 0 + UPC minus check."""
    return upc11 + "0" if canadian else "0" + upc11


def random_upc11() -> str:
    prefix = random.choice(PREFIXES)
    return (prefix + "".join(random.choice("0123456789") for _ in range(11)))[:11]


def weight_text(kg: float, per_kg: float) -> str:
    return f"{kg:.3f} kg @ ${per_kg:.2f} /kg"


def make_lines(canadian: bool, count: int | None = None, foods: list[str] = FOODS) -> list[dict]:
    """Item lines: {"name", "code", "price", "food", "kind", "weight"?}."""
    lines = []
    if count is None:
        count = random.choices(range(1, 26), weights=[3] * 8 + [2] * 9 + [1] * 8)[0]
    for _ in range(count):
        roll = random.random()
        price = round(random.choice([0.97, 1.47, 1.97, 2.27, 2.97, 3.47, 3.97, 4.97, 5.97, 6.97,
                                     7.47, 8.97, 9.97, 12.97, 14.97, 19.97, 24.97])
                      + random.choice([0, 0, 0, 1, 2]), 2)
        if roll < 0.12:
            name, plu = random.choice(PRODUCE)
            code = (plu.zfill(11) + "0") if canadian else plu.zfill(12)
            kg = round(random.uniform(0.2, 2.5), 3)
            per_kg = round(random.uniform(0.99, 8.99), 2)
            price = round(kg * per_kg, 2)
            line = {"name": abbreviate(name), "code": code, "price": price, "food": True,
                    "kind": "item", "weight": weight_text(kg, per_kg)}
        elif roll < 0.18:
            name, low, high = random.choice(WEIGHED)
            code = "2" + "".join(random.choices("0123456789", k=5)) + "000000"
            kg = round(random.uniform(0.15, 2.2), 3)
            per_kg = round(random.uniform(low, high), 2)
            price = round(kg * per_kg, 2)
            line = {"name": name, "code": code, "price": price, "food": True, "kind": "item",
                    "weight": weight_text(kg, per_kg)}
        elif roll < 0.72:
            parts = [random.choice(BRANDS) if random.random() < 0.6 else "",
                     random.choice(foods), random.choice(SIZES)]
            line = {"name": abbreviate(" ".join(p for p in parts if p)),
                    "code": printed_code(random_upc11(), canadian), "price": price, "food": True,
                    "kind": "item"}
        elif roll < 0.95:
            parts = [random.choice(["GV", "MS", "EQ", ""]), random.choice(NON_FOOD)]
            line = {"name": abbreviate(" ".join(p for p in parts if p)),
                    "code": printed_code(random_upc11(), canadian), "price": price, "food": False,
                    "kind": "item"}
        else:
            line = {"name": random.choice(["BC E-TOY 1", "ENVIRO FEE", "DEPOSIT"]),
                    "code": printed_code("4003077" + "".join(random.choices("0123456789", k=4)),
                                         canadian),
                    "price": random.choice([0.10, 0.25, 0.85, 1.00]), "food": False, "kind": "fee"}
        lines.append(line)
        if random.random() < 0.08:  # the same item twice, as real receipts do
            lines.append(dict(line))
    return lines


def receipt_text(
    lines: list[dict], canadian: bool
) -> tuple[list[str], dict, list[list[int]], dict[str, int]]:
    """The receipt as monospace text rows, its totals, which rows each item line is on, and the
    rows of the "# ITEMS SOLD" line (when printed) and the footer date.

    Like real Walmart Canada receipts, ITEMS SOLD counts items only, not fee or deposit lines.
    """
    prov, letter, tax1, rate1, tax2, rate2 = random.choice(STORES[:1] * 3 + STORES[1:]) if canadian \
        else random.choice(STORES[1:2] * 3 + STORES)
    city = random.choice(CITIES[prov])
    store = random.randint(1000, 3999)
    postal = f"{letter}{random.randint(0, 9)}{random.choice('ABCEGHJKLMNPRSTVXY')} " \
             f"{random.randint(0, 9)}{random.choice('ABCEGHJKLMNPRSTVXY')}{random.randint(0, 9)}"
    rows = [f"STORE {store}".center(COLUMNS),
            f"{random.randint(100, 99999)} {random.choice(['MAIN', 'KING', 'BOYD', '66TH', 'REGENT', 'MISSISSAUGA'])} {random.choice(['ST', 'AVE', 'ROAD', 'BLVD'])}".center(COLUMNS),
            f"{city}, {prov}".center(COLUMNS), postal.center(COLUMNS),
            f"{random.randint(204, 905)}-{random.randint(200, 999)}-{random.randint(1000, 9999)}".center(COLUMNS),
            f"ST# {store:05d} OP# {random.randint(1, 9999):06d} TE# {random.randint(1, 80)} TR# {random.randint(1, 9999):05d}".center(COLUMNS),
            ""]
    marks: dict[str, int] = {}
    items_sold = sum(line["kind"] == "item" for line in lines)
    if canadian and random.random() < 0.7:
        marks["items_sold"] = len(rows)
        rows += [f"# ITEMS SOLD {items_sold}".center(COLUMNS),
                 ("TC# " + " ".join(str(random.randint(1000, 9999)) for _ in range(5))).center(COLUMNS),
                 "@BARCODE", ""]
    line_rows = []
    for line in lines:
        price = f"${line['price']:.2f}"
        flag = random.choice("DDDJE" if line["food"] else "JEHC")
        name = line["name"][:12].ljust(12)
        line_rows.append([len(rows), len(rows) + 1] if "weight" in line else [len(rows)])
        if "weight" in line:
            rows.append(f"{name} {line['code']}")
            rows.append(f" {line['weight']}".ljust(COLUMNS - len(price) - 3) + f"{price} {flag}")
        else:
            rows.append(f"{name} {line['code']}".ljust(COLUMNS - len(price) - 3) + f"{price} {flag}")
    subtotal = round(sum(line["price"] for line in lines), 2)
    taxed = round(sum(line["price"] for line in lines if not line["food"]), 2)
    t1, t2 = round(taxed * rate1, 2), round(taxed * rate2, 2)
    total = round(subtotal + t1 + t2, 2)
    def money(label: str, value: float) -> str:
        return f"{label:>{COLUMNS - 14}}  {'$' + format(value, '.2f'):>9}"

    rows += ["", money("SUBTOTAL", subtotal), money(f"{tax1} {rate1 * 100:8.4f} %", t1)]
    if tax2:
        rows.append(money(f"{tax2} {rate2 * 100:8.4f} %", t2))
    card = random.choice(["VISA", "MCARD", "DEBIT"])
    month, day, year = random.randint(1, 12), random.randint(1, 28), random.randint(23, 26)
    rows += [money("TOTAL", total), "", money(f"{card} TEND", total), money("CHANGE DUE", 0), "",
             f"{card} CREDIT **** **** **** {random.randint(1000, 9999)} RF",
             f"APPROVAL # {random.randint(0, 999999):06d}", f"RRN # {random.randint(0, 999999999):09d}",
             f"TRANS ID - {random.randint(10**14, 10**15 - 1)}", "",
             f"{month:02d}/{day:02d}/{year}"
             f"      {random.randint(8, 21):02d}:{random.randint(0, 59):02d}:{random.randint(0, 59):02d}"]
    marks["date"] = len(rows) - 1
    totals = {"subtotal": subtotal, "total": total, "purchased_on": f"20{year}-{month:02d}-{day:02d}"}
    if "items_sold" in marks:
        totals["items_sold"] = items_sold
    return rows, totals, line_rows, marks


def draw_receipt(rows: list[str], fonts: list[Path] = FONTS) -> tuple[Image.Image, list[tuple[int, int]]]:
    """Thermal-print look: off-white paper, dark grey text, a survey box on top.

    Also returns each row's (top, bottom) in pixels, so tiles know which lines they hold.
    """
    font_file = str(random.choice([f for f in fonts if f.exists()]))
    font = ImageFont.truetype(font_file, 30)
    # The biggest size (up to a random cap) at which 42 columns still fit on the paper.
    fit = int(30 * (PAPER_WIDTH - 24) / (font.getlength("M") * COLUMNS))
    font = ImageFont.truetype(font_file, min(fit, random.randint(19, 26)))
    char_w = font.getlength("M")
    row_h = int(font.size * random.uniform(1.15, 1.35))
    header = random.choice([0, 260, 300])
    height = header + row_h * (len(rows) + 2) + 40
    paper = Image.new("L", (PAPER_WIDTH, height), random.randint(232, 250))
    draw = ImageDraw.Draw(paper)
    ink = random.randint(15, 60)
    if header:
        draw.rectangle((40, 20, PAPER_WIDTH - 40, header - 20), outline=ink, width=3)
        big = font.font_variant(size=int(font.size * 1.5))
        draw.text((PAPER_WIDTH // 2, 55), "Walmart *", fill=ink, font=big, anchor="mm")
        draw.text((PAPER_WIDTH // 2, 100), "How did we do today?", fill=ink, font=font, anchor="mm")
        draw.text((PAPER_WIDTH // 2, 135), "SURVEY.WALMART.CA", fill=ink, font=font, anchor="mm")
        draw.rectangle((60, 155, PAPER_WIDTH - 60, header - 40), fill=ink)
        for _ in range(60):  # a QR-ish block
            x, y = 80 + random.randint(0, 9) * 9, 165 + random.randint(0, 9) * 9
            draw.rectangle((x, y, x + 8, y + 8), fill=255)
        draw.text((PAPER_WIDTH - 170, (155 + header - 40) // 2), "WIN!", fill=255, font=big, anchor="mm")
    x0 = max(4, (PAPER_WIDTH - char_w * COLUMNS) / 2)
    y = header + 10
    spans = []
    for row in rows:
        if row == "@BARCODE":
            for bx in range(70, PAPER_WIDTH - 70, 3):
                if random.random() < 0.55:
                    draw.rectangle((bx, y, bx + random.choice([1, 2]), y + row_h * 2), fill=ink)
            spans.append((y, y + row_h * 2))
            y += row_h * 2 + 6
            continue
        draw.text((x0, y), row, fill=ink + random.randint(-10, 25), font=font)
        spans.append((y, y + row_h))
        y += row_h
    # Thermal fading: print a little lighter in some places than others.
    fade = soft_field((PAPER_WIDTH, height), 0.0, random.uniform(0, 0.35))
    paper = Image.composite(Image.new("L", paper.size, 245), paper, fade)
    return paper.convert("RGB"), spans


def crumple(paper: Image.Image) -> Image.Image:
    """Crumpled paper: a gentle wobble of the print plus a few soft crease shadows.

    Points move at most 3 px up or down, so the row spans from draw_receipt still hold.
    """
    width, height = paper.size
    cell = 48
    cols, rows = width // cell + 2, height // cell + 2
    jitter = [[(random.uniform(-4, 4), random.uniform(-3, 3)) for _ in range(cols)] for _ in range(rows)]

    def point(cx: int, cy: int) -> tuple[float, float]:
        dx, dy = jitter[cy][cx]
        return cx * cell + dx, cy * cell + dy

    mesh = []
    for cy in range(rows - 1):
        for cx in range(cols - 1):
            box = (cx * cell, cy * cell, (cx + 1) * cell, (cy + 1) * cell)
            quad = (*point(cx, cy), *point(cx, cy + 1), *point(cx + 1, cy + 1), *point(cx + 1, cy))
            mesh.append((box, quad))
    background = paper.getpixel((width - 2, height - 2))
    paper = paper.transform(paper.size, Image.MESH, mesh, Image.BICUBIC, fillcolor=background)
    creases = Image.new("L", paper.size, 0)
    draw = ImageDraw.Draw(creases)
    for _ in range(random.randint(2, 7)):
        y1, y2 = random.uniform(0, height), random.uniform(0, height)
        if random.random() < 0.5:  # mostly across the roll, sometimes along it
            y2 = y1 + random.uniform(-150, 150)
            draw.line((0, y1, width, y2), fill=random.randint(40, 110), width=random.randint(2, 6))
        else:
            x = random.uniform(0, width)
            draw.line((x, 0, x + random.uniform(-80, 80), height), fill=random.randint(40, 90), width=3)
    creases = creases.filter(ImageFilter.GaussianBlur(random.uniform(3, 9)))
    shadow = Image.new("RGB", paper.size, (90, 90, 90))
    return Image.composite(shadow, paper, creases)


def soft_field(size: tuple[int, int], low: float, high: float) -> Image.Image:
    """A smooth random 0-255 mask between low and high (fractions), for light and fading."""
    corners = Image.new("L", (3, 3))
    corners.putdata([int(255 * random.uniform(low, high)) for _ in range(9)])
    return corners.resize(size, Image.BICUBIC)


def curl(image: Image.Image) -> Image.Image:
    """Bend the paper: shift each row sideways along a slow wave."""
    width, height = image.size
    amplitude, wavelength, phase = random.uniform(0, 10), random.uniform(400, 1400), random.uniform(0, 6.3)
    out = Image.new("RGB", (width + 24, height), (0, 0, 0))
    mask = Image.new("L", out.size, 0)
    for top in range(0, height, 8):
        strip = image.crop((0, top, width, min(top + 8, height)))
        dx = int(12 + amplitude * math.sin(top / wavelength * 2 * math.pi + phase))
        out.paste(strip, (dx, top))
        mask.paste(255, (dx, top, dx + width, min(top + 8, height)))
    out.putalpha(mask)
    return out


def photograph(receipt: Image.Image, tile: bool = False) -> Image.Image:
    """Put the receipt on a desk and take a slightly bad phone photo of it, usually cropped.

    tile=True is a piece cut from the middle of a long receipt, as read_auto sees it: the paper
    runs off the top and bottom, so there's no desk above or below it.
    """
    receipt = curl(receipt)
    scale = random.uniform(1.2, 2.2)
    receipt = receipt.resize((int(receipt.width * scale), int(receipt.height * scale)), Image.BICUBIC)
    receipt = receipt.rotate(random.uniform(-1.5, 1.5) if tile else random.uniform(-3, 3),
                             expand=True, resample=Image.BICUBIC)
    margin_x = int(receipt.width * random.uniform(0.05, 0.6))
    margin_y = 0 if tile else int(receipt.height * random.uniform(0.02, 0.1))
    desk = random.choice([(110, 80, 50), (40, 40, 45), (200, 200, 195), (150, 120, 90), (20, 20, 25)])
    photo = Image.new("RGB", (receipt.width + 2 * margin_x, receipt.height + 2 * margin_y), desk)
    noise = Image.effect_noise(photo.size, random.uniform(5, 25)).convert("RGB")
    photo = Image.blend(photo, noise, 0.08)
    photo.paste(receipt, (margin_x, margin_y), receipt)
    # Uneven light: brighter in some places, a soft shadow in others.
    light = soft_field(photo.size, random.uniform(0.6, 0.85), 1.0)
    photo = Image.composite(photo, Image.new("RGB", photo.size, (0, 0, 0)), light)
    photo = photo.filter(ImageFilter.GaussianBlur(random.uniform(0, 1.4)))
    if random.random() < 0.7:  # cropped to the receipt, as the app's scan frame would
        pad = random.randint(0, 30)
        photo = photo.crop((max(0, margin_x - pad), max(0, margin_y - pad),
                            min(photo.width, margin_x + receipt.width + pad),
                            min(photo.height, margin_y + receipt.height + pad)))
    longest = random.randint(1400, 2900)
    ratio = longest / max(photo.size)
    return photo.resize((int(photo.width * ratio), int(photo.height * ratio)), Image.LANCZOS)


def long_receipt_tiles(index: int):
    """A long receipt (25-45 items, often crumpled) cut into the tiles read_auto would read.

    Each tile is labelled with only the item lines printed wholly inside it, so the model learns
    that a line cut off at the edge belongs to the next tile, and that a tile of header or
    payment lines has no items. Yields (file name, photo, lines).
    """
    canadian = random.random() < 0.7
    lines = make_lines(canadian, count=random.randint(25, 45))
    rows, totals, line_rows, marks = receipt_text(lines, canadian)
    paper, spans = draw_receipt(rows)
    if random.random() < 0.5:
        paper = crumple(paper)
    slack = 3  # crumple moves rows up to 3 px
    for k, (left, top, right, bottom) in enumerate(
        tile_boxes(paper.width, paper.height, overlap=AUTO_OVERLAP)
    ):
        def shows(row: int) -> bool:
            return spans[row][0] >= top - slack and spans[row][1] <= bottom + slack

        inside = [
            dict(line)
            for line, row_ids in zip(lines, line_rows)
            if all(shows(r) for r in row_ids)
        ]
        # The count and the date are labelled only on the tiles that show them.
        printed = {key: totals[key] for key, row in
                   (("items_sold", marks.get("items_sold")), ("purchased_on", marks["date"]))
                   if row is not None and shows(row)}
        photo = photograph(paper.crop((left, top, right, bottom)), tile=True)
        yield f"synth-long-{index:04d}-{k}.jpg", photo, inside, printed


def test_receipt() -> tuple[Image.Image, dict]:
    """One held-out test receipt, photographed whole: test fonts and names, any length."""
    canadian = random.random() < 0.7
    count = random.choice([random.randint(1, 12), random.randint(13, 25), random.randint(26, 45)])
    lines = make_lines(canadian, count=count, foods=TEST_FOODS)
    rows, totals, _, _ = receipt_text(lines, canadian)
    paper = draw_receipt(rows, fonts=TEST_FONTS)[0]
    if random.random() < 0.4:
        paper = crumple(paper)
    return photograph(paper), {"store": "Walmart", "lines": lines, **totals}


def write_sheet(previews: list[Image.Image], folder: Path) -> None:
    sheet = Image.new("RGB", (len(previews) * 400, 900), "white")
    for i, photo in enumerate(previews):
        photo.thumbnail((400, 900))
        sheet.paste(photo, (i * 400, 0))
    sheet.save(folder / "preview.png")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("count", type=int)
    parser.add_argument("--seed", type=int, default=4989)
    parser.add_argument("--preview", action="store_true", help="also write preview.png")
    parser.add_argument("--long", type=int, default=0, metavar="N",
                        help="also N long receipts (25-45 items), saved as read_auto's tiles")
    parser.add_argument("--test", type=int, default=0, metavar="N",
                        help="also N held-out test receipts in data/synthetic_test (never trained on)")
    args = parser.parse_args()

    if args.count or args.long:
        random.seed(args.seed)
        OUT.mkdir(parents=True, exist_ok=True)
        truth = {"_about": "Synthetic Walmart Canada receipts from synth.py. Labels are exact."}
        previews = []
        for i in range(args.count):
            canadian = random.random() < 0.7
            lines = make_lines(canadian)
            rows, totals, _, _ = receipt_text(lines, canadian)
            photo = photograph(draw_receipt(rows)[0])
            name = f"synth-{i:04d}.jpg"
            photo.save(OUT / name, quality=random.randint(55, 92))
            truth[name] = {"store": "Walmart", "lines": lines, **totals}
            if args.preview and len(previews) < 4:
                previews.append(photo)
        tiles = 0
        for i in range(args.long):
            for name, photo, lines, printed in long_receipt_tiles(i):
                photo.save(OUT / name, quality=random.randint(55, 92))
                truth[name] = {"store": "Walmart", "purchased_on": "", "lines": lines, **printed}
                tiles += 1
                if args.preview and len(previews) < 6 and i == 0:
                    previews.append(photo)
        (OUT / "ground_truth.json").write_text(json.dumps(truth, indent=1), encoding="utf-8")
        if previews:
            write_sheet(previews, OUT)
        print(f"{args.count} synthetic receipts and {args.long} long ones ({tiles} tiles) in {OUT}")

    if args.test:
        # Its own seed, so the test set is the same whatever the training set's size or seed.
        random.seed(TEST_SEED)
        OUT_TEST.mkdir(parents=True, exist_ok=True)
        truth = {"_about": "Held-out synthetic test receipts from synth.py --test: test-only "
                           "fonts and product names, never trained on. Labels are exact."}
        previews = []
        for i in range(args.test):
            photo, receipt = test_receipt()
            name = f"synth-test-{i:04d}.jpg"
            photo.save(OUT_TEST / name, quality=random.randint(55, 92))
            truth[name] = receipt
            if args.preview and len(previews) < 5:
                previews.append(photo)
        (OUT_TEST / "ground_truth.json").write_text(json.dumps(truth, indent=1), encoding="utf-8")
        if previews:
            write_sheet(previews, OUT_TEST)
        print(f"{args.test} held-out synthetic test receipts in {OUT_TEST}")


if __name__ == "__main__":
    main()
