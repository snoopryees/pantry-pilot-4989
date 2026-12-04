// One command to set up and run Pantry Pilot: `npm start` (or `npm run start:phone`).
// Safe to run every time: each step is skipped when it is already done.
//   0. git pull --ff-only
//   1. npm packages (root + web/)
//   2. api/.venv and the API's Python packages (re-installed when pyproject.toml changes)
//   3. api/.env and web/.env.local, copied from the .example files when missing
//   4. the receipt reader (PyTorch and its packages), when its model is in ml/weights/
//   5. alembic upgrade head (database migrations)
//   6. API + web app together (npm run dev:all, or dev:phone with --phone)
// Uses only Node built-ins, so it works before any package is installed.
import { spawn, spawnSync } from 'node:child_process'
import { copyFileSync, existsSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const apiDir = join(root, 'api')
const isWin = process.platform === 'win32'
const venvPython = isWin
  ? join(apiDir, '.venv', 'Scripts', 'python.exe')
  : join(apiDir, '.venv', 'bin', 'python')
const phone = process.argv.includes('--phone')
const setupOnly = process.argv.includes('--setup-only')

const step = (msg) => console.log(`\n\x1b[36m▶ ${msg}\x1b[0m`)
const fail = (msg) => {
  console.error(`\n\x1b[31m✖ ${msg}\x1b[0m`)
  process.exit(1)
}

function run(cmd, args, cwd = root) {
  // shell is needed on Windows to run npm.cmd; every argument here is a fixed string
  const r = spawnSync(cmd, args, { cwd, stdio: 'inherit', shell: isWin && cmd === 'npm' })
  if (r.status !== 0) fail(`Command failed: ${cmd} ${args.join(' ')}`)
}

function canRun(cmd, args) {
  const r = spawnSync(cmd, args, { stdio: 'ignore' })
  return r.status === 0
}

// Read KEY=value from an env file, ignoring comments. Returns '' when missing.
function envValue(file, key) {
  if (!existsSync(file)) return ''
  const line = readFileSync(file, 'utf8')
    .split(/\r?\n/)
    .find((l) => l.trim().startsWith(`${key}=`))
  return line ? line.slice(line.indexOf('=') + 1).trim() : ''
}

// --- 0. Tool checks ---------------------------------------------------------
const nodeMajor = Number(process.versions.node.split('.')[0])
if (nodeMajor < 22) fail(`Node 22 or newer is required (you have ${process.versions.node}).`)

// --- 0b. Get the latest code ------------------------------------------------
// Fast-forward only, so it never creates a merge commit or overwrites local work.
// If it can't (uncommitted changes, diverged branch, offline), warn and carry on with what's here.
// An unzipped copy has no .git: skip it, or git could pull a repo in a parent folder instead.
if (existsSync(join(root, '.git'))) {
  step('Pulling the latest code (git pull)')
  if (spawnSync('git', ['pull', '--ff-only'], { cwd: root, stdio: 'inherit' }).status !== 0) {
    console.log(
      '\n\x1b[33m! git pull did not finish (see above). Continuing with your current code.\n' +
        '  Commit or stash local changes, then pull by hand if you want the latest.\x1b[0m',
    )
  }
} else {
  console.log('✔ Not a git clone, so skipping git pull')
}

// --- 1. npm packages --------------------------------------------------------
// Re-install when a package.json or lockfile changed since the last successful install (a pull
// that adds a package), not only when node_modules is missing.
const npmManifests = () =>
  ['package.json', 'package-lock.json', 'web/package.json', 'web/package-lock.json']
    .map((file) => (existsSync(join(root, file)) ? readFileSync(join(root, file), 'utf8') : ''))
    .join('\n')
const npmStampFile = join(root, 'web', 'node_modules', '.pantry-deps-stamp')
const npmStamp = existsSync(npmStampFile) ? readFileSync(npmStampFile, 'utf8') : ''
if (
  !existsSync(join(root, 'node_modules', 'concurrently')) ||
  !existsSync(join(root, 'web', 'node_modules')) ||
  npmStamp !== npmManifests()
) {
  step('Installing npm packages (root + web)')
  run('npm', ['install'])
  writeFileSync(npmStampFile, npmManifests()) // after the install, which can rewrite a lockfile
} else {
  console.log('✔ npm packages up to date')
}

// --- 2. Python virtualenv + packages ---------------------------------------
if (!existsSync(venvPython)) {
  step('Creating api/.venv')
  const candidates = isWin
    ? [['py', ['-3']], ['python', []], ['python3', []]]
    : [['python3', []], ['python', []]]
  const found = candidates.find(([cmd, pre]) => canRun(cmd, [...pre, '--version']))
  if (!found) fail('Python 3.11+ not found. Install it from https://www.python.org/downloads/')
  run(found[0], [...found[1], '-m', 'venv', '.venv'], apiDir)
}

const pyVersion = spawnSync(venvPython, ['-c', 'import sys; print(sys.version_info.minor)'], {
  encoding: 'utf8',
})
if (Number(pyVersion.stdout) < 11) fail('api/.venv uses Python older than 3.11. Delete api/.venv and re-run.')

// Re-install when pyproject.toml changed since the last successful install.
const stampFile = join(apiDir, '.venv', '.pantry-deps-stamp')
const pyproject = readFileSync(join(apiDir, 'pyproject.toml'), 'utf8')
const stamp = existsSync(stampFile) ? readFileSync(stampFile, 'utf8') : ''
if (stamp !== pyproject) {
  step('Installing API packages (pip install -e ".[dev]")')
  run(venvPython, ['-m', 'pip', 'install', '-e', '.[dev]'], apiDir)
  writeFileSync(stampFile, pyproject)
} else {
  console.log('✔ API packages up to date')
}

// --- 3. Env files -----------------------------------------------------------
const envFiles = [
  [join(apiDir, '.env.example'), join(apiDir, '.env'), 'api/.env'],
  [join(root, 'web', '.env.example'), join(root, 'web', '.env.local'), 'web/.env.local'],
]
for (const [example, target, label] of envFiles) {
  if (!existsSync(target)) {
    copyFileSync(example, target)
    console.log(`✔ Created ${label} from its .example file`)
  }
}

// --- 4. Receipt reader ------------------------------------------------------
// Only when a model is already in ml/weights/. A failure here never stops the app.
step('Checking the receipt reader')
const reader = spawnSync(
  process.execPath,
  [join(root, 'scripts', 'setup-reader.mjs'), '--installed-only'],
  { cwd: root, stdio: 'inherit' },
)
if (reader.status !== 0) {
  console.log(
    '\n\x1b[33m! The receipt reader is not set up (see above), so scanning shows a sample receipt.\n' +
      '  Everything else works. To try again: npm run setup:reader\x1b[0m',
  )
}

// --- 5. Database migrations -------------------------------------------------
const dbUrl = envValue(join(apiDir, '.env'), 'DATABASE_URL')
if (dbUrl.includes('[YOUR-PASSWORD]')) {
  fail('api/.env has DATABASE_URL with [YOUR-PASSWORD] still in it. Put the real password in (no brackets).')
}
if (!dbUrl) {
  console.log(
    '\n\x1b[33m! DATABASE_URL is not set in api/.env, so the API will use a local api/pantry.db.\n' +
      '  To use the shared Supabase database, ask a teammate for the password and add the line from .env.example.\x1b[0m',
  )
}
step(`Applying database migrations (${dbUrl ? 'shared Supabase database' : 'local SQLite'})`)
run(venvPython, ['-m', 'alembic', 'upgrade', 'head'], apiDir)

if (setupOnly) {
  console.log('\n\x1b[32m✔ Up to date. Run `npm start` to launch the API and web app.\x1b[0m')
  process.exit(0)
}

// --- 6. Launch (skipped by `npm run setup`) --------------------------------------------------------------
step(phone ? 'Starting API + web app (phone / HTTPS mode)' : 'Starting API + web app')
const child = spawn('npm', ['run', phone ? 'dev:phone' : 'dev:all'], {
  cwd: root,
  stdio: 'inherit',
  shell: isWin,
})
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => child.kill(signal))
child.on('exit', (code) => process.exit(code ?? 0))
