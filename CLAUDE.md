# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Pantry Pilot: a receipt photo becomes a pantry with estimated best-before dates, and an agent plans meals that use food before it spoils. It is a monorepo with three parts: `web/` (React PWA), `api/` (FastAPI + LangGraph) and `ml/` (training scripts only, with their own venv). [README.md](README.md) is the full reference. Its "What's built and what's a stub" table shows which pieces are still placeholders (look for `TODO` in the code).

## Commands

From the repo root:
- `npm install`: installs root scripts and then `web/` (via `postinstall`)
- `npm start`: one-command setup and run (`scripts/start.mjs`): `git pull --ff-only`, npm install, creates `api/.venv` and pip installs, copies the env files, `alembic upgrade head`, then `dev:all`. `npm run start:phone` and `npm run setup` (no servers) are variants.
- `npm run dev:all`: API on :8000 and web on :5173 together. `dev:api` / `dev:web` start one. `dev:api` runs `api/.venv`'s Python directly, so the venv does not need activating.

In `web/`:
- `npm run dev`, `npm run build`, `npm run preview` (the service worker only runs in build/preview)
- `npm test` (Vitest, runs once). One file: `npx vitest run src/test/routes.test.jsx`. One test: add `-t "name"`.
- `npm run lint` (oxlint), `npm run format` (Prettier + Tailwind class sorting)

In `api/` (venv at `api/.venv`; on Windows use `.venv/Scripts/python -m <tool>` if it isn't activated):
- `uvicorn app.main:app --reload`
- `pytest`. One test: `pytest tests/test_pantry.py::test_name`
- `ruff check .` (`--fix`), `ruff format .` (line length 100, py311)
- `alembic upgrade head` (run after every pull) / `alembic revision --autogenerate -m "..."` (after changing a table in `app/db.py`; read the generated file before upgrading). Must run from `api/`, where `alembic.ini` is.
- `python -m app.seed --user <email>`: adds demo items to that user's empty pantry (looks the email up in Supabase's `auth.users`, so the user must have signed up)

Env files (gitignored): `api/.env` from `api/.env.example` (fill in the database password in `DATABASE_URL`, no brackets) and `web/.env.local` from `web/.env.example` (complete as committed). Restart the servers after changing them.

Before pushing, `npm run lint && npm test` (web) and `ruff check . && pytest` (api) must pass. Commits use Conventional Commits with a scope, e.g. `feat(api): ...`, `style(web): ...`. Everyone works on `main`. Don't add `Co-Authored-By: Claude` or "Generated with Claude Code" lines to commits or PRs.

## Architecture

**Web → API wiring.** The web app calls `/api/*`. In dev and preview, Vite proxies that to `localhost:8000` and **strips the `/api` prefix**, so `/api/plan` reaches `/plan` (`web/vite.config.js`). `VITE_API_BASE` overrides the base. All calls go through `web/src/api/client.js`:
- Reads (`getPantry`, `uploadReceipt`) fall back to `web/src/data/mock.js` on any failure, so the UI works with no backend running. `getPlan` has **no** mock fallback (made-up meals would look like a real plan): a failure shows an error with Try again on the Meals screen. A mock receipt is marked `sample: true` and Review receipt refuses to save it, so fake items never reach a real pantry.
- Writes (add/bulk add/update/freeze/thaw/log) throw on failure and have **no** mock fallback, so a failed save never looks like it worked.
- API dates are `"YYYY-MM-DD"` strings. The client turns them into local `Date`s (`localDate`). Never use `new Date("YYYY-MM-DD")` on them, because it parses as UTC and shows the previous day in Canadian timezones.

**Shared data shape.** `api/app/models.py` subclasses `ApiModel`, which turns snake_case fields into camelCase JSON. Keep `models.py` and `web/src/data/mock.js` the same shape, because the mock data stands in for real responses.

