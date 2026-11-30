"""Make synthetic training photos: real produce cut out and laid on kitchen tables, seen from above.

    python grocery_detector/synthetic.py cutouts            # cut items out of ml/data/sources
    python grocery_detector/synthetic.py compose --count 1000

Why: the app looks for loose groceries on a table, photographed from above (the haul photo and
the live camera), and the Universe datasets have few photos like that: mostly store bins, hands
and white studio backdrops. Copy-paste synthesis (Dwibedi et al. 2017, Ghiasi et al. 2021) puts
real item pixels into scenes like ours, with exact boxes because we place every item ourselves.

cutouts: for each source in ml/data/sources, train split only (so nothing from a val or test photo
  reaches training), takes each clean box (not cut off by the photo's edge or hidden behind
  another item, at least MIN_SIDE px, on a plain background) and separates the item from its
  background: with the source's own polygon when it has one, else with GrabCut seeded by the
  box. Masks that don't look like one whole item are dropped. Writes
  ml/data/synthetic/cutouts/<class>/*.png (RGBA) and numbered review_*.jpg sheets (numbers in
  review_index.txt): look through them and delete the PNG of anything that isn't one clean,
  whole item before composing. Classes in DROP (eggs, spam, cheese) become unlabelled
  distractors; SKIP lookalikes (gourds, figs) aren't used at all.
compose: lays 1-12 items in groups (several of one food, like a real haul) plus the odd
  distractor on a surface, at real-world sizes, at any angle, with soft shadows, uneven light and
  camera noise. Writes ml/data/sources/pantry-pilot-synthetic/train/images+labels and a data.yaml
  with our class names, plus ml/data/synthetic/preview.jpg with the boxes drawn. Surfaces are
  drawn (wood, stone, marble, laminate, placemats, tea towels, cutting boards) and also taken
  from any photo in ml/data/synthetic/backgrounds/: photos of your own empty table or counter
  make the scenes closer to the app's.

merge_datasets.py puts pantry-pilot-synthetic in train only (TRAIN_ONLY_SOURCES), so val, test and
haul_test stay real photos. Don't cut items out of haul photos that are, or may end up, in your
Roboflow project's Test split: haul_test would then score the model on items it trained on.
Upload the result to Roboflow with upload_synthetic.py.
"""

import argparse
import math
import random
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

from merge_datasets import (
    DATA_YAML,
    EXCLUDED_SOURCES,
    HOLDOUT_SOURCES,
    IMAGE_EXTS,
    SOURCES_DIR,
    TRAIN_ONLY_SOURCES,
    is_dropped,
    load_names,
    normalize,
    resolve,
)

ML_DIR = Path(__file__).resolve().parents[1]
SYNTHETIC_DIR = ML_DIR / "data" / "synthetic"
CUTOUTS_DIR = SYNTHETIC_DIR / "cutouts"
BACKGROUNDS_DIR = SYNTHETIC_DIR / "backgrounds"
OUT_DIR = SOURCES_DIR / "pantry-pilot-synthetic"
DISTRACTORS = "_distractors"  # cutouts folder for unlabelled non-produce items

MIN_SIDE = 48  # px: smaller boxes are too blurry to paste at a useful size
MIN_CUTOUTS = 3  # a food with fewer cutouts is left out: copies of one item teach that item
MAX_UPSCALE = 2.4  # never enlarge a cutout more than this (it would look soft)
PLAIN_BACKGROUND = 9.0  # max fine texture (0-255) around a box for GrabCut to separate the item
TOUCHING = 0.15  # most of a box another box may cover: more, and the item is partly hidden
GRABCUT_MIN_PIXELS = 20  # fewest item and background pixels GrabCut can separate

# Rough longest side in cm, so a strawberry stays smaller than a cabbage. Missing -> 10.
SIZE_CM = {
    "apple": 8, "banana": 20, "tomato": 7, "onion": 8, "potato": 9, "carrot": 18,
    "lettuce": 20, "meat_tray": 22, "orange": 8, "broccoli": 15, "bell_pepper": 9,
    "chili_pepper": 9, "cucumber": 20, "corn": 20, "cabbage": 18, "cauliflower": 16,
    "eggplant": 20, "zucchini": 20, "garlic": 5.5, "ginger": 9, "spinach": 18, "mushroom": 5,
    "sweet_potato": 15, "radish": 12, "beet": 8, "turnip": 9, "okra": 9, "pea": 8,
    "pumpkin": 25, "leek": 35, "lemon": 7, "lime": 5.5, "grapefruit": 11, "kiwi": 6,
    "mango": 12, "pear": 10, "peach": 7, "nectarine": 7, "plum": 5, "avocado": 10,
    "pineapple": 30, "watermelon": 28, "melon": 18, "grape": 15, "pomegranate": 9,
    "papaya": 20, "passion_fruit": 6, "strawberry": 4,
    "egg": 6, "spam": 10, "slice_cheeze": 9,
}  # fmt: skip


# --------------------------------------------------------------------------------------------
# cutouts


