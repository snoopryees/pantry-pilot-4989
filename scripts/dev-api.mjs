// Starts the FastAPI server with the api/ virtualenv's Python, on Windows, macOS and Linux.
// Used by `npm run dev:all` and `npm run dev:api` from the repo root.
import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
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

const child = spawn(python, ['-m', 'uvicorn', 'app.main:app', '--reload', '--port', '8000'], {
  cwd: apiDir,
  stdio: 'inherit',
})

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => child.kill(signal))
}
child.on('exit', (code) => process.exit(code ?? 0))
