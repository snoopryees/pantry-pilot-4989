// Starts the FastAPI server with the api/ virtualenv's Python, on Windows, macOS and Linux.
// Used by `npm run dev:all` and `npm run dev:api` from the repo root.
import { spawn } from 'node:child_process'
import { existsSync, watch } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const apiDir = join(dirname(fileURLToPath(import.meta.url)), '..', 'api')
const python =
  process.platform === 'win32'
    ? join(apiDir, '.venv', 'Scripts', 'python.exe')
    : join(apiDir, '.venv', 'bin', 'python')

if (!existsSync(python)) {
  console.error(
    [
      'API virtualenv not found at api/.venv.',
      'Set it up once (see README, "First-time setup"):',
      '  cd api',
      '  python -m venv .venv',
      '  then activate it and run: pip install -e ".[dev]"',
    ].join('\n'),
  )
  process.exit(1)
}

// On Windows, uvicorn --reload restarts its worker by sending Ctrl+C to the whole console, which
// also stops everything else in it (Vite and npm under `npm start` / `dev:all`), so saving a
// Python file killed both servers. There, this script watches api/app itself and restarts uvicorn
// by ending its process directly. macOS and Linux keep uvicorn's own --reload.
const ownReload = process.platform === 'win32'
const args = ['-m', 'uvicorn', 'app.main:app', ...(ownReload ? [] : ['--reload']), '--port', '8000']

let child
let restarting = false

function start() {
  child = spawn(python, args, { cwd: apiDir, stdio: 'inherit' })
  child.on('exit', (code) => {
    if (!restarting) process.exit(code ?? 0)
    restarting = false
    start()
  })
}
start()

if (ownReload) {
  let pending
  watch(join(apiDir, 'app'), { recursive: true }, (_event, file) => {
    if (!file?.endsWith('.py')) return
    clearTimeout(pending) // an editor often writes a file more than once when saving
    pending = setTimeout(() => {
      console.log(`[dev-api] ${file} changed, restarting the API`)
      restarting = true
      child.kill()
    }, 300)
  })
}

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => child.kill(signal))
}