def train_images(source: Path) -> list[Path]:
    """The source's train images, one per original photo (Roboflow's augmented copies of a photo
    are named <photo>_jpg.rf.<hash>.jpg and add little as cutouts)."""
    folder = source / "train" / "images"
    if not folder.is_dir():  # a source without split folders: everything is train
        folder = source / "images"
    seen, picked = set(), []
    for image in sorted(folder.glob("*")):
        if image.suffix.lower() not in IMAGE_EXTS:
            continue
        original = image.name.split(".rf.")[0]
        if original not in seen:
            seen.add(original)
            picked.append(image)
    return picked


def label_path(image: Path) -> Path:
    return image.parent.parent / "labels" / (image.stem + ".txt")


def read_shapes(path: Path, w: int, h: int) -> list[tuple[int, np.ndarray]]:
    """[(class index, polygon in px)] for one YOLO label file; a box becomes a 4-point polygon."""
    shapes = []
    if not path.exists():
        return shapes
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        try:
            cls, values = int(float(parts[0])), [float(v) for v in parts[1:]]
        except (ValueError, IndexError):
            continue
        if len(values) == 4:
            cx, cy, bw, bh = values
            x1, y1, x2, y2 = cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2
            poly = np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]])
        elif len(values) >= 6 and len(values) % 2 == 0:
            poly = np.array(values).reshape(-1, 2)
        else:
            continue
        shapes.append((cls, poly * [w, h]))
    return shapes


def is_box(poly: np.ndarray) -> bool:
    return len(poly) == 4 and len({round(x) for x in poly[:, 0]}) <= 2


