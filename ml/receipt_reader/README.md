# Receipt reader (Donut)

Goal: receipt photo → JSON lines with `upc`, `name`, `weight`, `price`, plus `purchase_date`.

## Set it up
The receipts and weights aren't in git (`ml/data/` and `ml/weights/` are gitignored). They're in the team Drive folder **PantryPilot Receipts**.

1. **Make the ml venv** (from `ml/`). For an NVIDIA GPU, install CUDA torch first ([pytorch.org](https://pytorch.org/get-started/locally/)); without a GPU it still runs, just slower.
   ```bash
   python -m venv .venv
   .venv/Scripts/python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128   # GPU only
   .venv/Scripts/python -m pip install -r requirements.txt
   .venv/Scripts/python -c "import torch; print(torch.cuda.is_available())"   # True = GPU in use
   ```
   macOS/Linux: `.venv/bin/python`. `chain_eval.py` runs with the API's venv instead (`../api/.venv`), so set up `api/` too (`npm run setup` from the repo root).
2. **Download the Drive folders** (select them all in Drive → Download gives one zip) and put each one here, relative to `ml/`:

   | Drive folder | Put its files in | Used for |
   |---|---|---|
   | `labelled_public_receipts` | `data/labelled/public_receipts/` | train + validation (`metadata.jsonl` is the labels) |
   | `Nathan receipts` | `data/raw/my_receipts/` | 3 Walmart test receipts, Costco in train (`ground_truth.json`) |
   | `Allen Receipts` | `data/raw/allen_receipts/` | 3 Walmart test receipts (`ground_truth.json`) |
   | `Jonathan Receipts` | `data/raw/jonathan_receipts/` | 13 Walmart test receipts (`ground_truth.json`) |
   | `Anthony Receipts` | `data/raw/anthony_receipts/` | 1 Walmart test receipt (`ground_truth.json`) |
   | `receipt_reader_synth weights … BEST` | `weights/receipt_reader_synth_clean/` | the trained model, all 8 files (~806 MB) |

   **Rename the photos** to the names the labels use (each folder's `ground_truth.json` says so in `_about`):
   - Allen: `IMG_3109.png` → `walmart-allen-1.png`, `IMG_3110.png` → `walmart-allen-2.png`, `IMG_3111.png` → `walmart-allen-3.png`
   - Jonathan: his photos are iPhone `.HEIC`s, so convert each to an upright PNG named as its label says (`source` in `ground_truth.json`; `IMG_4797.HEIC` is `walmart-jonathan-1.png`). Needs `pillow-heif`, in `requirements.txt`:
     ```bash
     .venv/Scripts/python -c "import json; from PIL import Image, ImageOps; from pillow_heif import register_heif_opener as r; r(); d='data/raw/jonathan_receipts/'; [ImageOps.exif_transpose(Image.open(d + v.get('source', 'IMG_4797.HEIC'))).convert('RGB').save(d + k) for k, v in json.load(open(d + 'ground_truth.json')).items() if k.endswith('.png')]"
     ```
     Then delete the `.HEIC`s. The crop boxes in the labels are for the upright PNGs. IMG_4820 (a reshoot of jonathan-1) and IMG_4821 (torn through its codes) have no label.
   - Anthony: `IMG_7310.HEIC` is an iPhone photo too. Convert it the same way to `data/raw/anthony_receipts/walmart-anthony-1.png`.
3. **Make the synthetic receipts and the splits** (no training; ~10 min for the synthetic ones):
   ```bash
   .venv/Scripts/python receipt_reader/synth.py 400
   .venv/Scripts/python receipt_reader/prepare_data.py --synthetic   # -> data/donut/{train,validation,test}
   ```
   Expect `train 430 / validation 2 / test 8`, then "Held-out receipts not found: walmart-on-1079.png". That receipt isn't on the Drive yet; the splits are still written. (`synth.py 400 --long 120` adds 542 tiles of long receipts to train; see [Long receipts as tiles](#long-synthetic-receipts-as-tiles-2026-11-18).)
4. **Check the model works** (reads the 7 test receipts, a few seconds each on a GPU):
   ```bash
   .venv/Scripts/python receipt_reader/baseline.py data/donut/test --model weights/receipt_reader_synth_clean
   .venv/Scripts/python receipt_reader/baseline.py data/donut/test --model weights/receipt_reader_synth_clean --tiles --only allen
   ../api/.venv/Scripts/python receipt_reader/chain_eval.py data/donut/test --predictions predictions-receipt_reader_synth_clean
   .venv/Scripts/python receipt_reader/baseline.py data/donut/test --model weights/receipt_reader_synth_clean --auto
   ../api/.venv/Scripts/python receipt_reader/chain_eval.py data/donut/test --predictions predictions-receipt_reader_synth_clean-auto
   ```
   The scores should match the results sections below: 17 of 51 items read whole (0 of 34 on `walmart-allen-3`), 25 of 34 on it with `--tiles`, and 51 of 51 with `--auto` (36 of 44 food items usable). Those tables predate Anthony's receipt, which adds 4 items (all food): both modes read all 4, and in auto mode all 4 are usable, so expect 21 of 55 whole, 55 of 55 with `--auto` and 40 of 48 food items usable. Very different numbers mean a file is missing or misnamed. Rerunning `prepare_data.py` deletes `data/donut/`, saved predictions included.

## Run it (from `ml/`, with the ml venv)
```bash
python receipt_reader/prepare_data.py                        # -> data/donut/{train,validation,test}
python receipt_reader/baseline.py data/donut/test            # score the CORD model (before)
python receipt_reader/train.py                               # ~10 min on an RTX 2080 Ti
python receipt_reader/baseline.py data/donut/test --model weights/receipt_reader   # after
```
- **Data:** `prepare_data.py` combines `data/labelled/public_receipts/metadata.jsonl` (30 public receipts, Donut `gt_parse` format) with the `ground_truth.json` in each folder of `OWN` (`my_receipts`, `web_receipts`, `allen_receipts`; format in `baseline.py`). The test receipts are fixed in `TEST` so scores stay comparable: every real Walmart Canada receipt we have (see [Bigger test set](#bigger-test-set-long-receipts-break-it-2026-11-17)). Add new receipts to a `ground_truth.json` and rerun it; a new folder also needs a line in `OWN`.
- **Adding a receipt to `ground_truth.json`:** give each line `kind`, `code`, `name`, `price` and `"food": false` for non-food, plus a `"crop": [left, top, right, bottom]` box around the receipt in pixels. Our photos are cropped to that box (it stands in for the scan screen's frame); `--no-crop` keeps them whole.
- **Scoring:** an item counts as read when a predicted line has the right price and a similar name (codes may be in the name). `baseline.py` also works on any folder with a `ground_truth.json`.
- **Weights** go to `ml/weights/receipt_reader/` (gitignored, ~800 MB). Share them through Hugging Face Hub or Drive.

## Results so far
The project's scope is Walmart, so the Walmart rows are the headline (`--only walmart`).

| Held-out receipts | Model | Item recall | Item precision | Codes read exactly |
|---|---|---|---|---|
| 3 Walmart (19 items) | CORD v2, no fine-tuning | 5% | 10% | 0 |
| 3 Walmart (19 items) | Fine-tuned | **95%** | **90%** | 7 of 18 |
| All 6 (37 items) | CORD v2, no fine-tuning | 8% | 20% | 0 |
| All 6 (37 items) | Fine-tuned | 68% | 66% | 8 of 25 |

Fine-tuned = CORD format, 27 training receipts, 40 epochs, best at epoch 18. Only 3 Walmart receipts are held out, so treat the 95% as a rough number until the test set grows.

What we learned:
- **Keep CORD's output format** for now (`train.py --schema cord`, the default): one `menu` line per item, with the printed code after the name (`"TOMATO 057836021900"`). The API can split the code off with a regex.
- **Our own field tokens don't work yet** (`--schema ours`). With 27 receipts the model learned the format but not the reading: every receipt got the same date and it repeated one word to the length limit. Revisit with a few hundred receipts.
- It overfits fast. Validation loss is best around epoch 18 and then rises. More receipts matter more than more epochs.
- **Codes are the weak spot:** the item is found but its code is exact on only 7 of 18 Walmart items, usually off by a digit, two swapped digits or a dropped zero. Walmart doesn't print a real check digit, so a misread code isn't caught: it just becomes a different barcode. On the test receipts none of those matched a real product, but one could.
- Costco (out of scope) reads poorly: 1 of 4 items, with one Costco receipt to train on.

## Whole chain: photo → Donut → code → Open Food Facts
`chain_eval.py` takes `baseline.py`'s saved output through the API's own `parse_receipt_code` and Open Food Facts lookup (run it with the API's venv; answers are cached in `ml/data/off_cache.json`). Not wired into `/receipts` yet.

```bash
python receipt_reader/baseline.py data/donut/test --model weights/receipt_reader --only walmart
../api/.venv/Scripts/python receipt_reader/chain_eval.py data/donut/test --only walmart -v
```

Only **food** items count (the pantry is for food; `--all-items` counts everything). "Usable now" means the right Open Food Facts product, or a produce PLU read exactly; "with name decoding" is every item whose line was read, which the planned LLM name decoding could turn into a pantry item.

| 3 held-out Walmart receipts, 12 food items | |
|---|---|
| Donut finds the line | 11 (92%) |
| Code read exactly | 4 (33%) |
| On Open Food Facts at all (true code) | 7 (58%) |
| Right product found, end to end | 2 (17%) |
| Wrong product found | 0 |
| **Usable now** | **4 (33%)** |
| **Usable with name decoding** | **up to 11 (92%)** |

- **LLM name decoding is the biggest single win:** it lifts usable items from 33% to as much as 92%.
- **Misread codes lose items that OFF has** (oatmeal, Kraft Singles, two Ocean Spray, ham). More Walmart receipts should cut the misreads.
- **The app has to know the code format** (Walmart Canada vs US). CORD output has only item lines, not the header, so it must come from somewhere else (the user's region, or reading the header). `chain_eval.py` uses the file name for now (`FORMATS`).

### Making digits bigger (cropping and tiles)
Donut scales every image to fit 960×1280. Receipts are tall, so the height decides the scale, and cropping the desk off the sides gains only ~7%.
- **Cropping** to the receipt (`crop` boxes, the default in `prepare_data.py`) got both codes on our held-out Walmart Canada receipt exactly right (TOMATO lost a zero before).
- **Tiles** (`baseline.py --tiles`): reading a cropped receipt in overlapping 3:4 tiles scales it by width, about twice the text size. The untrained CORD model then read 3 of 6 codes on our Walmart receipts instead of 2. The fine-tuned model gained nothing and added stray lines at tile edges (it was trained on whole receipts), so tiles stay off.
- **Retraining on cropped photos** (`weights/receipt_reader_cropped`, not shared) scored 3 usable instead of 4. Cropping doesn't touch the public test scans, yet their codes changed between the two runs, so that gap is run-to-run noise. With 3 Walmart test receipts we can't tell an improvement of an item or two from luck. The shared weights stay the main model.

## Synthetic receipts (2026-11-14)
Real Walmart Canada receipts are scarce, so `synth.py` draws Walmart Canada receipts (both layouts and code formats, see `receipt_codes.code_format`) and makes them look like phone photos. The labels are exact because we drew them. They only ever go into training (`prepare_data.py --synthetic`). The test set is now the **4 real Walmart Canada receipts with food**: our 3, plus one found online (`data/raw/web_receipts/`, see its `sources.json`).

```bash
python receipt_reader/synth.py 400 --preview
python receipt_reader/prepare_data.py --synthetic
python receipt_reader/train.py --epochs 10 --out weights/receipt_reader_synth_clean   # ~35 min
```

| 4 real Walmart Canada receipts, 12 food items | Real receipts only | + 400 synthetic |
|---|---|---|
| Line read | 25% | **92%** |
| Code exact | 17% | **83%** |
| Right Open Food Facts product | 17% | **83%** |
| Wrong product | 0 | 1 |
| All 30 items, recall / precision | 17% / 23% | 87% / 90% |

- **No test answers in the generator.** A first run took some code prefixes from the test receipts. With those removed, the result was the same. `synth.py` still uses Walmart's own-brand prefixes (`628915` Great Value, `627735`), which also appear on non-test receipts.
- **A wrong product appeared:** a code read one digit short matched a different product. Before connecting to `/receipts`, accept an Open Food Facts match only when it resembles the receipt name, and treat a code of the wrong length as unread.
- **The test set is small** (30 items, mostly from one receipt), so treat the numbers as a strong direction, not a final score.

## Bigger test set: long receipts break it (2026-11-17)
Allen's 3 and Jonathan's 1 Walmart Canada receipts (Drive: Allen Receipts, Jonathan Receipts) joined the test set as `data/raw/allen_receipts/walmart-allen-{1,2,3}.png` and `data/raw/jonathan_receipts/walmart-jonathan-1.png`, each folder with its own `ground_truth.json`. `chain_eval.py` knows every `walmart-*.png` as `walmart_ca` by name. The test set is now our 3 + Allen's 3 + Jonathan's 1 + `walmart-on-1079.png` from `web_receipts/`, which isn't on the Drive yet, so `prepare_data.py` still builds the splits but ends with "Held-out receipts not found" until someone adds it. The new ones add 45 items: two short ones, one with no food at all (film and trading cards, to check the reader doesn't invent groceries) and a crumpled **34-item** receipt.

Same `receipt_reader_synth_clean` weights, no retraining, 7 receipts / 51 items / 44 food items:

| 44 food items | Whole photo (today) | `--tiles` on the 34-item receipt only |
|---|---|---|
| Line read | 10 (23%) | 35 (80%) |
| Right Open Food Facts product | 6 (14%) | 21 (48%) |
| Wrong product | 1 | 1 |
| **Usable now** | **6 (14%)** | **26 (59%)** |
| Usable with name decoding | up to 23% | up to 80% |

- **Long receipts fail when read whole.** The 34-item receipt is about 5× taller than wide. Donut shrinks it to 1280 px high, so each line is a few pixels tall: it read 0 of 34 items and made up 7 lines. Short receipts are fine (17 of 17 items). On Jonathan's it read every line exactly, but also read the subtotal as an item.
- **Tiles fix it.** Read in tiles, the 34-item receipt gave 25 of 34 lines, every code read exactly, 20 usable and 0 wrong products. On short receipts tiles add 3 to 4 junk lines at the tile edges (the model never trained on partial receipts), so tile only tall photos.
- **The right column is an estimate:** two runs combined by hand after seeing the scores. Nothing picks tiles automatically yet.
- **What tiles still miss on the long receipt:** all 9 unread items are its first 9 lines, so the top tile lost them (check why before retraining). Of the 24 codes read exactly, 15 found the right product and 5 are produce PLUs, but 4 found nothing: an in-store weighed code (persimmon, never on Open Food Facts), two Vienna sausages that aren't on Open Food Facts, and a 13-digit import code (PF corned beef) that Open Food Facts has but the Walmart Canada check-digit rebuild probably mangles. Name decoding would cover the first three.
- `MB FLVR SML` (walmart-allen-3) is labelled food, but it's charged PST, so check it.

## Auto mode: no training, 82% usable (2026-11-17)
`baseline.py --auto` runs `read_auto` (in `try_cord_v2.py`), which is what the app should call:
- **Tiles with half overlap** (`AUTO_OVERLAP = 0.5`). `tile_boxes` reads a receipt whole when it fits one tile, so short receipts are unchanged. On the 34-item receipt, two of the 0.2-overlap tiles near the top of the item list came back empty (it's not just the barcode: a tile started below the barcode came back empty too). With half overlap every line gets two chances.
- **A better join between tiles.** The new tile's first lines are matched against any position in the lines so far (same price, similar text), not just the last 6. That keeps real repeats (two MUSHROOM lines), allows a misread letter in one tile, and handles a tile that misses a line the previous one read.
- **`tidy_lines` drops junk:** lines without a money-shaped price, lines with header or payment words (`AID`, `TC#`, `TERMINAL`, `INTERAC`, `VISA`, `SUBTOTAL`, `ITEMS SOLD`, …), and a line with no barcode whose price is the sum of the lines above it (the subtotal).
- **`receipt_codes.py` (API):** a Walmart Canada code whose last digit isn't 0 or the check digit is now looked up as an imported product's EAN-13 printed without its check digit (PF corned beef `480888701145` → `4808887011456`), unless it starts with 0, which is still a misread.

Same weights, 7 test receipts:

| | Whole photo | `--auto` |
|---|---|---|
| Items read (recall), all 51 | 17 (33%) | **51 (100%)** |
| Lines that are items (precision) | 85% | 94% (the rest are mostly fee and deposit lines) |
| Codes exact, of items read | 7 of 17 | 51 of 51 |
| Food items: right product | 6 of 44 (14%) | 31 of 44 (70%) |
| Food items: wrong product | 1 | 0 |
| **Food items: usable now** | **6 (14%)** | **36 (82%)** |

- The 34-item receipt: 34 of 34 read, 22 right products, 5 produce PLUs, 0 wrong.
- **The 8 unusable food items need name decoding, not better reading:** 5 are in-store weighed codes, never on Open Food Facts (ground pork, pork bellies, persimmon, goat fish, white beans; three of them read with an extra 0), and 3 are products Open Food Facts doesn't have (2 Vienna sausages, `MB FLVR SML`).
- **Caveat:** the join and junk rules were written after looking at these test receipts. They're generic receipt structure, not item-specific, but new receipts are the real check. Label some before trusting 82%.
- `walmart-2`'s broccoli, the old wrong product, now reads exactly in auto mode.

## Long synthetic receipts as tiles (2026-11-18)
`synth.py --long N` draws N long receipts (25 to 45 items, half of them crumpled), cuts each into the tiles `read_auto` reads (`tile_boxes` with `AUTO_OVERLAP`, imported from `try_cord_v2.py`), and photographs each tile. A tile is labelled with only the item lines printed wholly inside it, so a line cut off at the edge belongs to the next tile, and a header or payment tile has no items. The regular receipts come out the same as before for the same seed.

```bash
python receipt_reader/synth.py 400 --long 120     # 400 receipts + 542 tiles, ~15 min
python receipt_reader/prepare_data.py --synthetic # train 973
python receipt_reader/train.py --epochs 10 --out weights/receipt_reader_long   # ~75 min, best epoch 8
```

Scored on the 8 Drive test receipts (our 3, Allen's 3, Jonathan's 1, Anthony's 1), auto mode:

| | `receipt_reader_synth_clean` (shared) | `receipt_reader_long` |
|---|---|---|
| Items read | 55 of 55 | 55 of 55 |
| Food items: right product | 33 of 48 | 32 of 48 |
| Food items: wrong product | 0 | 0 |
| **Food items: usable now** | **40 of 48** | **39 of 48** |

- **A tie.** The one item apart is a dropped digit in one onion code on `walmart-allen-3`. Read whole, the long-trained model still reads 0 of 34 on that receipt (it never saw a whole long receipt, by design). The shared weights stay `receipt_reader_synth_clean`.
- With auto mode already reading every test item, the test set can't show a gain from training. More real receipts come first.

## Tiles that looked empty, and the join (2026-11-19)
A phone photo of `walmart-allen-3`, cropped in the app and read with `receipt_reader_synth_clean`, came back with 25 of 34 lines: the 9 from GV PMOZZ to TOMATO HH were missing. Two middle tiles *were* read correctly, but the model answered with the lines themselves (`[{"nm", "price"}, ...]`) instead of `{"menu": [...]}`, and `_menu_lines` only looked under `"menu"`. Fixed in `try_cord_v2.py`:
- **`_menu_lines`** keeps bare line dicts too.
- **`_join`** (was `_overlap`): with those lines back, tile 2 had read PERSIMMON twice, and that one stutter made the old "match all the way to the end" rule fail, so 11 lines were added twice. The join now allows up to 2 lines that one tile has and the other doesn't; a line that repeats the one before it is a stutter and is kept once, anything else was missed by one tile and is kept. An exact run is tried first, so real repeats (2× MUSHROOM, 2× VIENNA SAUS) stay.
- **`_same_line`** compares code and name separately when both lines have a code: GV PMOZZ `627735276330` and GV 3CHS BLD `627735276440` (both $4.98, next to each other) used to count as the same line through the shared digits.
- **`find_date`**: `read_auto` also returns the receipt's date (the first `MM/DD/YY` in the raw lines, before `tidy_lines` drops the footer), and the API counts best-before dates from it. The model reads the footer unreliably (the date on 3 of 6 slightly different crops of this receipt: it often stops after `AUTH #`), so when it's missing the API falls back to the scan day.
- `NOT_ITEM` also drops `PIN`, `VERIFIED`, `PURCHASE`, `RECORD` and `THANK` lines.

Same photo after the fix: 34 of 34 lines, no duplicates, both real repeats kept.

## Synthetic test set and weights (2026-11-19)
The real test set (8 receipts, one with 34 of the 55 items) can't tell models apart, and we can't collect hundreds of real receipts. The job is mostly reading printed codes, so the test set now adds held-out synthetic receipts to the real ones:

```bash
python receipt_reader/synth.py 400 --long 120                 # training receipts (now with weights)
python receipt_reader/synth.py 0 --test 200                   # -> data/synthetic_test/, never trained on
python receipt_reader/prepare_data.py --synthetic --synthetic-test
python receipt_reader/train.py --epochs 10 --out weights/receipt_reader_weights
python receipt_reader/baseline.py data/donut/test --model weights/receipt_reader_weights --auto
```

- **Held out properly:** `--test` uses its own seed (`TEST_SEED`), fonts the training receipts never use (`TEST_FONTS`) and product names they never use (`TEST_FOODS`), and whole receipts of every length. Names from the real test receipts (GROUND PK, PK BELLIES…) are never generated.
- **Scored apart:** `baseline.py` prints a *Real* and a *Synthetic* summary, plus weights read exactly and the receipt date. Run `chain_eval.py` with `--only walmart`: synthetic codes aren't real products.
- **Weights:** weighed produce and in-store weighed meat (2xxxxx codes) keep `"weight": "0.896 kg @ $8.11 /kg"` in the labels, and `train.py` writes it as CORD's `cnt` ("0.896 kg") and `unitprice` ("8.11"), which the CORD tokenizer already has. Real receipts' `ground_truth.json` can carry `weight` too: `walmart-allen-3` now has its 6. The API saves a weight as grams only when kg × $/kg matches the price within 2¢.
- **First check, current `synth_clean` weights, 6 synthetic test receipts:** recall 99% (174/176), codes 166/174, precision 70% (fee lines and lines read twice where tiles overlap), weights 0/34 (never taught), dates 0/6.
- `synth.py 400 --long 120` no longer makes the same receipts as before for the same seed (weighed meat and pet food lines are new), so retrain rather than mixing old and new data. torch and transformers are now imported inside `load_model` / `read_receipt`, so the API's tests (`api/tests/test_receipt_tiles.py`) run these helpers without torch.
- Open Food Facts can take 25 s or more per lookup, longer than the API client's 10 s timeout. If `chain_eval.py` fails with `ReadTimeout`, rerun it: answers are cached, so each run gets further.

## Item count, and dates tried (2026-11-21)
The test set now has 21 real receipts (153 items), with 12 of Jonathan's. `train.py` puts Walmart's "# ITEMS SOLD N" in the labels as a first menu line with no price (no new tokens), and `synth.py` prints it with the right count (fee and deposit lines left out). `read_auto` keeps it out of the tile join and returns it as `items_sold`; the API passes it on as `itemsPrinted`.

```bash
python receipt_reader/train.py --epochs 10 --out weights/receipt_reader_count   # ~110 min, best epoch 8
```

| Real (21 receipts) | `receipt_reader_weights` | `receipt_reader_count` |
| --- | --- | --- |
| Recall | 145/153 | 147/153 |
| Precision | 85% | 85% |
| Codes read | 137 | 140 |
| Weights exact | 14/14 | 14/14 |
| Item count right | none | 19/20 |
| Food end to end (124): codes exact, usable | 118, 98 | 120, 99 |

- **Dates didn't work.** A version with the footer date as a last line (`as_cord(..., dates=True)`) read the date on 6 of 21 real receipts, looped (Corn Flakes 23 times on jonathan-10) and fell to 56% precision. Dates are off; "Bought on" covers it.
- **Loop guards** (`try_cord_v2.py`): `drop_loops` cuts a run of more than 4 lines with the same code to one, and when two tiles start the same but then disagree by more than 2 lines (one tile looped: 7 milk/fee/deposit groups where the receipt has 5), `_join` keeps the newer tile's reading instead of adding it whole. Before that fix the count model's precision was 76%. A phone-style crop of jonathan-5 (narrower, so 8 tiles) showed one more case: a tile whose cut-off top line was misread as a product ("CABBAGE GRN") didn't line up at all and was added whole (50 items for 41). `_join` now drops up to 2 unmatched lines at the top of a tile, as a last resort; it reads 41 of 41, and the test-set scores are unchanged. `NOT_ITEM` also drops `MGR` and `REPRINT` header lines.

## On a Hugging Face Space

The deployed API (Railway) has no torch, so it reads receipts on a Hugging Face Space instead: [space/](space/) is a small FastAPI app (Docker, free CPU tier: 2 vCPUs, 16 GB) that loads the weights from a model repo and answers `POST /read` with `read_auto`'s result. The API crops the photo, sends it, and turns the answer into lines exactly as when it reads locally. Any copy of the API reads there when `RECEIPT_READER_URL` is set, a laptop included.

1. Make a Hugging Face token that can write (huggingface.co → Settings → Access Tokens), and a fine-grained **read-only** one for the weights repo.
2. From `ml/` with its venv (`pip install huggingface_hub` if it's missing): `hf auth login`, then
   ```bash
   python receipt_reader/space/publish.py --space <you>/pantry-receipt-reader \
       --model-repo <you>/pantry-receipt-reader-weights --weights weights/receipt_reader_count \
       --hf-read-token <the read-only token>
   ```
   It uploads the weights to a **private** model repo, creates the **public** Space with `READER_TOKEN` (a password it makes up), `MODEL_REPO` and `HF_TOKEN` set, uploads `app.py`, `Dockerfile`, `requirements.txt`, `README.md` and a copy of `try_cord_v2.py`, and prints the two API settings.
3. Set `RECEIPT_READER_URL` (`https://<you>-pantry-receipt-reader.hf.space`) and `RECEIPT_READER_TOKEN` on the API: Railway → `api` → Variables, or `api/.env`.

The first build takes a few minutes; `GET /` on the Space says `"ready": true` once the model has loaded. To change the Space, edit `space/` (or `try_cord_v2.py`) and run `publish.py` again without `--weights`.

**What to expect:** a short receipt in about 10–20 s on the 2 CPUs and a long one in a minute or more (the app reads in the background, so the user gets the "receipt ready" banner). A free Space sleeps after about two days unused; the API wakes it when it starts and retries for up to 5 minutes while it wakes (`REMOTE_WAKE_WINDOW`), and a scan only counts as lost after 10 minutes (`STALE_AFTER`). The photo goes to Hugging Face's servers, cropped to the receipt, and only callers with `READER_TOKEN` can use the Space.

## Next (training)
1. **Label more real Walmart Canada receipts** (30 to 50) in a `ground_truth.json` or [Label Studio](https://labelstud.io/) exported to `gt_parse`, especially long ones. Black out card numbers and the TC# first. Every new receipt goes in test or train, never both. Auto mode already reads every test item, so the test set is too small to show whether training helps.
2. **Then retrain and compare** with `--long` tiles in the mix (above): train to a new folder, score with `baseline.py --auto` and `chain_eval.py`, and replace the shared weights only if **usable now** is clearly better. Upload a new folder to the Drive with a `README.txt` saying what changed.

## Next (app)
1. Run the model inside `POST /receipts` with `read_auto` (tiles when tall, junk dropped), falling back to the sample receipt when the weights aren't there.
2. Accept an Open Food Facts match only when it resembles the receipt name, and treat a code of the wrong length as unread (in-store weighed codes read with an extra 0 are the usual case).
3. Name decoding with an LLM for items Open Food Facts doesn't have: **built** as `api/app/services/name_decode.py` (`decode_names`), not wired into `/receipts` yet. On the 8 unusable test-set food items it gave 7 sensible names (ground pork, pork belly, persimmon, goatfish, white beans, vienna sausages, yellow onion) and left `MB FLVR SML` undecoded rather than guess.

## Links
- Model: https://huggingface.co/naver-clova-ix/donut-base-finetuned-cord-v2
- Base: https://huggingface.co/naver-clova-ix/donut-base
- CORD v2: https://huggingface.co/datasets/naver-clova-ix/cord-v2
- Donut repo: https://github.com/clovaai/donut