**Screens.** `web/src/routes.jsx` maps every URL. The landing page is at `/` and the app is under `/app`. Routes nested under `<App />` get the `TabBar`. The check-in sheet is a child route of `/app/meals`. The landing page's `PhoneMockup` renders the **real** screen components, so a change to a screen also changes the landing page. Home and Pantry take a `demo` prop (passed through `usePantry({ demo })`) so mockups always show mock data, never a real pantry. Adding a route means also adding its path and heading to `web/src/test/routes.test.jsx`.

**Styling.** Tailwind v4. The Figma design tokens (colours, radii, fonts) are defined once in the `@theme` block of `web/src/index.css`. Use token classes (`bg-primary`, `rounded-card`); don't hard-code hex values. Brand SVGs in `web/public/brand` and `web/public/icons` are exported from Figma. Don't redraw them, and use the `Brand.jsx` components rather than `<img>`.

**Login (Supabase).** The web app signs in with supabase-js (email + password) and uses Supabase **only for auth**: the project's Data API is switched off, so never query tables from the browser. All data goes through FastAPI. `web/src/lib/auth.jsx` has `AuthProvider` (the root route element) and `RequireAuth` (a layout route around every `/app/*` screen except `/app/welcome` and `/app/login`). Inside `RequireAuth`, `RequireOnboarding` (`lib/onboarding.jsx`) wraps every screen except `/app/onboarding`: if `GET /me` says `onboarded: false` (no `user_preferences` row yet), it redirects to the first sign-in prompt (allergies → diet → cuisines). Skipping saves empty preferences. The Profile tab (`/app/profile`) edits them later and adds household members (`household_members` table), each with their own preferences; `/plan` combines everyone's with `load_household_preferences`, so any member's allergy or diet is a rule for every meal. The Profile tab also holds the weekly meal schedule (`MealSchedule.jsx`, `/me/meal-schedule`: which of breakfast, lunch and dinner to plan on each weekday, dinner every day by default; `plan_slots` in `graph.py` turns it into the (day, meal) slots the planner fills, and `to_meal_plan` drops meals outside them), the shopping trip settings (`ShoppingTrip.jsx`), "Notify me" and sign out; changing a person's rules or the trip calls `forgetPlan` so Meals asks for a new plan. The option values in `web/src/data/preferences.js` must match the `Allergy`/`Diet`/`Cuisine` Literals in `models.py`. `useAuth()` and `signOut()` live in `lib/authContext.js` (kept apart so Fast Refresh works). `client.js` sends `Authorization: Bearer <access token>`. On a 401 it signs out locally and throws `AuthError`, which `withMock` rethrows, so a logged-out user is sent to login instead of seeing mock food. Web tests mock `src/lib/supabase.js` with `src/test/fakeSupabase.js` (starts signed in, `signOutForTest()`), so protected screens render after a tick: use `findBy*`.

**API.** `app/main.py` registers routers from `app/routers/`. `app/auth.py` verifies the Supabase JWT against the project's JWKS (`SUPABASE_URL`, ES256/RS256, audience `authenticated`) and gives routes `UserDep` (the user id). Every pantry query filters on `PantryItemRow.user_id`. Another user's item is a 404, not a 403. Without `SUPABASE_URL`, protected routes return 503 (fail closed). `app/db.py` holds the SQLAlchemy engine, the `get_session` dependency and the tables. Used and tossed pantry items keep their row with `removed_at` set, and each check-in is an `ItemLogRow`. **The team shares one Supabase Postgres** (`DATABASE_URL`, Session pooler, `postgresql+psycopg://`), so never drop or recreate tables. Schema changes go through Alembic (`api/migrations/`, env reads `app.db.engine`), and Postgres tables get RLS enabled in the migration because Supabase's Data API must not expose them. `tests/conftest.py` autouse-overrides `get_session` with a fresh in-memory SQLite database (via `create_all`) and `get_current_user_id` with `TEST_USER` for every test. Use `sign_in_as(id)` / `sign_out()` from conftest to test other users or the real token check.