def overlap_of_smaller(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return ix * iy / smaller if smaller > 0 else 0.0


def clean_mask(mask: np.ndarray) -> np.ndarray:
    """The largest blob of a 0/1 mask, smoothed, with its holes filled."""
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if count <= 1:
        return np.zeros_like(mask)
    biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    mask = (labels == biggest).astype(np.uint8)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(mask)
    cv2.drawContours(filled, contours, -1, 1, thickness=cv2.FILLED)
    return filled


def texture(crop: np.ndarray, where: np.ndarray) -> float:
    """How busy the pixels at `where` are: mean difference from a blurred copy. Plain paper or a
    table with a shadow or a light gradient scores ~2-6, leaves, cloth or other items 10+."""
    image = crop.astype(np.float32)
    return float(np.abs(image - cv2.GaussianBlur(image, (0, 0), 8))[where].mean())


def grabcut(crop: np.ndarray, rect: tuple[int, int, int, int], others: list) -> np.ndarray:
    """0/1 mask of the item inside rect (x, y, w, h). Neighbouring boxes (x1, y1, x2, y2), in crop
    pixels, start as probably background. Works on at most 400 px for speed."""
    h, w = crop.shape[:2]
    scale = min(1.0, 400 / max(h, w))
    small = cv2.resize(crop, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    x, y, rw, rh = (round(v * scale) for v in rect)
    mask = np.full(small.shape[:2], cv2.GC_BGD, np.uint8)
    mask[y : y + max(rh, 2), x : x + max(rw, 2)] = cv2.GC_PR_FGD
    for ox1, oy1, ox2, oy2 in others:
        region = mask[
            round(oy1 * scale) : round(oy2 * scale), round(ox1 * scale) : round(ox2 * scale)
        ]
        region[region == cv2.GC_PR_FGD] = cv2.GC_PR_BGD
    # GrabCut fits 5 colours to each side, so it needs pixels of both: a box that fills the whole
    # crop at this size, or one its neighbours cover, has none. An empty mask drops the item.
    item = np.count_nonzero(mask == cv2.GC_PR_FGD)
    if item < GRABCUT_MIN_PIXELS or mask.size - item < GRABCUT_MIN_PIXELS:
        return np.zeros((h, w), np.uint8)
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    cv2.grabCut(small, mask, None, bgd, fgd, 5, cv2.GC_INIT_WITH_MASK)
    mask = np.isin(mask, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.uint8)
    return cv2.resize(mask, (w, h), interpolation=cv2.INTER_NEAREST)


def cut_item(image: np.ndarray, poly: np.ndarray, others: list) -> tuple[np.ndarray | None, str]:
    """RGBA cutout of one labelled item, or (None, why not)."""
    h, w = image.shape[:2]
    x1, y1 = poly.min(axis=0)
    x2, y2 = poly.max(axis=0)
    box = (x1, y1, x2, y2)
    if min(x2 - x1, y2 - y1) < MIN_SIDE:
        return None, "small"
    if x1 < 2 or y1 < 2 or x2 > w - 2 or y2 > h - 2:
        return None, "edge"  # cut off by the photo's edge
    if any(overlap_of_smaller(box, other) > TOUCHING for other in others):
        return None, "covered"
    pad = round(0.12 * max(x2 - x1, y2 - y1)) + 4
    cx1, cy1 = max(0, round(x1) - pad), max(0, round(y1) - pad)
    cx2, cy2 = min(w, round(x2) + pad), min(h, round(y2) + pad)
    crop = image[cy1:cy2, cx1:cx2]
    rect = (round(x1) - cx1, round(y1) - cy1, round(x2 - x1), round(y2 - y1))
    near = [(a - cx1, b - cy1, c - cx1, d - cy1) for a, b, c, d in others]
    if is_box(poly):
        ring = np.ones(crop.shape[:2], bool)
        ring[rect[1] : rect[1] + rect[3], rect[0] : rect[0] + rect[2]] = False
        for ox1, oy1, ox2, oy2 in near:  # a neighbour isn't background texture
            ring[
                max(0, round(oy1)) : max(0, round(oy2)), max(0, round(ox1)) : max(0, round(ox2))
            ] = 0
        if ring.sum() < 50 or texture(crop, ring) > PLAIN_BACKGROUND:
            return None, "busy background"
        mask = grabcut(crop, rect, near)
    else:
        mask = np.zeros(crop.shape[:2], np.uint8)
        cv2.fillPoly(mask, [np.round(poly - [cx1, cy1]).astype(np.int32)], 1)
    mask = clean_mask(mask)
    area = mask.sum() / max(1, rect[2] * rect[3])
    ys, xs = np.nonzero(mask)
    if not len(xs) or not 0.2 <= area <= 0.94:
        return None, "mask"
    if (xs.max() - xs.min()) < 0.8 * rect[2] or (ys.max() - ys.min()) < 0.8 * rect[3]:
        return None, "mask"  # only part of the item
    # Shave the rim (it's often a line of the old background), then soften the edge.
    rim = 2 if max(rect[2], rect[3]) > 120 else 1
    mask = cv2.erode(mask, np.ones((2 * rim + 1, 2 * rim + 1), np.uint8))
    alpha = cv2.GaussianBlur(mask.astype(np.float32) * 255, (0, 0), 0.8)
    ys, xs = np.nonzero(alpha > 8)
    if not len(xs):
        return None, "mask"
    top, bottom, left, right = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    rgba = np.dstack([crop, alpha.astype(np.uint8)])[top:bottom, left:right]
    return rgba, "ok"


def review_sheets(files: list[Path], out_dir: Path, per_sheet: int = 80) -> None:
    """Contact sheets of the cutouts on a checkerboard, numbered; review_index.txt says which
    file each number is."""
    for old in out_dir.glob("review_*.jpg"):
        old.unlink()
    cell, cols = 150, 10
    check = (np.indices((cell, cell)).sum(axis=0) // 10 % 2 * 40 + 190).astype(np.float32)
    for page, start in enumerate(range(0, len(files), per_sheet), 1):
        chunk = files[start : start + per_sheet]
        sheet = np.full((math.ceil(len(chunk) / cols) * cell, cols * cell, 3), 255, np.uint8)
        for i, path in enumerate(chunk):
            rgba = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
            tile = np.dstack([check] * 3)
            s = (cell - 22) / max(rgba.shape[:2])
            small = cv2.resize(rgba, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
            sh, sw = small.shape[:2]
            a = small[..., 3:4] / 255.0
            ox = (cell - sw) // 2
            tile[2 : 2 + sh, ox : ox + sw] = tile[2 : 2 + sh, ox : ox + sw] * (1 - a) + (
                small[..., :3] * a
            )
            tile = tile.astype(np.uint8)
            caption = f"{start + i + 1} {path.parent.name}"
            cv2.putText(tile, caption, (3, cell - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 0, 0))
            r, c = divmod(i, cols)
            sheet[r * cell : (r + 1) * cell, c * cell : (c + 1) * cell] = tile
        cv2.imwrite(str(out_dir / f"review_{page:02d}.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 85])
    index = "".join(f"{n} {p.relative_to(out_dir)}\n" for n, p in enumerate(files, 1))
    (out_dir / "review_index.txt").write_text(index, encoding="utf-8")


def make_cutouts(sources_dir: Path, out_dir: Path, only: list[str], per_class: int) -> int:
    targets = set(load_names(DATA_YAML))
    sources = [p.parent for p in sorted(sources_dir.glob("*/data.yaml"))]
    sources = [s for s in sources if (s.name in only if only else s.name not in EXCLUDED_SOURCES)]
    sources = [s for s in sources if s.name not in TRAIN_ONLY_SOURCES]
    # Our own project's photos are the best cutouts, but only from its own train split: its Test
    # split is haul_test, and without split folders merge_datasets.py may put any photo there.
    for s in [s for s in sources if s.name in HOLDOUT_SOURCES]:
        if not (s / "train" / "images").is_dir():
            print(f"{s.name}: no train/ folder, so not used (any photo might be in haul_test)")
            sources.remove(s)
    if not sources:
        sys.exit(f"No sources to cut from in {sources_dir} (run download_datasets.py first).")
    if out_dir.exists():
        shutil.rmtree(out_dir)
    written: list[Path] = []
    for source in sources:
        names = load_names(source / "data.yaml")
        counts: dict[str, int] = {}
        why: dict[str, int] = {}
        for image_path in train_images(source):
            image = cv2.imread(str(image_path))
            if image is None:
                continue
            h, w = image.shape[:2]
            shapes = read_shapes(label_path(image_path), w, h)
            boxes = [(*p.min(axis=0), *p.max(axis=0)) for _, p in shapes]
            for i, (cls, poly) in enumerate(shapes):
                if not 0 <= cls < len(names):
                    continue
                target, lookalike = resolve(names[cls], source.name, targets)
                if lookalike or (target is None and not is_dropped(names[cls])):
                    continue
                folder = target or DISTRACTORS
                if counts.get(folder, 0) >= per_class:
                    continue
                rgba, reason = cut_item(image, poly, boxes[:i] + boxes[i + 1 :])
                why[reason] = why.get(reason, 0) + 1
                if rgba is None:
                    continue
                kind = "" if target else normalize(names[cls]) + "__"
                path = out_dir / folder / f"{source.name}__{kind}{image_path.stem[:40]}__{i}.png"
                path.parent.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(path), rgba)
                written.append(path)
                counts[folder] = counts.get(folder, 0) + 1
        kept = ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none"
        print(
            f"{source.name}: {why.get('ok', 0)} cut out ({kept}); passed over: "
            + (", ".join(f"{k} {v}" for k, v in sorted(why.items()) if k != "ok") or "none")
        )
    if written:
        review_sheets(sorted(written), out_dir)
        print(
            f"\n{len(written)} cutouts in {out_dir}. Look through review_*.jpg there and delete "
            "the PNG of anything that isn't one clean, whole item, then run compose."
        )
    return len(written)


# --------------------------------------------------------------------------------------------
# surfaces


def noise(rng: np.random.Generator, h: int, w: int, cells: float, octaves: int = 4) -> np.ndarray:
    """Smooth value noise in 0-1: `cells` blobs across the short side, plus finer octaves."""
    out, amp, total = np.zeros((h, w), np.float32), 1.0, 0.0
    for o in range(octaves):
        n = max(2, round(cells * 2**o))
        gh, gw = (n, max(2, round(n * w / h))) if h <= w else (max(2, round(n * h / w)), n)
        grid = rng.random((gh, gw)).astype(np.float32)
        out += amp * cv2.resize(grid, (w, h), interpolation=cv2.INTER_CUBIC)
        total += amp
        amp *= 0.5
    return np.clip(out / total, 0, 1)


def mix(a, b, t: np.ndarray) -> np.ndarray:
    """Per-pixel blend of two RGB colours (0-1) by t (h, w)."""
    a, b = np.asarray(a, np.float32), np.asarray(b, np.float32)
    return a + (b - a) * t[..., None]


def jitter(rng, color, amount=0.06):
    return np.clip(np.asarray(color) * rng.uniform(1 - amount, 1 + amount, 3), 0, 1)


WOODS = [  # (dark, light) RGB 0-1
    ((0.55, 0.38, 0.22), (0.80, 0.62, 0.42)),  # oak
    ((0.30, 0.18, 0.11), (0.50, 0.33, 0.20)),  # walnut
    ((0.68, 0.52, 0.34), (0.90, 0.78, 0.60)),  # pine / birch
    ((0.62, 0.60, 0.56), (0.86, 0.84, 0.80)),  # white-washed / grey
    ((0.40, 0.22, 0.12), (0.62, 0.38, 0.22)),  # cherry
]


def wood(rng, h, w):
    dark, light = (jitter(rng, c) for c in WOODS[rng.integers(len(WOODS))])
    along_x = rng.random() < 0.5
    hh, ww = (w, h) if along_x else (h, w)  # draw grain along y, then turn if needed
    plank = rng.uniform(0.15, 0.45) * ww
    x = np.arange(ww, dtype=np.float32)[None, :].repeat(hh, 0)
    warp = noise(rng, hh, ww, 2) * rng.uniform(15, 40)
    rings = 0.5 + 0.5 * np.sin((x + warp) * rng.uniform(0.15, 0.4))
    streaks = cv2.resize(
        rng.random((6, max(2, ww // 3))).astype(np.float32), (ww, hh), interpolation=cv2.INTER_CUBIC
    )
    grain = np.clip(0.45 * rings**3 + 0.4 * streaks + 0.15 * noise(rng, hh, ww, 8), 0, 1)
    img = mix(dark, light, grain)
    seams = (x // plank).astype(int)
    for k in range(seams.max() + 1):  # each plank a little lighter or darker
        img[seams == k] *= rng.uniform(0.9, 1.08)
    edge = (x % plank) < rng.uniform(1.0, 2.5)
    img[edge & (rng.random() < 0.8)] *= 0.55
    return img.transpose(1, 0, 2) if along_x else img


def stone(rng, h, w):
    base = jitter(
        rng,
        [
            (0.85, 0.84, 0.80),
            (0.35, 0.35, 0.36),
            (0.62, 0.58, 0.52),
            (0.15, 0.15, 0.16),
            (0.93, 0.92, 0.90),
        ][rng.integers(5)],
    )
    img = mix(base * 0.85, np.minimum(base * 1.12, 1), noise(rng, h, w, 6))
    for count, size, tone in (
        (rng.integers(800, 4000), 1.2, 0.45),
        (rng.integers(200, 900), 2.0, 1.6),
    ):
        ys, xs = rng.integers(0, h, count), rng.integers(0, w, count)
        dots = np.zeros((h, w), np.float32)
        dots[ys, xs] = 1
        dots = cv2.GaussianBlur(dots, (0, 0), size) * size * 6
        img = mix(
            img, np.clip(base * tone, 0, 1)[None, None, :] * np.ones_like(img), np.clip(dots, 0, 1)
        )
    return img


def marble(rng, h, w):
    base = jitter(rng, (0.93, 0.92, 0.90), 0.03)
    vein = jitter(
        rng, [(0.55, 0.55, 0.57), (0.35, 0.35, 0.37), (0.70, 0.62, 0.50)][rng.integers(3)]
    )
    yy, xx = np.indices((h, w), dtype=np.float32)
    angle = rng.uniform(0, math.pi)
    t = (xx * math.cos(angle) + yy * math.sin(angle)) * rng.uniform(0.006, 0.015)
    v = np.abs(np.sin(t * math.pi + noise(rng, h, w, 3, 5) * rng.uniform(6, 12)))
    veins = np.exp(-v * rng.uniform(12, 30)) * rng.uniform(0.4, 0.9)
    img = mix(base, base * 0.96, noise(rng, h, w, 5))
    return img * (1 - veins[..., None]) + np.asarray(vein, np.float32) * veins[..., None]


def laminate(rng, h, w):
    color = jitter(
        rng,
        [
            (0.95, 0.95, 0.94),
            (0.88, 0.86, 0.82),
            (0.25, 0.26, 0.28),
            (0.70, 0.72, 0.70),
            (0.80, 0.70, 0.55),
            (0.55, 0.62, 0.58),
        ][rng.integers(6)],
    )
    return mix(color * 0.97, np.minimum(color * 1.03, 1), noise(rng, h, w, 4))


def fabric(rng, h, w):
    """A placemat or tea towel: woven texture, plain, striped or checked."""
    yy, xx = np.indices((h, w), dtype=np.float32)
    weave = 0.5 + 0.25 * np.sin(xx * 2.2) * np.sin(yy * 2.2) + 0.25 * noise(rng, h, w, 40, 2)
    kind = rng.integers(3)
    if kind == 0:  # dark placemat
        color = jitter(
            rng,
            [(0.08, 0.08, 0.08), (0.18, 0.17, 0.16), (0.30, 0.22, 0.15), (0.15, 0.20, 0.28)][
                rng.integers(4)
            ],
            0.15,
        )
        return mix(color * 0.8, np.minimum(color * 1.3 + 0.03, 1), weave)
    base = jitter(rng, (0.93, 0.92, 0.88), 0.04)
    stripe = jitter(
        rng,
        [(0.75, 0.15, 0.15), (0.15, 0.30, 0.65), (0.20, 0.45, 0.25), (0.85, 0.65, 0.20)][
            rng.integers(4)
        ],
        0.1,
    )
    period = rng.uniform(25, 90)
    band = ((xx // period) % 2 == 0).astype(np.float32)
    if kind == 2:  # checked: stripes both ways, darker where they cross
        across = ((yy // period) % 2 == 0).astype(np.float32)
        band = (band + across) / 2
    img = mix(base, stripe, band * rng.uniform(0.6, 1.0))
    return img * (0.88 + 0.12 * weave[..., None])


def cutting_board(rng, h, w):
    return wood(rng, h, w) if rng.random() < 0.6 else laminate(rng, h, w)


SURFACES = [wood, wood, stone, marble, laminate]
MATS = [fabric, cutting_board]


def photo_background(rng, paths: list[Path], h: int, w: int) -> np.ndarray | None:
    image = cv2.imread(str(paths[rng.integers(len(paths))]))
    if image is None:
        return None
    image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    if rng.random() < 0.5:
        image = np.ascontiguousarray(np.rot90(image, rng.integers(1, 4)))
    ih, iw = image.shape[:2]
    scale = max(h / ih, w / iw) * rng.uniform(1.0, 1.6)
    image = cv2.resize(
        image, (math.ceil(iw * scale), math.ceil(ih * scale)), interpolation=cv2.INTER_AREA
    )
    y = rng.integers(0, image.shape[0] - h + 1)
    x = rng.integers(0, image.shape[1] - w + 1)
    image = image[y : y + h, x : x + w]
    return image[:, ::-1] if rng.random() < 0.5 else image


def surface(rng, h: int, w: int, photos: list[Path]) -> np.ndarray:
    img = None
    if photos and rng.random() < 0.6:
        img = photo_background(rng, photos, h, w)
    if img is None:
        img = SURFACES[rng.integers(len(SURFACES))](rng, h, w)
        if rng.random() < 0.35:  # a placemat, towel or board under the food
            mh, mw = round(h * rng.uniform(0.5, 0.95)), round(w * rng.uniform(0.5, 0.95))
            my = rng.integers(-mh // 5, h - mh + mh // 5)
            mx = rng.integers(-mw // 5, w - mw + mw // 5)
            mat = MATS[rng.integers(len(MATS))](rng, mh, mw)
            shape = np.zeros((h, w), np.float32)
            y1, x1, y2, x2 = max(my, 0), max(mx, 0), min(my + mh, h), min(mx + mw, w)
            cv2.rectangle(shape, (x1, y1), (x2 - 1, y2 - 1), 1.0, cv2.FILLED)
            shadow = cv2.GaussianBlur(np.roll(shape, (6, 6), (0, 1)), (0, 0), 6) * 0.25
            img = img * (1 - shadow[..., None])
            soft = cv2.GaussianBlur(shape, (0, 0), 1.0)[..., None]
            full = np.zeros_like(img)
            full[y1:y2, x1:x2] = mat[y1 - my : y2 - my, x1 - mx : x2 - mx]
            img = img * (1 - soft) + full * soft
    return np.clip(img, 0, 1).astype(np.float32)


# --------------------------------------------------------------------------------------------
# compose


def load_cutouts(cutouts_dir: Path, targets: list[str]) -> tuple[dict, list]:
    labelled, few = {}, []
    for folder in sorted(p for p in cutouts_dir.iterdir() if p.is_dir()):
        files = sorted(folder.glob("*.png"))
        if folder.name not in targets or not files:
            continue
        if len(files) < MIN_CUTOUTS:
            few.append(f"{folder.name} ({len(files)})")
        else:
            labelled[folder.name] = files
    if few:
        print(f"Left out, too few cutouts (MIN_CUTOUTS = {MIN_CUTOUTS}): {', '.join(few)}")
    distractors = sorted((cutouts_dir / DISTRACTORS).glob("*.png"))
    return labelled, distractors


def distractor_size(path: Path) -> float:
    kind = path.stem.split("__")[1] if path.stem.count("__") >= 2 else ""
    return SIZE_CM.get(kind, 10)


def prepare(rng, path: Path, long_side: float) -> np.ndarray | None:
    """The cutout as premultiplied float RGBA, colour-jittered, scaled and rotated."""
    bgra = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if bgra is None or bgra.ndim != 3 or bgra.shape[2] != 4:
        return None
    rgb = cv2.cvtColor(bgra[..., :3], cv2.COLOR_BGR2HSV).astype(np.float32)
    rgb[..., 0] = (rgb[..., 0] + rng.uniform(-3, 3)) % 180
    rgb[..., 1] = np.clip(rgb[..., 1] * rng.uniform(0.85, 1.15), 0, 255)
    rgb[..., 2] = np.clip(rgb[..., 2] * rng.uniform(0.8, 1.12), 0, 255)
    rgb = cv2.cvtColor(rgb.astype(np.uint8), cv2.COLOR_HSV2RGB).astype(np.float32) / 255
    alpha = bgra[..., 3:4].astype(np.float32) / 255
    rgba = np.dstack([rgb * alpha, alpha])  # premultiplied, so resampling leaves no fringe
    if rng.random() < 0.5:
        rgba = rgba[:, ::-1]
    scale = min(long_side / max(rgba.shape[:2]), MAX_UPSCALE)
    h, w = rgba.shape[:2]
    angle = rng.uniform(0, 360)
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, scale)
    cos, sin = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = math.ceil(h * sin + w * cos) + 2, math.ceil(h * cos + w * sin) + 2
    m[0, 2] += nw / 2 - w / 2
    m[1, 2] += nh / 2 - h / 2
    interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    out = cv2.warpAffine(np.ascontiguousarray(rgba), m, (nw, nh), flags=interp)
    ys, xs = np.nonzero(out[..., 3] > 0.02)
    if len(xs) < 20:
        return None
    return out[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]


def paste(canvas, item, x: int, y: int, light: tuple[float, float], rng) -> tuple | None:
    """Lay a prepared item with its top-left at (x, y); returns its visible box or None."""
    h, w = canvas.shape[:2]
    ih, iw = item.shape[:2]
    alpha = item[..., 3]
    size = max(ih, iw)
    # Shadows: a soft one cast away from the light, and a tight one where it sits on the table.
    pad = round(size * 0.25) + 4
    shade = np.zeros((h + 2 * pad, w + 2 * pad), np.float32)
    for spread, offset, strength in (
        (0.06, 0.06, rng.uniform(0.2, 0.45)),
        (0.015, 0.012, rng.uniform(0.25, 0.45)),
    ):
        dx, dy = round(light[0] * offset * size), round(light[1] * offset * size)
        sy, sx = y + pad + dy, x + pad + dx
        layer = np.zeros_like(shade)
        y1, x1 = max(sy, 0), max(sx, 0)
        y2, x2 = min(sy + ih, shade.shape[0]), min(sx + iw, shade.shape[1])
        if y2 <= y1 or x2 <= x1:
            continue
        layer[y1:y2, x1:x2] = alpha[y1 - sy : y2 - sy, x1 - sx : x2 - sx]
        layer = cv2.GaussianBlur(layer, (0, 0), max(0.8, spread * size))
        shade = np.maximum(shade, layer * strength)
    canvas *= 1 - shade[pad : pad + h, pad : pad + w, None]
    y1, x1, y2, x2 = max(y, 0), max(x, 0), min(y + ih, h), min(x + iw, w)
    if y2 <= y1 or x2 <= x1:
        return None
    part = item[y1 - y : y2 - y, x1 - x : x2 - x]
    a = part[..., 3:4]
    canvas[y1:y2, x1:x2] = canvas[y1:y2, x1:x2] * (1 - a) + part[..., :3]
    ys, xs = np.nonzero(part[..., 3] > 0.5)
    if not len(xs):
        return None
    return (x1 + xs.min(), y1 + ys.min(), x1 + xs.max() + 1, y1 + ys.max() + 1)


def finish(rng, img: np.ndarray) -> np.ndarray:
    """Light and camera: uneven light, colour cast, softness, noise."""
    h, w = img.shape[:2]
    yy, xx = np.indices((h, w), dtype=np.float32)
    angle = rng.uniform(0, 2 * math.pi)
    ramp = (xx / w - 0.5) * math.cos(angle) + (yy / h - 0.5) * math.sin(angle)
    light = 1 + ramp * rng.uniform(0, 0.45)
    r2 = ((xx / w - 0.5) ** 2 + (yy / h - 0.5) ** 2) * 2
    light *= 1 - r2 * rng.uniform(0, 0.35)
    if rng.random() < 0.25:  # the phone's own shadow at one edge
        blob = np.zeros((h, w), np.float32)
        cx, cy = rng.uniform(0.2, 0.8) * w, rng.choice([-0.1, 1.1]) * h
        cv2.ellipse(
            blob,
            (round(cx), round(cy)),
            (round(w * 0.35), round(h * 0.25)),
            0,
            0,
            360,
            1.0,
            cv2.FILLED,
        )
        light *= 1 - cv2.GaussianBlur(blob, (0, 0), w * 0.08) * rng.uniform(0.15, 0.35)
    img = img * light[..., None] * rng.uniform(0.85, 1.12)
    warm = rng.uniform(-0.05, 0.08)
    img *= np.array([1 + warm, 1, 1 - warm], np.float32)
    sigma = rng.uniform(0, 0.9)
    if sigma > 0.3:
        img = cv2.GaussianBlur(img, (0, 0), sigma)
    if rng.random() < 0.1:  # a little hand shake
        k = int(rng.integers(3, 7))
        kernel = np.zeros((k, k), np.float32)
        kernel[k // 2] = 1 / k
        m = cv2.getRotationMatrix2D((k / 2 - 0.5, k / 2 - 0.5), rng.uniform(0, 180), 1)
        img = cv2.filter2D(img, -1, cv2.warpAffine(kernel, m, (k, k)))
    img = img + rng.normal(0, rng.uniform(0.003, 0.02), img.shape).astype(np.float32)
    return np.clip(img, 0, 1)


def place(rng, boxes: list, iw: int, ih: int, w: int, h: int, near=None) -> tuple | None:
    """A top-left corner for an iw x ih item that doesn't bury another item. At most a fifth of
    the item may hang off the frame (photos cut items off at the edges too)."""
    for _ in range(40):
        if near is not None:
            r = max(iw, ih) * rng.uniform(0.55, 1.3)
            t = rng.uniform(0, 2 * math.pi)
            cx, cy = near[0] + r * math.cos(t), near[1] + r * math.sin(t)
        else:
            cx, cy = rng.uniform(0, w), rng.uniform(0, h)
        cx = min(max(cx, 0.3 * iw), w - 0.3 * iw)
        cy = min(max(cy, 0.3 * ih), h - 0.3 * ih)
        box = (cx - iw / 2, cy - ih / 2, cx + iw / 2, cy + ih / 2)
        if all(overlap_of_smaller(box, other) <= 0.2 for other in boxes):
            return round(box[0]), round(box[1])
    return None


# (w, h): mostly portrait like a phone photo, a little over the 640 px the model trains at.
SHAPES = [(600, 800)] * 3 + [(800, 600), (704, 704)]


def scene(rng, labelled: dict, distractors: list, photos: list[Path], targets: list[str]):
    w, h = SHAPES[rng.integers(len(SHAPES))]
    img = surface(rng, h, w, photos)
    px_per_cm = min(w, h) / rng.uniform(28, 60)  # how much table the frame covers (cm)
    t = rng.uniform(0, 2 * math.pi)
    light = (math.cos(t), math.sin(t))
    classes = sorted(labelled)
    # Foods with few cutouts come up less often, so the same few items aren't seen over and over.
    weights = np.array([min(len(labelled[c]), 15) for c in classes], float)
    weights /= weights.sum()
    groups = 0 if rng.random() < 0.04 else int(rng.choice([1, 2, 3, 4], p=[0.25, 0.35, 0.25, 0.15]))
    plan = []  # (class or None, path, long side px, group)
    for g in range(groups):
        name = classes[rng.choice(len(classes), p=weights)]
        count = int(rng.choice([1, 2, 3, 4, 5], p=[0.4, 0.2, 0.15, 0.13, 0.12]))
        for _ in range(count):
            path = labelled[name][rng.integers(len(labelled[name]))]
            plan.append((name, path, SIZE_CM.get(name, 10) * px_per_cm * rng.uniform(0.8, 1.2), g))
    if distractors and rng.random() < (0.9 if not groups else 0.35):
        for _ in range(rng.integers(1, 3)):
            path = distractors[rng.integers(len(distractors))]
            plan.append((None, path, distractor_size(path) * px_per_cm * rng.uniform(0.8, 1.2), -1))
    plan.sort(key=lambda p: -p[2])  # big things first, so small ones end up on top
    boxes, labels, anchors = [], [], {}
    for name, path, long_side, group in plan:
        long_side = max(long_side, 28)
        item = prepare(rng, path, long_side)
        if item is None:
            continue
        ih, iw = item.shape[:2]
        spot = place(rng, boxes, iw, ih, w, h, anchors.get(group))
        if spot is None:
            continue
        box = paste(img, item, spot[0], spot[1], light, rng)
        if box is None:
            continue
        boxes.append(box)
        anchors.setdefault(group, ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2))
        if name is not None:  # distractors stay unlabelled: the model should learn to ignore them
            labels.append((targets.index(name), box))
    return finish(rng, img), labels, (w, h)


def preview(images: list[tuple[np.ndarray, list]], targets: list[str], path: Path) -> None:
    cell, cols = 320, 4
    rows = math.ceil(len(images) / cols)
    sheet = np.full((rows * cell, cols * cell, 3), 255, np.uint8)
    for i, (img, labels) in enumerate(images):
        bgr = cv2.cvtColor((img * 255).astype(np.uint8), cv2.COLOR_RGB2BGR)
        for cls, (x1, y1, x2, y2) in labels:
            cv2.rectangle(bgr, (int(x1), int(y1)), (int(x2), int(y2)), (0, 0, 255), 2)
            cv2.putText(
                bgr,
                targets[cls],
                (int(x1) + 3, int(y1) + 16),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (0, 0, 255),
                2,
            )
        s = cell / max(bgr.shape[:2])
        small = cv2.resize(bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        r, c = divmod(i, cols)
        sheet[r * cell : r * cell + small.shape[0], c * cell : c * cell + small.shape[1]] = small
    cv2.imwrite(str(path), sheet, [cv2.IMWRITE_JPEG_QUALITY, 85])


def compose(
    cutouts_dir: Path, backgrounds_dir: Path, out_dir: Path, count: int, seed: int, sheet: Path
) -> None:
    targets = load_names(DATA_YAML)
    if not cutouts_dir.is_dir():
        sys.exit(f"No cutouts in {cutouts_dir}: run `synthetic.py cutouts` first.")
    labelled, distractors = load_cutouts(cutouts_dir, targets)
    if not labelled:
        sys.exit(f"No cutouts of our classes in {cutouts_dir}.")
    photos = sorted(p for p in backgrounds_dir.glob("*") if p.suffix.lower() in IMAGE_EXTS)
    print(
        f"{sum(len(v) for v in labelled.values())} cutouts of {len(labelled)} foods, "
        f"{len(distractors)} distractors, {len(photos)} background photos."
    )
    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "train" / "images").mkdir(parents=True)
    (out_dir / "train" / "labels").mkdir(parents=True)
    rng = np.random.default_rng(seed)
    random.seed(seed)
    boxes_per_class = dict.fromkeys(labelled, 0)
    shown = []
    for n in range(count):
        img, labels, (w, h) = scene(rng, labelled, distractors, photos, targets)
        stem = f"synthetic_{seed}_{n:05d}"
        bgr = cv2.cvtColor((img * 255).round().astype(np.uint8), cv2.COLOR_RGB2BGR)
        quality = int(rng.integers(72, 96))
        cv2.imwrite(
            str(out_dir / "train" / "images" / f"{stem}.jpg"),
            bgr,
            [cv2.IMWRITE_JPEG_QUALITY, quality],
        )
        lines = []
        for cls, (x1, y1, x2, y2) in labels:
            lines.append(
                f"{cls} {(x1 + x2) / 2 / w:.6f} {(y1 + y2) / 2 / h:.6f} "
                f"{(x2 - x1) / w:.6f} {(y2 - y1) / h:.6f}"
            )
            boxes_per_class[targets[cls]] += 1
        (out_dir / "train" / "labels" / f"{stem}.txt").write_text(
            "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
        )
        if len(shown) < 16:
            shown.append((img, labels))
        if (n + 1) % 100 == 0:
            print(f"  {n + 1}/{count}")
    names = "\n".join(f"  {i}: {name}" for i, name in enumerate(targets))
    (out_dir / "data.yaml").write_text(
        "# Synthetic top-down photos made by grocery_detector/synthetic.py: real cutouts on drawn\n"
        "# or photographed surfaces. merge_datasets.py puts them in train only.\n"
        f"train: train/images\n\nnames:\n{names}\n",
        encoding="utf-8",
    )
    sheet.parent.mkdir(parents=True, exist_ok=True)
    preview(shown, targets, sheet)
    print(
        f"\n{count} photos in {out_dir}. Boxes per food: "
        + ", ".join(f"{k} {v}" for k, v in sorted(boxes_per_class.items()))
    )
    print(f"Check {sheet}, then upload with upload_synthetic.py.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    cut = sub.add_parser("cutouts", help="cut items out of the downloaded sources")
    cut.add_argument("--sources", type=Path, default=SOURCES_DIR)
    cut.add_argument("--out", type=Path, default=CUTOUTS_DIR)
    cut.add_argument("--only", nargs="*", default=[], help="source folder names to use")
    cut.add_argument("--per-class", type=int, default=60, help="most cutouts per food per source")
    comp = sub.add_parser("compose", help="lay cutouts on surfaces")
    comp.add_argument("--cutouts", type=Path, default=CUTOUTS_DIR)
    comp.add_argument("--backgrounds", type=Path, default=BACKGROUNDS_DIR)
    comp.add_argument("--out", type=Path, default=OUT_DIR)
    comp.add_argument("--count", type=int, default=1000)
    comp.add_argument("--seed", type=int, default=0)
    comp.add_argument("--preview", type=Path, default=SYNTHETIC_DIR / "preview.jpg")
    args = parser.parse_args()
    if args.command == "cutouts":
        make_cutouts(args.sources, args.out, args.only, args.per_class)
    else:
        compose(args.cutouts, args.backgrounds, args.out, args.count, args.seed, args.preview)


if __name__ == "__main__":
    main()
