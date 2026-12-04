// One command to make receipt scanning read real receipts: `npm run setup:reader`.
// Run `npm run setup` once first, so api/.venv exists.
//   1. torch in api/.venv: the CUDA build when there's an NVIDIA GPU, else the CPU build (slower)
//   2. the reader's other packages (pip install -e ".[reader]")
//   3. the model weights from the team Drive: give the downloaded zip or folder, or leave it out
//      and it looks in your Downloads folder for one named receipt_reader...
//        npm run setup:reader
//        npm run setup:reader -- "C:\Users\me\Downloads\receipt_reader_long-20261119T0100Z-1-001.zip"
//   4. a check that the API can load it
// Safe to run again: each step is skipped when it's already done. Uses only Node built-ins.
// `npm start` runs this with --installed-only: it uses a model that's already in ml/weights/ and
// never looks in Downloads, and any torch that imports is kept, so later runs take seconds.
import { spawnSync } from 'node:child_process'
import {
  cpSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  rmSync,
  statSync,
} from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { basename, dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const apiDir = join(root, 'api')
const weightsDir = join(root, 'ml', 'weights')
const isWin = process.platform === 'win32'
const venvPython = isWin
  ? join(apiDir, '.venv', 'Scripts', 'python.exe')
  : join(apiDir, '.venv', 'bin', 'python')
// The CUDA build we test with (RTX 2080 Ti). Needs an NVIDIA driver from 2024 or newer.
const CUDA_TORCH = 'https://download.pytorch.org/whl/cu126'
// The model folders the API looks for, best first (api/app/services/receipt_reader.py).
const MODELS = [
  'receipt_reader_count',
  'receipt_reader_weights',
  'receipt_reader_long',
  'receipt_reader_synth_clean',
]
const NEEDED = ['config.json', 'model.safetensors', 'task_prompt.txt', 'tokenizer.json']

const installedOnly = process.argv.includes('--installed-only')
const givenPath = process.argv.slice(2).find((arg) => !arg.startsWith('--'))

const step = (msg) => console.log(`\n\x1b[36m▶ ${msg}\x1b[0m`)
const ok = (msg) => console.log(`\x1b[32m✔ ${msg}\x1b[0m`)
const warn = (msg) => console.log(`\x1b[33m! ${msg}\x1b[0m`)
const fail = (msg) => {
  console.error(`\n\x1b[31m✖ ${msg}\x1b[0m`)
  process.exit(1)
}

function run(cmd, args, cwd = root) {
  const r = spawnSync(cmd, args, { cwd, stdio: 'inherit' })
  if (r.status !== 0) fail(`Command failed: ${cmd} ${args.join(' ')}`)
}

/** Run Python in api/.venv and return what it printed, or null if it failed. */
function python(code) {
  const r = spawnSync(venvPython, ['-c', code], { cwd: apiDir, encoding: 'utf8' })
  return r.status === 0 ? r.stdout.trim() : null
}

const hasGpu = () => spawnSync('nvidia-smi', ['-L'], { stdio: 'ignore' }).status === 0
const isModel = (dir) => NEEDED.every((file) => existsSync(join(dir, file)))
const installed = () => MODELS.filter((name) => isModel(join(weightsDir, name)))

/** "True receipt_reader_count GPU" when the API can load the reader, else null or "False ...". */
const checkReader = () =>
  python(
    'from app.services import receipt_reader as r; import torch, transformers, sentencepiece; ' +
      'print(r.available(), r.model_dir().name, "GPU" if torch.cuda.is_available() else "CPU")',
  )

function reportReady(check) {
  const [, model, device] = check.split(' ')
  ok(`Receipt reader ready: ${model} on the ${device}`)
  if (device === 'CPU') warn('No GPU: a short receipt takes a while, a long one a few minutes.')
}

if (installedOnly && !installed().length) {
  warn('No receipt reader model in ml/weights/. To read real receipts: `npm run setup:reader`')
  process.exit(0)
}
if (!existsSync(venvPython)) fail('api/.venv not found. Run `npm run setup` first.')
if (installedOnly) {
  const check = checkReader()
  if (check?.startsWith('True')) {
    reportReady(check)
    process.exit(0)
  }
}

// --- 1. torch ----------------------------------------------------------------------------------
step('Checking torch (the library the model runs on)')
const gpu = hasGpu()
const torch = python('import torch; print(torch.__version__, torch.cuda.is_available())')
if (torch && (installedOnly || !gpu || torch.endsWith('True'))) {
  const usesGpu = torch.endsWith('True')
  ok(`torch ${torch.split(' ')[0]} is installed${usesGpu ? ' and can use the GPU' : ''}`)
} else if (gpu) {
  // Missing, or the CPU build on a PC with an NVIDIA GPU: get the CUDA build (about 2.5 GB).
  step('Installing torch for your NVIDIA GPU (a big download, a few minutes)')
  const args = ['-m', 'pip', 'install', 'torch', '--index-url', CUDA_TORCH]
  run(venvPython, torch ? [...args, '--force-reinstall', '--no-deps'] : args, apiDir)
} else {
  step('Installing torch (no NVIDIA GPU found: the CPU build, so scans will be slower)')
  run(venvPython, ['-m', 'pip', 'install', 'torch'], apiDir)
}

// --- 2. The reader's other packages ------------------------------------------------------------
if (python('import transformers, sentencepiece') === null) {
  step('Installing the reader packages (pip install -e ".[reader]")')
  run(venvPython, ['-m', 'pip', 'install', '-e', '.[reader]'], apiDir)
} else {
  ok('Reader packages are installed')
}

// --- 3. Weights ----------------------------------------------------------------------------------
/** Every folder at or under `dir` that holds a model (its config, weights and tokenizer). */
function modelFolders(dir) {
  if (isModel(dir)) return [dir]
  return readdirSync(dir, { withFileTypes: true })
    .filter((entry) => entry.isDirectory())
    .flatMap((entry) => modelFolders(join(dir, entry.name)))
}

/** The Drive download to use: the path given, or the newest receipt_reader... in Downloads. */
function findDownload() {
  if (givenPath) {
    if (!existsSync(givenPath)) fail(`Not found: ${givenPath}`)
    return givenPath
  }
  const downloads = join(homedir(), 'Downloads')
  if (!existsSync(downloads)) return null
  const candidates = readdirSync(downloads)
    .filter((name) => /receipt[_ ]reader/i.test(name))
    .map((name) => join(downloads, name))
    .sort((a, b) => statSync(b).mtimeMs - statSync(a).mtimeMs)
  return candidates[0] ?? null
}

/** Which model a download is, from its name: count, weights, long-receipt or the older BEST one.
 * The BEST folder is "receipt_reader_synth weights …", so only the underscored name means weights. */
const modelName = (path) => {
  const name = basename(path)
  if (/receipt_reader_count/i.test(name)) return MODELS[0]
  if (/receipt_reader_weights/i.test(name)) return MODELS[1]
  return /long/i.test(name) ? MODELS[2] : MODELS[3]
}

if (installedOnly || (isModel(join(weightsDir, MODELS[0])) && !givenPath)) {
  ok(`Model weights are in ml/weights/${installed()[0]}`)
} else if (!findDownload() && installed().length) {
  warn(
    `Using ml/weights/${installed()[0]}. For the newest model, download ${MODELS[0]} from the ` +
      'team Drive and run this again.',
  )
} else {
  step('Looking for the model weights you downloaded from the team Drive')
  const download = findDownload()
  if (!download) {
    fail(
      'No model weights found. From the team Drive (PantryPilot Receipts), download the\n' +
        '  receipt_reader_count folder, then run this again.\n' +
        '  It looks in your Downloads folder, or give the path: npm run setup:reader -- "<zip or folder>"',
    )
  }
  console.log(`  Using ${download}`)
  let source = download
  let unpacked = null
  if (download.toLowerCase().endsWith('.zip')) {
    // Drive splits a big folder into several zips (…-1-001.zip, …-2-001.zip): unpack them all.
    const prefix = basename(download).replace(/-\d+-\d+\.zip$/i, '')
    const parts = readdirSync(dirname(download))
      .filter((name) => name.startsWith(prefix) && name.toLowerCase().endsWith('.zip'))
      .map((name) => join(dirname(download), name))
    unpacked = mkdtempSync(join(tmpdir(), 'pantry-weights-'))
    for (const part of parts.length ? parts : [download]) {
      console.log(`  Unpacking ${basename(part)}`)
      run(venvPython, ['-m', 'zipfile', '-e', part, unpacked])
    }
    source = unpacked
  }
  const found = statSync(source).isDirectory() ? modelFolders(source) : []
  if (!found.length) {
    fail(`No model in ${download} (it needs ${NEEDED.join(', ')}). Is it the right Drive folder?`)
  }
  const target = join(weightsDir, modelName(download))
  mkdirSync(target, { recursive: true })
  cpSync(found[0], target, { recursive: true })
  if (unpacked) rmSync(unpacked, { recursive: true, force: true })
  ok(`Model weights copied to ml/weights/${basename(target)}`)
}

// --- 4. Check ------------------------------------------------------------------------------------
step('Checking the API can load the receipt reader')
const check = checkReader()
if (!check?.startsWith('True')) fail('The API still cannot see the reader. Read the messages above.')
reportReady(check)
if (!installedOnly) {
  console.log(
    '\nRestart the app (`npm start`), scan a receipt, crop it, and the banner says when it’s read.\n' +
      'If Review says "This is a sample receipt", the API was started before this setup: restart it.',
  )
}