**Expiry estimates.** `app/services/foodkeeper.py` uses `api/data/foodkeeper.json` (USDA FoodKeeper). A package date always wins. Otherwise it matches the item name, then the Open Food Facts categories, and uses the middle of the range, with a per-storage default when nothing matches. It also drives the freeze suggestion (`freezer_days`) and the thaw reset. A thawed item can be refrozen while it's within its after-thawing date, but freezing pauses its clocks instead of restarting them: freezer time counts from `frozen_on` (the first freeze), and the next thaw gives back `thawed_days_left`.

**Agent.** `app/agents/graph.py` is a LangGraph loop: planner → critic → back to the planner if there are problems (max 3 tries). The planner is the only LLM step: it ranks the pantry by days to expiry, offers recipe ideas from TheMealDB (`app/services/mealdb.py`, fetched once per plan, cached, and empty when offline), asks `get_llm()` for JSON (`DraftPlan`), and builds the `MealPlan` in code, so day counts and chip colours always come from the pantry, never from the LLM. An unreadable reply is retried with the reason. If no LLM can be reached, `/plan` returns a 503 with a plain message and logs the cause. Tests never call a real LLM or TheMealDB: autouse fixtures in `conftest.py` refuse, so tests patch in `FakeListChatModel`. The critic is plain Python (`critic_rules.check_plan`, no LLM): it checks that every meal ingredient is in the pantry or shopping list and that no meal has an allergen or breaks a diet (`ALLERGENS`, `DIETS`; a test makes sure every option in `models.py` has a rule). `/plan` loads the user's saved preferences and calls `run_planner(pantry, restrictions, cuisines)`: restrictions are hard rules for the critic, while cuisines are only a hint for the planner. `find_recipes` ranks recipes that use pantry food first, then favourite cuisines (`areas_for` maps app cuisines to TheMealDB areas), and `suitable_recipes` drops any that break an allergy or diet before the list is cut, so the LLM never sees them. A meal built from an offered recipe (`recipe_id`) gets its photo and TheMealDB's steps; the LLM's own steps are checked by the critic too.

**Meals screen.** The API's suggestions open as a swipe deck (`SwipeDeck.jsx`), and the accepted meals become the plan, saved per user in `localStorage` by `lib/mealPlanStore.js` with the day it was made. On a later day `rollForward` drops past meals and rebuilds the day labels and chips from each chip's `daysLeft`; once every meal is past, new suggestions are fetched. Suggestions mid-swipe are kept for the same day.

**LLM router.** `app/llm/router.get_llm()` returns a LangChain chat model with fallback Gemini (Gemma 4 26B) → Groq → Ollama. A provider without a key is skipped, and `LLM_LOCAL_ONLY=true` skips all cloud providers. Gemma 4 returns its reasoning alongside the answer, so `response.content` is a list: read replies with `response.text`. Settings come from `api/.env` through `app/config.py` (`get_settings()` is cached). LLM keys are optional, but running the app needs `SUPABASE_URL` and `DATABASE_URL`. The tests need no keys and never touch the network or Supabase.

**Receipt pipeline (mostly a stub).** `POST /receipts` returns fixed data. The planned flow is Donut (ml/) → `privacy.strip_sensitive` → `openfoodfacts.lookup_receipt_code` (which uses `receipt_codes.parse_receipt_code` to rebuild check digits and flag PLU, weighed and coupon codes; pass the format from `detect_receipt_format`, because Walmart Canada prints a 0 for the check digit and Costco prints its own item numbers, which need name decoding instead; lookups retry on 429 and are cached) → FoodKeeper. **Always run `strip_sensitive` on receipt text before it goes to any LLM.**

## Project rules

- UI text says *best-before guidance*, never "safe to eat".
- Never commit `.env`, `web/.env.local`, the database password, `pantry.db`, receipt or haul photos, or `ml/` data and weights (all gitignored).
- `.editorconfig`: LF endings, 2-space indent (4 for Python).
