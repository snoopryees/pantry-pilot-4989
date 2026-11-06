# Pantry Pilot

An AI agent that turns a grocery receipt into a live pantry and plans meals that use food before it spoils.
COMP 4989, Group 9. [Figma wireframes](https://www.figma.com/design/peeNod0Dad1yoZXPdeTokI/PantryPilot-Wireframes) · [Resources](docs/resources.md)

## Repo map

| Folder | What | Stack |
|---|---|---|
| [web/](web/) | Mobile web app (installable PWA) | Vite, React (JSX), React Router, Tailwind CSS v4, vite-plugin-pwa |
| [api/](api/) | Backend: ingestion, pantry, planning agent | FastAPI, LangGraph, Groq → Gemini → Ollama |
| [ml/](ml/) | Models we train | Donut (receipts), YOLO (loose groceries) |
| [docs/](docs/) | Proposal resources and links | |

## Prerequisites
- Node 20.19+ (we use Node 24) and npm
- Python 3.11+ (we use 3.13)
- Optional: [Ollama](https://ollama.com/) for local LLM calls (`ollama pull llama3.2`)

## Quick start

### Web app
```bash
cd web
npm install
npm run dev          # http://localhost:5173
```

| Script | Does |
|---|---|
| `npm run dev` | Dev server with hot reload. Proxies `/api/*` to `localhost:8000` |
| `npm run dev:phone` | Same, over HTTPS on your LAN so a phone can use the camera (see below) |
| `npm run build` / `npm run preview` | Production build with the service worker, then serve it |
| `npm test` | Vitest + Testing Library |
| `npm run lint` / `npm run format` | oxlint / Prettier (sorts Tailwind classes) |
| `npm run icons` | Regenerate the PWA icons from `public/logo.svg` |

The design tokens from Figma (colors, chip variants, radii) live in the `@theme` block in [web/src/index.css](web/src/index.css). Use them as Tailwind classes, e.g. `bg-primary`, `text-urgent-fg`, `rounded-card`.

### API
```bash
cd api
python -m venv .venv
.venv\Scripts\activate             # macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
copy .env.example .env             # macOS/Linux: cp; then add your keys
uvicorn app.main:app --reload      # http://localhost:8000/docs
pytest
```
With no API keys, or with `LLM_LOCAL_ONLY=true`, the LLM router only uses local Ollama.

### ML
See [ml/README.md](ml/README.md). It has its own venv because torch is large.

## Testing on a phone
1. Connect the phone and the laptop to the same Wi-Fi.
2. Run `npm run dev:phone` in `web/`. Vite prints a `https://192.168.x.x:5173` URL.
3. Open that URL on the phone and accept the self-signed certificate warning. HTTPS is needed for camera access.
4. Use **Add to Home Screen** (iOS Safari: Share menu; Android Chrome: ⋮ menu) to install it as an app.

The service worker only runs in production builds. To test install and offline behaviour, use `npm run build && npm run preview`.

## Screens / routes
| Route | Wireframe |
|---|---|
| `/welcome` | 00 Splash |
| `/` | 01 Home |
| `/scan` | 02 Scan receipt |
| `/scan/review` | 03 Review receipt |
| `/scan/loose` | 04 Add loose items |
| `/pantry` | 05 Pantry |
| `/meals` | 06 Meal plan |
| `/meals/check-in` | 07 Check-in sheet |

The screens use mock data from [web/src/data/mock.js](web/src/data/mock.js). [web/src/api/client.js](web/src/api/client.js) calls the API and falls back to the mock data when an endpoint isn't ready.

## Workflow
- Branch off `main` with a prefix: `feat/…`, `fix/…`, `chore/…`, `ml/…`.
- Open a PR into `main`. Before you open it, `npm run lint && npm test` (web) and `pytest` (api) should pass.
- Never commit `.env`, receipts, haul photos or model weights. `.gitignore` covers them.
