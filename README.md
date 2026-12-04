# Pantry Pilot

An AI agent that turns a photo of a grocery receipt into a live pantry with estimated best-before dates, then plans meals that use food before it spoils.

COMP 4989 · Group 2 · [Figma wireframes](https://www.figma.com/design/peeNod0Dad1yoZXPdeTokI/PantryPilot-Wireframes) · [Resource links](docs/resources.md)

---

## What's new

**Nov 26**
- **Food is planned before it runs out.** A meal only counts pantry food still within its best-before date on the meal's day (2 days left means today, tomorrow or the day after), so food that expires midweek goes in the earliest meals. A later meal lists it to buy instead. The prompt names what's gone by each day, and the AI's meals are reordered in code so the food that expires first is cooked first, so a plan rarely needs a second try.
- **Every meal card has a photo and says where it came from:** "TheMealDB recipe" or "AI suggestion". AI meals show the Pantry Pilot mark instead of a photo, plus a "Search the web for a recipe like this" link.
- **Grocery list by meal.** Each planned meal lists what it still needs, soonest first; something two meals need is listed once, under the first.
- **Groq without JSON mode.** Groq rejected a whole reply over one bad character; its replies are now read and repaired like the others.

**Nov 21–22**
- **Meal planner, rebuilt around real recipes.** Recipes are picked in code: every item expiring within 2 days is searched on TheMealDB, each recipe gets a score (how urgent the pantry food it uses is, a small bonus for favourite cuisines, minus what you'd have to buy), and each meal slot gets the best recipe that fits it. The LLM only fills the slots no recipe covers. Recipe meals show TheMealDB's own ingredients, steps and photo.
- **Breakfast and lunch from real recipes.** Breakfast slots use TheMealDB's Breakfast category, lunch takes sides and starters (where its soups live), and dinner takes main dishes.
- **Alternatives.** Each meal comes with up to two other recipes for the same slot. Skipping a meal in the swipe deck puts the next one in its place.
- **Small top-up before the shopping trip.** A recipe planned before the trip may need up to 2 missing items, listed first on the grocery list as "before the trip".
- **"Did you finish cooking?"** Done on a planned meal's recipe opens a sheet that lists what the meal takes out of the pantry. You can change the amounts or tick "Used it all up". The meal then leaves the plan.
- **Allergies and diets are never broken.** Meals, alternatives and grocery items that break a rule are dropped before you see them.
- **More reliable LLM replies.** The planner uses each provider's JSON mode, and slightly broken JSON is repaired instead of failing the plan.
- **Deployed on Railway** as three services (`api`, `web`, `notify`). See [Deploying to Railway](#deploying-to-railway).
- **Receipts are read on a Hugging Face Space** when the API has no PyTorch, which is how the deployed app reads real receipts.
- **Receipt reader `receipt_reader_count`** reads Walmart's printed "# ITEMS SOLD" count. Review receipt shows "N of M items read" when lines were missed.

**Nov 19–20**
- **Fix detector boxes on haul photos** (rename, mark wrong, draw a missed food, drag to fit), and share the fixed photos for training.
- **Gemini looks at a haul photo the detector found nothing in** (or when the detector isn't set up on the phone), and its boxes go into the same editor to check.
- **One Scan screen** with a Receipt / Loose items switch, plus **Crop receipt** (drag four corners) before the photo is read.
- **Receipts are read in the background.** A banner says when the receipt is ready, and a push notification is sent if you've left the app.
- **Better receipt lines.** Produce PLUs are named from a list, pet food and footer lines are dropped, the weight of weighed items is saved as the amount, and best-before counts from the receipt's own date.

---

## Contents
1. [How it works](#how-it-works)
2. [What's built and what's a stub](#whats-built-and-whats-a-stub)
3. [Repo tour](#repo-tour)
4. [First-time setup](#first-time-setup)
5. [Running the project day to day](#running-the-project-day-to-day)
6. [web/: the mobile app](#web-the-mobile-app)
7. [api/: the backend and agent](#api-the-backend-and-agent)
8. [ml/: the models we train](#ml-the-models-we-train)
9. [How to do common tasks](#how-to-do-common-tasks)
10. [Testing on your phone](#testing-on-your-phone)
11. [Deploying to Railway](#deploying-to-railway)
12. [Team workflow](#team-workflow)
13. [Troubleshooting](#troubleshooting)
14. [What's next](#whats-next)

---

## How it works

The project has three parts that live in one repo:

```mermaid
flowchart LR
  subgraph web["web/ (phone browser, PWA)"]
    UI[React screens]
  end

  subgraph api["api/ (FastAPI, Python)"]
    R["POST /receipts"]
    P["GET /pantry"]
    M["GET /plan"]
    G["LangGraph agent<br/>planner → critic"]
    LLM["LLM router<br/>Gemini 3.5 Flash → Groq → Ollama"]
    S["Services<br/>Open Food Facts · FoodKeeper · privacy"]
  end

  subgraph ml["ml/ (training only)"]
    D["Donut receipt reader"]
    Y["YOLO26 grocery detector"]
  end

  UI -->|"/api/* via Vite proxy"| R
  UI --> P
  UI --> M
  R --> S
  R -.->|"uses trained weights"| D
  M --> G --> LLM
  Y -.->|"exported to ONNX, runs in the browser"| UI
  UI -->|"labels only"| H["POST /hauls"] --> S
```

**Ingestion (receipt → pantry):**
1. The user takes a photo of the receipt on the **Scan** screen and drags four corners to crop it. The API reads it in the background while the user carries on, and a banner says when it's ready.
2. The **Donut** model we fine-tuned reads each line: code, name, weight, plus the printed item count. It runs in the API when PyTorch is installed, otherwise on a Hugging Face Space.
3. Card numbers and store IDs are stripped out before any LLM sees the text.
4. Each UPC is looked up in **Open Food Facts**. If it isn't found, the LLM decodes the abbreviated name.
5. **USDA FoodKeeper** shelf-life data turns the purchase date into an estimated best-before date. For fast-spoiling items, the app asks for the package date, which overrides the estimate.
6. Loose produce and store-weighed meat have no UPC, so the **YOLO26** detector finds them with the camera instead. (live boxes while you aim, inside a square guide; then a still photo, checked whole and as two overlapping squares so small foods are big enough to find), and only the labels it found go to the API, which adds FoodKeeper best-before dates. When it finds nothing, the photo goes to the API, which asks Gemini for the loose food in it, with boxes the user checks the same way.

**Planning (pantry → meals):**
1. **Recipes first, in code.** TheMealDB is searched for the food that expires soonest, each recipe is scored, and each meal slot in the user's schedule gets the best recipe that fits it.
2. The **planner** (the only LLM step) fills the slots no recipe covers, using the soonest-expiring items first.
3. The **critic** (plain Python rules, no LLM) checks that every ingredient is in the pantry or on the shopping list, that meals before the next shopping trip use only the pantry (plus a small top-up for recipe meals), and that no meal contains an allergen or breaks a diet. If a check fails, the plan goes back to the planner.
4. The user swipes through the suggestions, keeping or skipping each (a skipped meal is replaced by an alternative). When a meal is cooked, the **Cook** sheet takes what it used out of the pantry.
5. The user logs leftover items as *used* or *tossed* in the **Check-in** sheet. *(Planned: those logs trigger a replan, and "tossed" logs shorten that household's future expiry estimates.)*

**The LLM router** tries Gemini 3.5 Flash (through the Gemini API) first, then Groq, then a local Ollama model. Without API keys it only uses Ollama, so development and tests use no API quota.

---

## What's built and what's a stub

The screens, login, pantry, receipt scanning and meal planner work, and the app is deployed on Railway. The receipt reader is fine-tuned but needs more labelled receipts, and the grocery detector runs but isn't trained on our groceries yet. Placeholders are marked `TODO` in the code.

| Piece | Status | Where |
|---|---|---|
| Landing page (desktop + mobile) | ✅ Built from the Figma "Landing page" frames | `web/src/landing/` |
| All 8 wireframe screens, tab bar, routing | ✅ Built. Home, Pantry, Scan, Review receipt, Check-in, Meal plan and Add loose items use the API | `web/src/screens/` |
| Login (Supabase email + password) | ✅ Every `/app` screen needs a signed-in user, and the API checks the token on each request | `web/src/lib/auth.jsx`, `api/app/auth.py` |
| Logos, app icons, UI icons | ✅ Exported from Figma | `web/public/brand/`, `web/public/icons/` |
| PWA (installable, offline, update prompt) | ✅ Working | `web/vite.config.js` |
| Best-before notifications | ✅ In the app, a prompt asks "Throw it away" or "It's still good" for past-date food. With "Notify me" on (Profile tab), a daily Web Push says how many items are past best-before, even with the app closed. The daily job runs as Railway's `notify` cron, or on GitHub Actions once its secrets are set (use one, or each user gets two notifications) | `web/src/components/ExpiredFoodPrompt.jsx`, `web/src/components/NotifySetting.jsx`, `web/public/push-sw.js`, `api/app/notify.py`, `.github/workflows/notify.yml` |
| Design tokens from Figma | ✅ Exact values from the Figma file | `web/src/index.css` |
| API server, endpoints, CORS, config | ✅ Working | `api/app/main.py` |
| Open Food Facts UPC lookup | ✅ Written, not yet called by `/receipts`. Reads Walmart US, Walmart Canada and full 13-digit codes (checked on real receipts); Costco item numbers aren't barcodes and need name decoding. Retries on rate limits and caches answers | `api/app/services/openfoodfacts.py` |
| Privacy scrubber (card numbers, store IDs) | ✅ Written and tested | `api/app/services/privacy.py` |
| LangGraph planner → critic loop | ✅ Recipes are found, scored and given to meal slots in code; the LLM plans only the slots left over, soonest-expiring food first, with an alternative for each meal. The critic checks ingredients, allergens and diets against the real pantry and everyone's saved preferences. Replanning after a check-in isn't built yet | `api/app/agents/`, `api/app/services/recipe_ranking.py`, `api/app/services/recipe_assign.py` |
| Meals screen: swipe deck, alternatives, cooking | ✅ Suggestions open as a swipe deck; skipping a meal brings up the next alternative. Kept meals become the plan (saved on the device) and roll forward each day. Done on a recipe asks "Did you finish cooking …?" and takes the amounts used out of the pantry (`POST /pantry/cook`) | `web/src/screens/MealPlan.jsx`, `web/src/components/SwipeDeck.jsx`, `web/src/components/CookSheet.jsx`, `web/src/lib/mealPlanStore.js`, `api/app/services/measures.py` |
| Shopping trips and grocery list | ✅ A usual shopping day per user, every 1 to 4 weeks, kept up to date by receipts (early, late or missed trips; top-ups in between are ignored), with a picked date or "I went shopping" as overrides. Meals before the trip use only the pantry, and the grocery list for the trip is grouped by meal (soonest first), with an ingredient two meals need listed once | `api/app/services/shopping.py`, `api/app/routers/me.py`, `web/src/screens/MealPlan.jsx` |
| Food preferences (first sign-in prompt + settings) | ✅ Allergies, diets and cuisines saved per user. Allergies and diets are hard rules for the critic, cuisines a hint for the planner | `api/app/routers/me.py`, `web/src/screens/Onboarding.jsx`, `web/src/screens/PersonEditor.jsx` |
| Edit pantry food | ✅ Tap an item on the Pantry tab to change its best-before date or how much is left (grams, mL or a count). Use and Add change the amount by a set step (100 g, 250 mL, 1 by default); saving with none left takes it out as used | `web/src/components/EditItemSheet.jsx`, `web/src/lib/amount.js`, `api/app/routers/pantry.py` |
| Profile tab and household members | ✅ A Profile tab lists you and the other people you cook for, each with their own allergies, diets and cuisines. Every meal plan keeps to everyone's allergies and diets, and leans toward everyone's cuisines. The tab also holds which meals to plan on which days (breakfast, lunch and dinner for each weekday; dinner every day by default), the shopping trip settings, "Notify me" and sign out. Changing someone's rules or the trip forgets the saved meal plan, so Meals asks for a new one | `web/src/screens/Profile.jsx`, `web/src/screens/PersonEditor.jsx`, `web/src/components/ShoppingTrip.jsx`, `web/src/components/MealSchedule.jsx`, `api/app/routers/me.py` |
| LLM router (Gemini 3.5 Flash → Groq → Ollama) | ✅ Used by the planner and receipt name decoding, in each provider's JSON mode; slightly broken JSON is repaired. Response caching isn't built yet | `api/app/llm/router.py`, `api/app/llm/json_reply.py` |
| FoodKeeper expiry estimates | ✅ Uses the USDA data, including freeze suggestions and after-thawing dates. Learning from "tossed" logs isn't built yet | `api/app/services/foodkeeper.py`, `api/data/foodkeeper.json` |
| `/receipts` | ✅ Crops the photo along the user's four corners, reads it with the receipt reader (locally, or on the Hugging Face Space), then Open Food Facts, LLM name decoding and FoodKeeper. Runs in the background (`/receipts/scans`), with a banner and a "receipt ready" push. Without a reader it returns a sample receipt that can't be saved | `api/app/routers/receipts.py`, `api/app/services/receipt_pipeline.py`, `web/src/components/CropReceipt.jsx`, `web/src/lib/receiptScan.js` |
| Pantry database and `/pantry` endpoints | ✅ Working on the team's Supabase Postgres (Alembic migrations, RLS on). Add, edit, freeze, thaw, refreeze and used/tossed logs. Home, Pantry and Check-in share one cached pantry | `api/app/db.py`, `api/app/routers/pantry.py`, `web/src/lib/usePantry.js` |
| Donut receipt reader | 🟡 Fine-tuned on real and synthetic receipts (`receipt_reader_count` on the Drive). On 21 held-out real receipts it reads 147 of 153 items at 85% precision, all weights, and the item count on 19 of 20. Needs 30 to 50 more labelled Walmart receipts to show whether more training helps ([results](ml/receipt_reader/README.md#results-so-far)) | `ml/receipt_reader/`, `api/app/services/receipt_reader.py` |
| YOLO grocery detector | 🟡 Runs live in the browser (ONNX Runtime Web, WebGPU or WebAssembly) on the Add loose items screen, with a photo upload fallback. It's our own trained YOLO26n: 48 classes (meat trays included), trained on 5 Roboflow datasets, synthetic top-down photos and our haul photos (see [ml/README.md](ml/README.md#datasets)). The current model is Anthony's from Nov 25, exported and **committed** in `web/public/models/` (`grocery.onnx`, `grocery.labels.json`), so it works locally and on the deployed site with no setup. To ship a retrained one: `npm run update:detector -- <best.pt>`, then commit and push ([ml/README.md](ml/README.md#put-it-in-the-app)). Only YOLO26 exports load. When it finds nothing, Gemini suggests boxes instead (`POST /hauls/identify`). It still mislabels on crowded photos (a basket of limes as one apple), and its score on `haul_test`, our own held-out photos, isn't measured yet | `ml/grocery_detector/`, `web/src/lib/detector.js`, `api/app/routers/hauls.py`, `api/app/services/haul_vision.py` |
| Add by barcode | ✅ Scan → Barcode reads one product's barcode (EAN-13, UPC-A, EAN-8, UPC-E) on the phone: the browser's `BarcodeDetector` on Chrome/Android, the ZXing WebAssembly ponyfill (`barcode-detector`) on iOS Safari. `GET /products/{code}` looks it up on Open Food Facts (the receipt pipeline's cached lookup) and FoodKeeper, and a pre-filled form (name, amount, storage, best-before) adds it. An unknown code, a blocked camera or a typed number still works | `web/src/screens/ScanBarcode.jsx`, `web/src/lib/barcode.js`, `api/app/routers/products.py`, `api/app/services/products.py` |
| Fixing detections, training photos | ✅ After a haul photo, tap a box to rename it (most likely foods first, then all of them) or mark it wrong, tap where a food was missed to draw a box, and drag boxes to fit. On Add to pantry the photo and its fixed boxes go to the `training_photos` table (on by default; a switch and "Delete my shared photos" on the Profile tab). `python -m app.export_training` writes them out as a YOLO dataset that Roboflow imports, and `--forget-sent` drops the uploaded photos from the database (the boxes stay). With `ROBOFLOW_API_KEY` in `api/.env`, the API sends each photo to the team's Roboflow project itself | `web/src/components/HaulPhotoEditor.jsx`, `api/app/routers/training.py`, `api/app/export_training.py`, `api/app/services/roboflow.py` |
| Recipes (TheMealDB / RecipeNLG) | 🟡 TheMealDB recipes fill most meal slots (free test key), with their own ingredients, amounts, steps and photo. RecipeNLG not started | `api/app/services/mealdb.py` |

---

## Repo tour

```
pantry-pilot-4989/
├── README.md                  ← you are here
├── package.json               root scripts: `npm run dev:all` runs the API and web app together
├── scripts/dev-api.mjs        starts uvicorn with api/.venv's Python (Windows, macOS, Linux)
├── docs/resources.md          all the links: models, datasets, APIs, rate limits
├── .gitignore                 keeps .env, venvs, node_modules, receipts and weights out of git
├── .editorconfig              2-space indent (4 for Python), LF line endings
├── .vscode/extensions.json    recommended VS Code extensions (VS Code offers to install them)
│
├── web/                       ── the phone app (JavaScript) ──
│   ├── index.html             page shell: viewport, theme colour, iOS home-screen tags, font
│   ├── vite.config.js         Vite plugins, PWA manifest, /api proxy, test setup
│   ├── pwa-assets*.config.js  settings for `npm run icons`
│   ├── public/
│   │   ├── brand/             Figma logo SVGs + generated app icons/favicon (the robot!)
│   │   └── icons/             Figma UI icons: tab bar, landing features, install steps
│   └── src/
│       ├── main.jsx           entry point: creates the router, mounts the app
│       ├── routes.jsx         every URL → screen mapping (start here to find a screen)
│       ├── App.jsx            layout for tabbed screens: page + bottom tab bar
│       ├── index.css          Tailwind import + design tokens (@theme)
│       ├── landing/           the public landing page at / (Landing.jsx)
│       ├── screens/           one file per app wireframe (Home.jsx, Pantry.jsx, …)
│       ├── components/        shared UI: Brand (logos), Button, Chip, ItemRow, TabBar, PhoneMockup, …
│       ├── data/mock.js       fake data copied from the wireframes
│       ├── api/client.js      functions that call the backend (reads fall back to mock data)
│       ├── lib/               expiry.js (days left → chip), install.js ("Add to Home Screen"),
│       │                      supabase.js + auth.jsx (login, RequireAuth),
│       │                      onboarding.jsx (RequireOnboarding: first sign-in prompt)
│       └── test/              Vitest tests
│
├── api/                       ── the backend (Python) ──
│   ├── pyproject.toml         dependencies + ruff/pytest settings
│   ├── README.md              backend setup guide
│   ├── .env.example           template for API keys and settings (copy to .env)
│   ├── app/
│   │   ├── main.py            creates the FastAPI app, adds CORS, registers routers, /health
│   │   ├── config.py          reads settings from .env
│   │   ├── models.py          request/response shapes (Pydantic); sent to the app as camelCase JSON
│   │   ├── db.py              pantry database: engine, session dependency, tables
│   │   ├── auth.py            checks the Supabase login token on each request
│   │   ├── seed.py            `python -m app.seed --user <email>` fills a pantry with demo items
│   │   ├── reseed_demo.py     `python -m app.reseed_demo` resets the presentation demo accounts
│   │   ├── notify.py          daily best-before push (`python -m app.notify`)
│   │   ├── export_training.py writes shared haul photos out as a YOLO dataset
│   │   ├── routers/           HTTP endpoints: receipts.py, hauls.py, pantry.py, plan.py, me.py, training.py
│   │   ├── agents/            graph.py (LangGraph loop: planner → critic → maybe replan),
│   │   │                      critic_rules.py (ingredient, allergen and diet checks)
│   │   ├── llm/               router.py (get_llm(): Gemini / Groq / Ollama with fallback),
│   │   │                      json_reply.py (repairs slightly broken JSON)
│   │   └── services/          receipts: receipt_reader.py, receipt_pipeline.py, receipt_codes.py,
│   │                          openfoodfacts.py, name_decode.py, privacy.py · expiry: foodkeeper.py ·
│   │                          meals: mealdb.py, recipe_ranking.py, recipe_assign.py, measures.py,
│   │                          shopping.py · detector: haul.py, roboflow.py
│   ├── migrations/            Alembic database migrations (`alembic upgrade head`)
│   └── tests/                 pytest tests (each test gets its own empty in-memory database)
│
└── ml/                        ── model training (Python, separate venv) ──
    ├── requirements.txt       torch, transformers, ultralytics, …
    ├── receipt_reader/        Donut: try_cord_v2.py baseline + fine-tuning plan
    ├── grocery_detector/      YOLO26: train.py + data.yaml + export_web.py
    ├── data/                  receipts and photos (gitignored, share them on Drive)
    └── weights/               trained models (gitignored)
```

---

## First-time setup

### 1. Install the tools
| Tool | Version | Check with |
|---|---|---|
| [Node.js](https://nodejs.org/) (includes npm) | 24 LTS (22.22+ also works; odd versions like 23 do not) | `node --version` |
| [Python](https://www.python.org/downloads/) | 3.11 or newer (we use 3.13) | `python --version` |
| [Git](https://git-scm.com/) | any recent | `git --version` |
| [Ollama](https://ollama.com/) *(optional)* | any | `ollama --version` |

If you install Ollama, also download a small model: `ollama pull llama3.2`.

### 2. Clone the repo
```bash
git clone https://github.com/snoopryees/pantry-pilot-4989.git
cd pantry-pilot-4989
```
Open the folder in VS Code and accept the prompt to install the recommended extensions: Tailwind IntelliSense, Prettier, Oxc, Python and Ruff.

### Shortcut: one command does steps 3–5
After cloning, from the **repo root**:
```bash
npm start
```
This installs the npm packages, creates `api/.venv` and installs the API packages, copies `api/.env` and `web/.env.local` from their `.example` files if missing, installs the receipt reader's packages (PyTorch, a big download the first time) if a trained model is already in `ml/weights/`, runs `alembic upgrade head`, then starts the API and web app. It is safe to run every time and skips anything already done. Use `npm run start:phone` for the phone (HTTPS) version, or `npm run setup` to catch up without launching anything. All of them start with `git pull --ff-only` (if it can't pull, it warns and carries on; a copy that isn't a git clone skips it). The only manual step is adding the database password to `api/.env` (ask a teammate). The steps below are the same thing done by hand.

### 3. Install the JavaScript packages
From the **repo root**:
```bash
npm install
```
This installs the root helper scripts and then runs `npm install` inside `web/` for you. Running `npm install` inside `web/` yourself also works.

### 4. Set up the API
[api/README.md](api/README.md) has the full guide, with settings and troubleshooting. The short version:
```bash
cd api
python -m venv .venv
```
Activate the virtual environment. **You need to do this in every new terminal before you run API commands.**

| Shell | Command |
|---|---|
| PowerShell | `.venv\Scripts\Activate.ps1` |
| Command Prompt | `.venv\Scripts\activate.bat` |
| Git Bash | `source .venv/Scripts/activate` |
| macOS / Linux | `source .venv/bin/activate` |

Then:
```bash
pip install -e ".[dev]"
```
Copy the settings file: `copy .env.example .env` on Windows, or `cp .env.example .env` on macOS/Linux. Fill in `SUPABASE_URL` and `DATABASE_URL` (ask a teammate for the database password, privately). The LLM keys can stay blank to start. Free keys come from [Groq](https://console.groq.com/keys) and [Google AI Studio](https://aistudio.google.com/apikey). **Never commit `.env`.**

Then bring the database up to date (safe to run any time; it only applies changes that are missing):
```bash
alembic upgrade head
```

### 5. Set up login for the web app
Copy `web/.env.example` to `web/.env.local` and fill in the Supabase project URL and publishable key. Open http://localhost:5173/app, create an account, and optionally fill your pantry with demo food: `python -m app.seed --user you@example.com` (inside `api/`).

### 6. Receipt scanning that reads real receipts (optional)
Without this, scanning still works but shows a **sample receipt** that can't be saved. To read real receipts the API needs the receipt reader (PyTorch + the trained model, about 3.5 GB in all):

If `ml/weights/` already holds a model (such as `receipt_reader_count`), `npm start` and `npm run setup` install the rest for you, so there's nothing to do here. If that fails, the app still starts, with the sample receipt. To add the model:

1. Run `npm run setup` (the same setup as `npm start`, without starting the servers).
2. From the team Drive folder **PantryPilot Receipts**, download the model folder **`receipt_reader_count`** (reads long receipts, the weight of weighed meat and produce, and the receipt's printed item count). Drive gives you a zip; leave it in your Downloads folder.
3. From the repo root:
   ```bash
   npm run setup:reader
   ```
   It installs PyTorch into `api/.venv` (the CUDA build if you have an NVIDIA GPU, otherwise the CPU build), installs the reader's packages (`pip install -e ".[reader]"`), finds the zip in Downloads, unpacks it into `ml/weights/`, and checks that the API can load it. If the zip is somewhere else, give its path: `npm run setup:reader -- "D:\stuff\receipt_reader_long-…-1-001.zip"`. Safe to run again.
4. `npm start` again, then scan a receipt: crop it, carry on using the app, and a banner says when it's read.

On a CPU a short receipt takes a while and a long one a few minutes; a GPU reads one in a few seconds. Review receipt saying "This is a sample receipt" means the API can't see the reader: run `npm run setup:reader` again and restart. How the reader works: [ml/receipt_reader/README.md](ml/receipt_reader/README.md).

### 7. ML (only if you're working on the models)
See [ml/README.md](ml/README.md). It uses its own venv because PyTorch is several GB.

---

## Running the project day to day

### One command (recommended)
From the **repo root**:
```bash
npm run dev:all
```
This starts the API (http://localhost:8000) and the web app (http://localhost:5173) together in one terminal. The output lines are prefixed `[api]` (blue) and `[web]` (green), and **Ctrl+C stops both**. You don't need to activate the venv first, because the script uses `api/.venv` directly. If either server fails to start, the other one is stopped too.

| Root script | Starts |
|---|---|
| `npm start` | Setup (packages, venv, env files, receipt reader if its model is in `ml/weights/`, migrations) + API + web app. Safe to run every time |
| `npm run start:phone` | Same as `npm start`, with the phone HTTPS mode |
| `npm run setup` | The same setup as `npm start`, starting with `git pull`, no servers started |
| `npm run setup:reader` | Receipt reader: PyTorch, its packages and the model weights from the Drive (see [setup step 6](#6-receipt-scanning-that-reads-real-receipts-optional)) |
| `npm run dev:all` | API + web app |
| `npm run dev:api` | API only |
| `npm run dev:web` | web app only |
| `npm run dev:phone` | API + web app, with the web app over HTTPS on your Wi-Fi so a phone can open it and use the camera (see [Testing on your phone](#testing-on-your-phone)) |

### Or two terminals
| Terminal 1: API | Terminal 2: web app |
|---|---|
| `cd api` | `cd web` |
| activate the venv (see above) | |
| `uvicorn app.main:app --reload` | `npm run dev` |
| → http://localhost:8000/docs | → http://localhost:5173 (landing), `/app` (the app) |

- The web app works **without** the API running. Any read that fails falls back to the mock data, and a warning appears in the browser console. The Meals tab is the exception: it needs the API and an LLM, and shows an error otherwise.
- `http://localhost:8000/docs` is FastAPI's interactive page where you can try every endpoint.
- Both servers reload automatically when you save a file.

To see the phone layout on a laptop, open Chrome DevTools (F12) and click the device toolbar icon (Ctrl+Shift+M). Then pick a phone such as the iPhone 12 Pro, which is 390×844 like the wireframes.

---

## web/: the mobile app

**Stack:** [Vite](https://vite.dev/) (dev server and bundler) · [React](https://react.dev/) with plain JavaScript (`.jsx`, no TypeScript) · [React Router](https://reactrouter.com/) · [Tailwind CSS v4](https://tailwindcss.com/) · [vite-plugin-pwa](https://vite-pwa-org.netlify.app/) · [Vitest](https://vitest.dev/) + [Testing Library](https://testing-library.com/)

### Scripts (run inside `web/`)
| Command | What it does |
|---|---|
| `npm run dev` | Dev server at http://localhost:5173 with hot reload |
| `npm run dev:phone` | Same, but over HTTPS on your Wi-Fi so a phone can use the camera |
| `npm run build` | Production build into `dist/`, including the service worker |
| `npm run preview` | Serves the `dist/` build. Use this to test install and offline mode |
| `npm test` | Runs the tests once (`npm run test:watch` keeps re-running them) |
| `npm run lint` | Checks for code problems with [oxlint](https://oxc.rs/) |
| `npm run format` | Formats every file with Prettier and sorts Tailwind classes |
| `npm run icons` | Regenerates the PWA icons + favicon from `public/brand/app-icon*.svg` |

### Screens and routes
The URLs are defined in [src/routes.jsx](web/src/routes.jsx). The **landing page** is at `/`, and the **app** lives under `/app`.

| URL | File | Figma frame | Tab bar? |
|---|---|---|---|
| `/` | `landing/Landing.jsx` | Landing page (desktop + mobile) | — |
| `/app/welcome` | `screens/Splash.jsx` | 00 Splash (the installed app opens here) | no |
| `/app/login` | `screens/Login.jsx` | — (sign in / create account) | no |
| `/app/onboarding` | `screens/Onboarding.jsx` | — (first sign-in prompt: allergies → diet → cuisines) | no |
| `/app` | `screens/Home.jsx` | 01 Home | yes |
| `/app/scan` | `screens/ScanReceipt.jsx` | 02 Scan receipt | no |
| `/app/scan/review` | `screens/ReviewReceipt.jsx` | 03 Review receipt | no |
| `/app/scan/loose` | `screens/AddLooseItems.jsx` | 04 Add loose items | no |
| `/app/pantry` | `screens/Pantry.jsx` | 05 Pantry | yes |
| `/app/meals` | `screens/MealPlan.jsx` | 06 Meal plan | yes |
| `/app/meals/check-in` | `screens/CheckInSheet.jsx` | 07 Check-in (bottom sheet over the meal plan) | yes |
| `/app/profile` | `screens/Profile.jsx` | — (you, household, meal schedule, shopping trip, settings) | yes |
| `/app/profile/you`, `/app/profile/members/:memberId` | `screens/PersonEditor.jsx` | — (one person's allergies, diets, cuisines) | no |

Routes with the tab bar are nested under `<App />`, which renders the page and then the `TabBar`. The check-in sheet is a child route of `/app/meals`, so the meal plan stays visible behind it. Scan receipt and Add loose items are one Scan screen: `ScanModeSwitch` flips between the two URLs. The old `/app/settings/preferences` redirects to `/app/profile/you`.

### Landing page
[src/landing/Landing.jsx](web/src/landing/Landing.jsx) has one function per Figma section: `Nav`, `InstallBanner`, `Hero`, `Stats`, `HowItWorks`, `Install`, `Features`, `MeetCopilot`, `Cta`, `Faq` and `Footer`. It's mobile-first, and the `lg:` classes switch to the desktop layout (1024px and up).
- **Phone mockups are the real screens.** `PhoneMockup` renders `<Home />`, `<ScanReceipt />` and the others at 390×844 and scales them down (0.5, 0.42 and 0.651, like the Figma mockups). If you change a screen, the landing page updates too.
- **The install buttons work.** On Android and desktop Chrome, "Install" and "Add to Home Screen" open the browser's install dialog (see `src/lib/install.js`). On iPhone, where there's no dialog, they scroll to the Safari instructions.
- **The QR codes are real.** They encode `<this site>/app/welcome`, so they point at wherever the site is deployed. In local dev that's `localhost`, which a phone can't open.
- An installed app that opens `/` is redirected to `/app`.

### Brand assets (logos and icons)
Every logo and icon is an SVG **exported from Figma**. Don't redraw or recolour them; re-export from Figma instead.

| File(s) | Figma component | Used in |
|---|---|---|
| `public/brand/mark.svg` | Logo/Mark (the robot) | landing "Meet your co-pilot" |
| `public/brand/mark-reversed.svg`, `hero-mark.svg` | Logo/Mark reversed (hero copy is 12% opacity) | Splash, landing hero |
| `public/brand/mark-small.svg`, `lockup-compact-reversed-mark.svg` | Logo/Mark small (+ reversed) | `LockupCompact` (app header, nav, CTA, footer) |
| `public/brand/app-icon.svg`, `app-icon-small.svg` | Logo/App icon (+ small) | PWA icons, favicon, install banner |
| `public/icons/tab-*.svg` | Tab Bar icons (grey + green active versions) | `TabBar` |
| `public/icons/*.svg` (others) | Landing feature, install-step and menu icons | landing page |

Use the React components in [src/components/Brand.jsx](web/src/components/Brand.jsx): `LogoMark`, `LogoMarkReversed`, `LockupCompact` and `AppIconSmall`. Don't use `<img>` tags directly. Figma's rule is to use the full robot at 120px and up, and the small mark or compact lockup below that.

### Shared components (`src/components/`)
| Component | Use it for |
|---|---|
| `Button` | `variant="primary"` (green) or `"secondary"` (outlined). `to="/app/..."` for a route, `href="#id"` for a plain link. Full width by default; add `className="w-auto!"` for an inline button |
| `Brand` | `LogoMark`, `LogoMarkReversed`, `LockupCompact`, `AppIconSmall` (see [Brand assets](#brand-assets-logos-and-icons)) |
| `PhoneMockup` | Renders any screen inside a scaled phone frame (landing page) |
| `QrCode` | Real QR code in the Figma style (defaults to this site's `/app/welcome`) |
| `Chip` | Expiry badges: `variant="urgent" \| "soon" \| "fresh" \| "neutral"` |
| `ItemRow` | Pantry/receipt list rows: `name`, `note` (grey sub-line), optional `chip` |
| `Screen`, `PageHeader`, `SectionTitle`, `BackLink` | Page shell with safe-area padding, the big page title, section headings and "‹ Back" |
| `TabBar` | Bottom navigation (Home, Pantry, Scan, Meals) with the Figma icons. `active="pantry"` forces a tab on (used by mockups) |
| `BottomSheet` | Slide-up modal with a dimmed background |
| `UpdatePrompt` | "New version ready → Reload" toast, shown when a new build is deployed |
| `SwipeDeck` | The Meals screen's keep/skip cards; a skipped meal shows its next alternative |
| `MealDetails`, `CookSheet` | A meal's recipe page, and the "Did you finish cooking …?" sheet that updates the pantry |
| `CropReceipt`, `ReceiptScanBanner` | Four-corner receipt crop, and the "receipt ready" banner while it's read in the background |
| `HaulPhotoEditor`, `LabelSheet` | Fixing detector boxes on a haul photo, and renaming one |
| `EditItemSheet` | Changing a pantry item's best-before date or amount |
| `MealSchedule`, `ShoppingTrip`, `NotifySetting`, `TrainingSetting` | Profile tab settings |

### Styling with Tailwind
Write styles as classes directly in the JSX, for example `className="rounded-card bg-surface p-4"`. There are no separate CSS files per component.

The Figma colours are defined once in the `@theme` block in [src/index.css](web/src/index.css), and Tailwind turns each one into classes:

| Token | Classes | Used for |
|---|---|---|
| `--color-primary` | `bg-primary`, `text-primary`, `border-primary` | buttons, active tab, links |
| `--color-primary-soft` | `bg-primary-soft` | alert card, critic card |
| `--color-surface` / `--color-canvas` | `bg-surface` / `bg-canvas` | cards / page background |
| `--color-ink` / `--color-ink-muted` / `--color-ink-soft` | `text-ink` / `text-ink-muted` / `text-ink-soft` | main text / app grey text / landing body copy |
| `--color-on-primary-*` | `text-on-primary-muted`, … | light text on brand green |
| `--font-display` | `font-display` | Fredoka SemiBold: the wordmark and landing headings |
| `--color-urgent-*`, `soon-*`, `fresh-*`, `neutral-*` | `bg-urgent-bg text-urgent-fg`, … | expiry chips |
| `--radius-card` / `--radius-row` / `--radius-button` | `rounded-card` / `rounded-row` / `rounded-button` | card, list row and button corners |

To change a colour everywhere, edit it in `index.css`. Don't hard-code hex values in components.

### Expiry colours
[src/lib/expiry.js](web/src/lib/expiry.js) decides which chip to show:

| Days left | Chip |
|---|---|
| 2 or fewer | `urgent` (red) |
| 3 to 4 | `soon` (amber) |
| 5 or more | `fresh` (green) |
| unknown | `neutral` (grey) |

### Data: mock data and the API client
- [src/data/mock.js](web/src/data/mock.js) has the fake pantry, receipt, detections and meal plan, with text copied from the wireframes. Mock dates are relative to today, so the chips always look right.
- [src/api/client.js](web/src/api/client.js) has one function per endpoint, for example `api.startReceiptScan(file, corners)`, `api.getReceiptScan(id)`, `api.uploadReceipt(file, corners)`, `api.lookupHaul(detections)`, `api.getPantry()`, `api.addPantryItems(items)`, `api.updatePantryItem(id, changes)`, `api.freezePantryItem(id)`, `api.logPantryItem(id, outcome)`, `api.getPlan()`, `api.cookPreview(ingredients)`, `api.cook(changes)` and `api.getShopping()`. If a read or receipt upload fails, it returns the mock data instead, so the UI never breaks while the backend is unfinished. The exception is `api.getPlan()`: made-up meals would look like a real plan, so it throws and the Meals screen shows an error with Try again. A mock receipt comes back with `sample: true`, and Review receipt won't save it, so fake items never reach a real pantry. The pantry add, update and log calls throw on failure, so a failed save can't look like it worked.
- Every app screen calls the API. `mock.js` is only the fallback and the landing page's demo data.
- Home, Pantry and Meal plan take a `demo` prop that keeps the mock data, so the landing page mockups never show someone's real pantry. Pantry data is loaded by the `usePantry` hook in `src/lib/usePantry.js`.
- In development, Vite forwards any request to `/api/...` to `http://127.0.0.1:8000/...` (see `server.proxy` in `vite.config.js`). The `/api` prefix is removed, so `/api/plan` reaches the API's `/plan`.

### PWA
- `vite-plugin-pwa` generates the **manifest** (name, icons, colours, portrait, standalone) and a **service worker** that caches the app so it opens offline.
- The service worker is **only active in production builds** (`npm run build && npm run preview`), not in `npm run dev`.
- When a new version is deployed, users get an "update available" toast instead of a silent reload (`registerType: 'prompt'`).
- The app icons and favicon in `public/brand/` are generated from the Figma app icon (see [Update the logo or icons](#update-the-logo-or-icons)).
- The installed app starts at `/app/welcome` (the Splash screen), following the Figma flow Splash → Home.
- **Push notifications:** `public/push-sw.js` (pulled into the generated service worker with `importScripts`) shows the daily best-before notification and opens `/app` when it's tapped. "Notify me" on the Profile tab asks for permission from a tap and saves the device with `POST /me/push`. On iPhone and iPad, push only works in the app added to the Home Screen. Signing out removes the device.

---

## api/: the backend and agent

**Stack:** [FastAPI](https://fastapi.tiangolo.com/) · [Pydantic](https://docs.pydantic.dev/) · [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) · LangChain chat models for Groq, Gemini and Ollama · [httpx](https://www.python-httpx.org/) · pytest · ruff

### Commands (inside `api/`, with the venv activated)
| Command | What it does |
|---|---|
| `uvicorn app.main:app --reload` | Starts the API at http://localhost:8000 (interactive docs at `/docs`) |
| `pytest` | Runs the tests |
| `ruff check .` | Checks for code problems (`ruff check --fix .` fixes most of them) |
| `ruff format .` | Formats the code |
| `python -m app.seed --user <email>` | Fills that user's empty pantry with the demo items from `mock.js` |
| `python -m app.reseed_demo [email]` | Resets the presentation demo accounts (or just that one) to the 23-item demo pantry dated from today, with the demo preferences. Run it the morning of a demo |
| `alembic upgrade head` | Applies any database changes you don't have yet |
| `alembic revision --autogenerate -m "add x"` | After changing a table in `db.py`: writes a migration in `migrations/versions/`. Read it, then `alembic upgrade head` |

### Login and the shared database
The team shares one [Supabase](https://supabase.com/) project for **login** and the **Postgres database**.
- The web app signs in with Supabase (email + password) and sends the access token to the API as `Authorization: Bearer <token>`. [app/auth.py](api/app/auth.py) checks it against Supabase's public keys, and every pantry query is filtered by that user's id. Someone else's item is a 404.
- The browser never reads the database directly. The Data API is switched off and the tables have row-level security on, so the publishable key can't reach them.
- **Everyone uses the same database, so never delete or recreate tables.** Change a table in [app/db.py](api/app/db.py), generate a migration, check it, then push it together with the code. Whoever pulls runs `alembic upgrade head`.
- Alembic is the only thing that changes the schema. Don't edit tables in the Supabase dashboard or add a `supabase/migrations/` folder (the Supabase GitHub integration would apply it), or the two will drift apart.
- The free plan pauses the project after 7 days without use. Unpause it from the Supabase dashboard (check before a demo).

### Endpoints
Everything except `/health` needs a signed-in user and only sees that user's food.

| Method and path | What it does now | What it will do |
|---|---|---|
| `GET /health` | Returns `{"status": "ok"}` | Same |
| `POST /receipts/scans` | Takes `image` (and optional `corners`, the crop) and answers at once (202) with a scan id; the receipt is read in the background. The photo is never stored | Same |
| `GET /receipts/scans/{id}`, `GET /receipts/scans/latest` | The scan's status and, once read, its receipt (same shape as `POST /receipts`). `latest` is the newest one not yet saved or dismissed (204 if none), so the banner comes back after a reload | Same |
| `POST /receipts/scans/{id}/resolve` | Saved or dismissed: stop showing it (204) | Same |
| `POST /receipts` | The same read, synchronous (the app's fallback). Takes an image (form field `image`), returns the receipt the reader read (or a sample receipt, `sample: true`, when the reader isn't installed). Each line has what the pantry needs (`name`, `storage`, `bestBefore`, `source`, `upc`) plus `review`: `"name"` when the code wasn't found, `"date"` when the item spoils fast. `itemsPrinted` is the receipt's printed item count | Same |
| `POST /hauls/identify` | The fallback when the in-browser detector finds nothing: takes a photo (`image`, multipart), shrinks it without EXIF, asks Gemini (`HAUL_VISION_MODELS`, tried in order) for the loose foods in it and returns `{detections: [{id, label, confidence, box}]}` for labels the app knows. The photo isn't kept. 503 without `GEMINI_API_KEY` or when Gemini can't answer | [api/app/routers/hauls.py](api/app/routers/hauls.py) |
| `POST /hauls` | Takes `{detections: [{id, label, confidence}]}` from the in-browser detector or Gemini (never the photo) and returns `{items}`: one pantry item per food (`name`, `storage`, `bestBefore`, `count`, `detectionIds`, `source: "detector"`). Labels that aren't food are left out | Same |
| `GET /pantry` | Lists items still in the pantry, soonest best-before first | Same |
| `POST /pantry` | Adds an item (`name` and `storage` are required). If you send `purchasedOn` without `bestBefore`, the date is estimated from FoodKeeper | Same, and `/receipts` will add items too |
| `POST /pantry/bulk` | Adds a list of items (1 to 200) in one transaction, so a receipt is saved whole or not at all. Dates are estimated the same way as `POST /pantry` | Same |
| `PATCH /pantry/{id}` | Changes only the fields you send. `quantity` and `unit` (`g`, `ml` or `count`) go together: send both, or both as `null` to stop tracking the amount | Same |
| `POST /pantry/{id}/log` | Records `{"outcome": "used" \| "tossed" \| "kept" \| "still_good"}`. Used and tossed items leave the list but stay in the database; `still_good` moves the best-before to tomorrow | Trigger replanning and shorten expiry estimates |
| `POST /pantry/cook/preview` | Takes a meal's `{ingredients: [{name, quantity, unit}]}` and lists what cooking it would take out of the pantry (soonest-expiring match first; staples skipped). Saves nothing | Same |
| `POST /pantry/cook` | Applies the `{changes}` the user kept: takes amounts off, and items brought to nothing leave with a "used" check-in | Same |
| `POST /pantry/{id}/freeze` | Moves an item to the freezer and restarts its best-before from today. `freezerDays` on each item says how long that would keep it, and is empty when freezing isn't a plain yes. A thawed item (`thawed: true`) can be refrozen while it's still within its after-thawing date. It keeps only the freezer time left from its first freeze, and its remaining fridge days are saved for the next thaw | Same |
| `POST /pantry/{id}/thaw` | Moves a frozen item to the fridge. The first thaw gives FoodKeeper's after-thawing time from today. Later thaws give back the fridge days it had left when refrozen, so freeze/thaw cycles never stretch its dates | Same |
| `GET /plan` | Plans meals from the user's pantry with the LLM, keeping to the allergies and diets of everyone in the household (the user and their members) and leaning toward their cuisines. It plans the meals in the user's meal schedule over the next 7 days (today only gets dinner), and each meal has `day`, `meal`, `amounts` and up to two `alternatives`; recipe meals also have TheMealDB's steps and photo. Meals before the next shopping trip use only the pantry, and `groceryList` (what to buy on the trip) is ranked by how soon the food each item helps use expires. 503 if no LLM provider can be reached | Same |
| `GET /me/shopping` | `{shoppingWeekday, shoppingEveryWeeks, shoppingOn, planWithGroceries, nextTrip, tripStatus, lastTrip}`. The next trip is the user's usual weekday (0 is Monday), every 1 to 4 weeks. Food added from a receipt (UPC, PLU or detector items) counts as the trip when it's from no more than 3 days before the trip is due, so shopping early moves the schedule on; earlier receipts are top-ups and don't. If the usual day passes with no trip, `tripStatus` is `overdue` and the trip is assumed for tomorrow. Rules in [app/services/shopping.py](api/app/services/shopping.py) | Same |
| `PUT /me/shopping` | Replaces `{shoppingWeekday, shoppingEveryWeeks, shoppingOn, planWithGroceries}`. `shoppingOn` overrides the usual day until it passes or a trip is recorded, can't be in the past, and `null` goes back to the usual day. With `planWithGroceries` off, every meal uses only the pantry | Same |
| `POST /me/shopping/done` | "I went shopping": records a trip today (for when there's no receipt) and ends any override | Same |
| `GET /me` | `{onboarded, preferences, members}`. `onboarded` is false until the user saves or skips the first sign-in prompt. `preferences` are the user's own; `members` are the other people they cook for, oldest first | Same |
| `GET /me/push/key` | `{publicKey}`: the VAPID key browsers subscribe with. 503 while `VAPID_*` isn't set | Same |
| `POST /me/push` | Saves this device (the browser's `PushSubscription.toJSON()`) for the daily notification. A device already saved for another user moves to this one | Same |
| `DELETE /me/push` | `{endpoint}`: stops notifying that device (only the caller's own) | Same |
| `PUT /me/preferences` | Replaces `{allergies, customAllergies, diets, cuisines}`. Options outside the lists in `models.py` get a 422 | Same |
| `POST /me/members` | Adds a household member `{name, allergies, customAllergies, diets, cuisines}` (201). Up to 12 per account | Same |
| `PUT /me/members/{id}` | Replaces a member's name and preferences. Another account's member is a 404 | Same |
| `DELETE /me/members/{id}` | Removes a member (204) | Same |
| `GET /me/meal-schedule` | `{days}`: which meals to plan each weekday, Monday first, each a list of `breakfast`, `lunch`, `dinner`. Dinner every day until it's saved | Same |
| `PUT /me/meal-schedule` | Replaces `{days}` (7 lists). At least one meal is needed; repeats are dropped and meals sorted | Same |
| `GET /training/settings`, `PUT /training/settings` | Whether this user shares haul photos for training (on by default) | Same |
| `POST /training/photos` | A shrunk haul photo with the user's fixed boxes and the detector's own; re-encoded without EXIF (201) | Same |
| `DELETE /training/photos` | "Delete my shared photos" | Same |

**JSON naming:** Python uses `snake_case` (`best_before`) and the app gets `camelCase` (`bestBefore`). The `ApiModel` base class in [app/models.py](api/app/models.py) handles the conversion. **Keep `models.py` and `web/src/data/mock.js` in the same shape.**

### The agent ([app/agents/graph.py](api/app/agents/graph.py))
```
START → planner → critic ─┬─ no problems ───────────→ END
                          └─ problems (max 3 tries) → planner
```
Before the graph runs, `run_planner` picks recipes in code:
1. **Find.** `find_recipes` ([app/services/mealdb.py](api/app/services/mealdb.py), once per plan, cached, empty when offline) searches TheMealDB for every item expiring within 2 days (at least the 5 soonest, at most 10), plus favourite cuisines, plus the Breakfast category when breakfasts are planned. It takes a random few per item so plans vary.
2. **Filter.** `suitable_recipes` drops recipes that break any household member's allergy or diet; `cover_urgent` keeps one recipe for each urgent food; `diversify` caps each TheMealDB category.
3. **Score.** `score_recipe` ([app/services/recipe_ranking.py](api/app/services/recipe_ranking.py)): urgency of the pantry food it uses, a small cuisine bonus, minus the share you'd have to buy.
4. **Assign.** `assign_recipes` ([app/services/recipe_assign.py](api/app/services/recipe_assign.py)) gives each (day, meal) slot from `plan_slots` the best recipe that fits: breakfast from the Breakfast category, lunch anything but breakfasts and desserts, dinner only main dishes. With groceries off a recipe must be fully covered by the pantry; before the trip it may miss `MAX_TOPUP` (2) items, after it `MAX_MISSING` (8), and `MAX_GROCERIES` (30) for the whole plan. Each recipe is used once, and `spare_recipes` gives each meal up to two alternatives.

Then the graph:
- `planner()`: asks `get_llm()` (JSON mode) only for the slots no recipe covers, telling it which meals recipes already fill, plus one `alternative` and ingredient `measures` per meal. With no slots left the LLM isn't called. `parse_json_object` repairs slightly broken JSON; an unreadable reply goes round again with the reason.
- `critic()`: runs `check_plan` in [app/agents/critic_rules.py](api/app/agents/critic_rules.py), which checks every meal's ingredients against the pantry and shopping list (salt, pepper, sugar and water always count, unless marked as run out) and looks for allergens and diet conflicts (`ALLERGENS`, `DIETS`) with plain Python rules. Any `problems` send the plan back; an alternative that breaks a rule is just dropped. If problems remain after the last try, the plan's `critic` text says it could not be confirmed.
- `to_meal_plan` builds the `MealPlan` in code, so day counts and chip colours always come from the pantry. A recipe meal keeps TheMealDB's own ingredients, steps and photo, and what it still needs goes on the grocery list.

`run_planner(pantry, restrictions, cuisines)` is what `/plan` calls. It leaves out food past its best-before date. `restrictions` (allergies, custom allergies and diets, from `restrictions_for`) are hard rules; `cuisines` are only a hint.

### The LLM router ([app/llm/router.py](api/app/llm/router.py))
`get_llm()` returns a chat model that tries **Gemini (Gemini 3.5 Flash) → Groq → Ollama** in order and falls back to the next one on errors such as rate limits. A provider is skipped when its key in `.env` is empty, or for every cloud provider when `LLM_LOCAL_ONLY=true`. Use it like any LangChain model:
```python
from app.llm.router import get_llm
reply = get_llm().invoke("Decode this receipt abbreviation: GV WHL MLK 4L")
```

### Services ([app/services/](api/app/services/))
| File | Does |
|---|---|
| `openfoodfacts.py` | `await lookup_upc("0055872004004")` returns product info for a full barcode, or `None` if not found. For codes read off a receipt, use `await lookup_receipt_code("007874235191 F")` |
| `receipt_codes.py` | `parse_receipt_code(printed)` strips tax-flag letters, rebuilds the check digit that receipts leave off, and identifies produce, store-weighed and coupon codes |
| `foodkeeper.py` | `estimate_best_before(purchased, storage, opened, package_date, name, categories)`. A package date always wins. Otherwise it matches `name`, then Open Food Facts `categories`, to USDA FoodKeeper and uses the middle of the range. Foods it can't match use a default for that storage. `lookup_shelf_life(...)` also says when FoodKeeper wants the package date, as with milk. `freezer_days(...)` and `thawed_days(...)` drive the freeze suggestion and thawing |
| `privacy.py` | `strip_sensitive(text)` replaces card numbers, auth codes, terminal IDs and phone numbers with `[removed]`. **Call it before sending receipt text to any LLM** |

### Settings (`api/.env`)
| Variable | Meaning |
|---|---|
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Google AI Studio key and model, Gemini 3.5 Flash by default (first choice). `gemma-4-26b-a4b-it` also works |
| `GROQ_API_KEY`, `GROQ_MODEL` | Groq key and model (second choice) |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | Local Ollama (last resort, always available) |
| `LLM_LOCAL_ONLY` | `true` = never call cloud providers |
| `ALLOWED_ORIGINS` | Which web addresses may call the API directly (CORS) |
| `OFF_USER_AGENT` | How we identify ourselves to Open Food Facts (they ask for this) |
| `SUPABASE_URL` | The team's Supabase project. Used to check login tokens. Without it, pantry requests get a 503 |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | Web Push keys, one pair for the whole team (shared privately like the database password). Blank = notifications off. `python -m app.notify --keys` makes a new pair |
| `NOTIFY_TIMEZONE` | Whose "today" the daily notification job uses (default `America/Vancouver`) |
| `DATABASE_URL` | The shared Supabase Postgres (Session pooler string, `postgresql+psycopg://...`). Without it, `api/pantry.db` (SQLite). Either way, run `alembic upgrade head` to create or update the tables |

---

## ml/: the models we train

Full details are in [ml/README.md](ml/README.md) and [ml/receipt_reader/README.md](ml/receipt_reader/README.md). In short:

- **Receipt reader (Donut):** first run `try_cord_v2.py` on our receipts to get a baseline. Then label 30 to 50 receipts in Label Studio, fine-tune, and measure item precision and recall on held-out receipts.
- **Grocery detector (YOLO26n):** start from a Roboflow grocery dataset that has bounding boxes, then add our haul photos, train with `train.py` (starts from `yolo26n.pt`) and put it in the app with `export_web.py`. Steps in [ml/README.md](ml/README.md#grocery-detector-yolo26).
- **Data and weights are never committed.** Put them in `ml/data/` and `ml/weights/` (both gitignored) and share them through the team Drive or Hugging Face Hub. Blur card numbers and loyalty IDs on receipts before you share them.

---

## How to do common tasks

### Add a new screen
1. Create `web/src/screens/MyScreen.jsx` and wrap the content in `<Screen>` (add `withTabBar` if it has the tab bar).
2. Add it to [web/src/routes.jsx](web/src/routes.jsx). Put it inside the `/app` children if it should show the tab bar, or at the top level as `/app/my-screen` if it shouldn't.
3. Link to it with `<Button to="/app/my-screen">` or `<Link to="/app/my-screen">` from `react-router`.
4. Add its path and heading to the list in `web/src/test/routes.test.jsx`.

### Add a new API endpoint
1. Add the request/response shapes to [api/app/models.py](api/app/models.py), subclassing `ApiModel`.
2. Add the route to a file in `api/app/routers/`, or create a new router file and register it in `main.py` with `app.include_router(...)`.
3. Add a function for it in [web/src/api/client.js](web/src/api/client.js).
4. Add a test in `api/tests/`.

### Connect a screen to the API
All the app screens already use the API. For a new screen, start from mock data (`import { pantryItems } from '../data/mock'`) and then switch to real data:
```jsx
import { useEffect, useState } from 'react'
import { api } from '../api/client'

const [items, setItems] = useState([])
useEffect(() => { api.getPantry().then(setItems) }, [])
```
The API sends dates as text (`"2026-11-06"`). `api.getPantry()` turns them into local `Date` objects for you. Don't use `new Date("2026-11-06")` on API dates yourself, because it reads them as UTC and shows the previous day in Canadian timezones.

### Change a colour or spacing token
Edit the `@theme` block in [web/src/index.css](web/src/index.css). Every class that uses the token updates automatically.

### Update the logo or icons
1. Change the component in Figma (Landing page → "Brand (logo components)").
2. Export it as SVG and save it over the matching file in `web/public/brand/` or `web/public/icons/` (see [Brand assets](#brand-assets-logos-and-icons)).
3. If you changed the app icon, run `npm run icons` in `web/` to regenerate the PWA icons and favicon, then commit the new PNGs.

### Add a dependency
- Web: `npm install <package>` inside `web/`, then commit `package.json` **and** `package-lock.json`.
- API: add it to the `dependencies` list in `api/pyproject.toml`, then run `pip install -e ".[dev]"`.
- ML: add it to `ml/requirements.txt`.

---

## Testing on your phone

1. Connect your phone and laptop to the **same Wi-Fi**. Campus Wi-Fi often blocks device-to-device traffic, so a home network or phone hotspot is more reliable.
2. From the **repo root**, run `npm run dev:phone`. It starts the API and the web app together, like `npm run dev:all`, and Vite prints a `Network: https://192.168.x.x:5173` address. (`npm run dev:phone` inside `web/` starts only the web app.)
3. Open that address on your phone. You'll see a certificate warning because the certificate is self-signed. Choose **Advanced → Proceed** in Chrome, or **Show Details → visit this website** in Safari. The app needs HTTPS for camera access.
4. To install it: iOS Safari → Share → **Add to Home Screen**. Android Chrome → ⋮ → **Install app**.

The phone's `/api` requests go through the Vite dev server to the API on the laptop, so the API itself stays on `localhost`.

---

## Deploying to Railway

One Railway project (`pantry-pilot`), three services, all from this GitHub repo on `main`. The database and logins stay on the team's Supabase project.

| Service | What it runs |
|---|---|
| `api` | [api/Dockerfile](api/Dockerfile): FastAPI with uvicorn. `alembic upgrade head` runs before each deploy |
| `web` | [web/Dockerfile](web/Dockerfile): the built PWA served by Caddy ([web/Caddyfile](web/Caddyfile)), which passes `/api/*` to `api` over Railway's private network, without the `/api` prefix, like the dev proxy |
| `notify` | the same API image, running `python -m app.notify` daily at 16:00 UTC (8 or 9 am in Vancouver) |

**Set up (once; `pantry-pilot` is already set up like this):**
1. Create the three services, named `api`, `web` and `notify` (the names matter: `web` refers to `api` by name), and connect each to `snoopryees/pantry-pilot-4989`, branch `main`. Connecting needs a Railway account whose GitHub can see the repo.
2. **Root Directory must be empty (or `/`)** on all three: the Dockerfiles build from the repo root, because the API also needs `ml/grocery_detector/data.yaml`. Railway sometimes fills in `/api` when the repo is connected, and then the build fails with `"/ml/grocery_detector/data.yaml": not found`.
3. Settings (Railway's config files can't be attached to new services, so these are set on each service):

   | Setting | `api` | `web` | `notify` |
   |---|---|---|---|
   | Dockerfile path | `api/Dockerfile` | `web/Dockerfile` | `api/Dockerfile` |
   | Pre-deploy command | `alembic upgrade head` | | |
   | Start command | (the Dockerfile's) | (the Dockerfile's) | `python -m app.notify` |
   | Cron schedule | | | `0 16 * * *` |
   | Health check path | `/health` | `/` | |
   | Restart policy | on failure, 5 tries | on failure, 5 tries | never |
   | Watch paths | `api/**`, `ml/grocery_detector/data.yaml` | `web/**` | `api/**` |

4. Variables (Railway passes a service's variables to its Docker build too, which is how the `VITE_` values reach the web build):

   | Service | Variables |
   |---|---|
   | `api` | `PORT=8000`, and everything you'd put in `api/.env`: `DATABASE_URL`, `SUPABASE_URL`, `GEMINI_API_KEY` and/or `GROQ_API_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`, optionally `ROBOFLOW_API_KEY` |
   | `web` | `API_URL=http://${{api.RAILWAY_PRIVATE_DOMAIN}}:${{api.PORT}}`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` (from `web/.env.example`). `VITE_DETECTOR_MODEL` only to use a model hosted elsewhere |
   | `notify` | `DATABASE_URL`, `SUPABASE_URL`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`, `NOTIFY_TIMEZONE` (or reference the api's, e.g. `${{api.DATABASE_URL}}`) |

5. `web` → Settings → Networking → Generate Domain. Only `web` needs a public address: the app calls `/api` on its own domain, so `api` stays private and there's no CORS to set up.
6. Supabase dashboard → Authentication → URL Configuration: add the `web` domain to the Site URL and Redirect URLs, so sign-up emails link back to it.

Every push to `main` redeploys the services whose files changed (their watch paths).

**What works differently there:**
- **HTTPS is real,** so phones open it without the certificate warning, the camera works, and the landing page's QR codes point at it.
- **Migrations run on deploy,** against the shared database, like `npm start` does. A broken migration fails the deploy and the old version keeps running.
- **The receipt reader runs on a Hugging Face Space, not on Railway:** the image has no torch or model weights (gigabytes, and Railway has no GPU). Put the reader on a free Space with [ml/receipt_reader/space/publish.py](ml/receipt_reader/space/publish.py) (steps in [ml/receipt_reader/README.md](ml/receipt_reader/README.md#on-a-hugging-face-space)), then set `RECEIPT_READER_URL` and `RECEIPT_READER_TOKEN` on `api`. Without them, scans return the sample receipt, which Review receipt won't save.
- **The grocery detector is built in:** `web/public/models/grocery.onnx` and `grocery.labels.json` are committed, so the web image serves them at `/models/`. Caddy sends them with `no-cache` (an unchanged model is a 304) and the service worker revalidates them, so a retrained model pushed with `npm run update:detector` reaches installed apps on their next open.
- **No Ollama:** use the Gemini or Groq keys for meal plans.

Check a build without Railway (needs Docker): `docker build -f api/Dockerfile .` and `docker build -f web/Dockerfile .` from the repo root.

---

## Team workflow

Everyone works directly on `main`.

1. **Pull first:** `git pull`.
2. **Commit small, clear changes:** for example, `git commit -m "Add storage filter to pantry screen"`.
3. **Before you push, check that these pass:**
   - in `web/`: `npm run lint && npm test`
   - in `api/`: `ruff check . && pytest`
4. **Pull again, then push:** `git pull --rebase && git push`. The `--rebase` puts your commits on top of anything teammates pushed in the meantime. If Git reports a conflict, fix the files it lists, run `git add <file>` and then `git rebase --continue`.

Tell the group chat when you're about to change something shared, such as `routes.jsx`, `index.css` or `models.py`, so two people don't edit it at once.

**Never commit:**
- `.env` or API keys
- receipt photos or haul photos (they contain personal and payment info)
- model weights
- `pantry.db` (it holds household data)
- `node_modules/` or `.venv/`

`.gitignore` already blocks these, but double-check `git status` before committing.

**Safety wording:** the app shows *best-before guidance*, never "safe to eat". Keep that wording in any new UI text.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `Activate.ps1 cannot be loaded because running scripts is disabled` | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` in PowerShell once, or use Command Prompt / Git Bash |
| `python` not found, or it opens the Microsoft Store | Reinstall Python with **"Add python.exe to PATH"** ticked, or try `py` instead of `python` |
| `ModuleNotFoundError: No module named 'app'` | Run `uvicorn` / `pytest` from inside `api/`, with the venv activated |
| `dev:all` says `API virtualenv not found` | You haven't created `api/.venv` yet. Do step 4 of [First-time setup](#first-time-setup) |
| `Port 5173 is in use` | Another dev server is running. Close it, or Vite will choose the next free port |
| Console says `[api] using mock data` | The API isn't running, or that endpoint isn't implemented yet. Start `uvicorn` |
| LLM calls fail when no API keys are set | The router falls back to Ollama, so Ollama must be running. Start the Ollama app and run `ollama pull llama3.2` |
| Phone can't reach the dev server | Make sure both devices are on the same network, try a hotspot, and allow Node through Windows Firewall when prompted |
| Changes don't show in `npm run preview` | The service worker is serving the old build. Click **Reload** on the update toast, or in DevTools go to Application → Service Workers → Unregister |
| Tailwind classes have no effect | Check the spelling, and use a token from `index.css` (`bg-primary`, not `bg-green`) |

---

## What's next

Rough order, following the proposal:

1. **Receipt reader.** The pipeline is wired end to end. Next: label 30 to 50 more real Walmart Canada receipts (especially long ones), retrain, and keep the new weights only if they're clearly better ([plan](ml/receipt_reader/README.md#next-training)).
2. **Planner.** Recipe-first planning, alternatives and cooking work. Still to do: replanning after a check-in, shorter estimates from "tossed" logs, RecipeNLG, and a supporter key for TheMealDB before any public release.
3. **Grocery detector.** Train YOLO26n on the merged dataset (`download_datasets.py` → `merge_datasets.py` → `train.py`), add our own haul photos (the only photos like the app's: their Test split is `haul_test`, the score that counts) and the synthetic top-down photos (`synthetic.py`), and export it with `export_web.py`. `ml/README.md` has the steps. A new class goes in `data.yaml`, `LABELS` in `api/app/services/haul.py` and `web/src/data/haulFoods.js`.
4. **Evaluation.** Item precision and recall on held-out receipts are measured (see the status table). Still to do: the share of expiring items each plan uses, and simulated waste with vs. without the agent.
5. **Stretch goal:** a produce freshness classifier.
