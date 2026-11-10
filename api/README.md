# api/ — backend setup

How to get the PantryPilot API (FastAPI and SQLite) running on your machine. For what each endpoint and service does, see the [main README](../README.md).

## You need
- [Python](https://www.python.org/downloads/) 3.11 or newer. Check with `python --version`.
- [Node.js](https://nodejs.org/) 20.19 or newer, only if you want to start the API with `npm run`.

You don't need any API keys. The pantry, barcode lookup and best-before estimates all work without them.

## First-time setup
Run these from the repo root.

**1. Create the virtual environment**
```bash
cd api
python -m venv .venv
```

**2. Activate it.** Do this in every new terminal before you run API commands.

| Shell | Command |
|---|---|
| PowerShell | `.venv\Scripts\Activate.ps1` |
| Command Prompt | `.venv\Scripts\activate.bat` |
| Git Bash | `source .venv/Scripts/activate` |
| macOS / Linux | `source .venv/bin/activate` |

**3. Install the packages**
```bash
pip install -e ".[dev]"
```

**4. Create your settings file**

| Shell | Command |
|---|---|
| PowerShell or Command Prompt | `copy .env.example .env` |
| Git Bash, macOS or Linux | `cp .env.example .env` |

You can leave it unchanged. [Settings](#settings) explains when you'd edit it.

**5. Add the demo food** (optional, but the app looks empty without it)
```bash
python -m app.seed
```
This creates `api/pantry.db` and adds 8 items. It does nothing if the pantry already has food in it.

**6. Start the API**
```bash
uvicorn app.main:app --reload
```

**7. Check that it works.** Open these in a browser:

| Address | You should see |
|---|---|
| http://localhost:8000/health | `{"status":"ok"}` |
| http://localhost:8000/pantry | The 8 demo items as JSON |
| http://localhost:8000/docs | An interactive page where you can try every endpoint |

## Day to day
Run these inside `api/` with the virtual environment activated.

| Command | What it does |
|---|---|
| `uvicorn app.main:app --reload` | Starts the API on port 8000 and restarts it when you save a file |
| `pytest` | Runs the tests. They use a temporary database, so your pantry isn't touched |
| `ruff check .` | Checks for code problems. `ruff check --fix .` fixes most of them |
| `ruff format .` | Formats the code |
| `python -m app.seed` | Adds the demo food to an empty pantry |

Before you push, `ruff check .` and `pytest` must both pass.

To skip activating, run `npm run dev:api` from the repo root for the API alone, or `npm run dev:all` for the API and web app together.

## Settings
Settings live in `api/.env`, and [.env.example](.env.example) is the template. If you delete a line, the API uses its built-in default.

| Variable | What it's for | Change it when |
|---|---|---|
| `GEMINI_API_KEY` | First-choice LLM, Gemma 4 26B by default. [Get a free key](https://aistudio.google.com/apikey) | You're working on the meal planner |
| `GROQ_API_KEY` | Second-choice LLM. [Get a free key](https://console.groq.com/keys) | You're working on the meal planner |
| `GEMINI_MODEL`, `GROQ_MODEL` | Which model each provider uses | You want to try a different model |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | The local LLM, used last | Ollama runs somewhere unusual, or you pulled a different model |
| `LLM_LOCAL_ONLY` | `true` means only Ollama is used, so no API quota is spent | You want to work offline |
| `ALLOWED_ORIGINS` | Addresses allowed to call the API directly | You deploy the web app somewhere else |
| `OFF_USER_AGENT` | How we identify ourselves to Open Food Facts | You rarely need to |
| `DATABASE_URL` | Where the pantry is stored. Defaults to `api/pantry.db` | You want a separate test database |

No endpoint calls an LLM yet, so the keys do nothing until the meal planner is built. When it is, a provider with no key is skipped. If you have no keys at all, you'll need [Ollama](https://ollama.com/) running, with `ollama pull llama3.2` done once.

**Never commit `.env`, API keys or `pantry.db`.** Git already ignores them. If a key ever gets pushed, revoke it on the provider's site and make a new one.

## Resetting the database
There are no migrations yet, so a pulled change that adds a database column won't update your existing file. The API will start, but `/pantry` will return `Internal Server Error`, the API terminal will show `no such column`, and the web app will quietly show mock data instead.

To fix it, stop the API, delete `api/pantry.db`, then run `python -m app.seed`. This erases anything you added to your local pantry.

## Troubleshooting
| Problem | Fix |
|---|---|
| `Activate.ps1 cannot be loaded because running scripts is disabled` | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` in PowerShell once, or use Command Prompt or Git Bash |
| `python` isn't found, or it opens the Microsoft Store | Reinstall Python with **"Add python.exe to PATH"** ticked, or use `py` instead of `python` |
| `ModuleNotFoundError: No module named 'app'` | Run the command from inside `api/` with the virtual environment activated |
| `uvicorn` or `pytest` isn't recognized | The virtual environment isn't activated, or step 3 hasn't been done |
| `npm run dev:api` says `API virtualenv not found` | Do steps 1 to 3 above |
| Your `.env` changes have no effect | Restart the API, and check the file is `api/.env` and that you're starting from `api/` |
| Port 8000 is already in use | Another API is still running. Close it, or add `--port 8001`, though the web app expects 8000 |
| `/pantry` shows `Internal Server Error`, and the terminal says `no such column` | See [Resetting the database](#resetting-the-database) |
| The web app shows food you didn't add | The API isn't running or is failing, so it's showing mock data. Check the API terminal for errors |
