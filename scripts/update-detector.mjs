// Put a newly trained grocery detector in the app, ready to commit:
//
//   npm run update:detector -- "C:\Users\me\Downloads\best.pt"
//
// 1. exports it for the browser with ml/grocery_detector/export_web.py (ml/.venv),
//    writing web/public/models/grocery.onnx and grocery.labels.json
// 2. checks every class it knows is a food the app can add (web/src/data/haulFoods.js)
// 3. stages the two files with git and prints the commit to make
//
// The deployed site serves these committed files, so pushing the commit is what updates the
// detector for everyone (Railway rebuilds the web service on push). The .pt itself stays out of
// git: keep it on the team Drive.
import { spawnSync } from 'node:child_process'
import { copyFileSync, existsSync, mkdirSync, readFileSync, statSync } from 'node:fs'
import { basename, dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const mlDir = join(root, 'ml')
const modelsDir = join(root, 'web', 'public', 'models')
const onnx = join(modelsDir, 'grocery.onnx')
const labelsFile = join(modelsDir, 'grocery.labels.json')
const keptWeights = join(mlDir, 'weights', 'grocery_detector', 'best.pt')
const python = [
  join(mlDir, '.venv', 'Scripts', 'python.exe'),
  join(mlDir, '.venv', 'bin', 'python'),
].find(existsSync)

const ok = (msg) => console.log(`\x1b[32m✔ ${msg}\x1b[0m`)
const step = (msg) => console.log(`\n\x1b[36m▶ ${msg}\x1b[0m`)
const fail = (msg) => {
  console.error(`\n\x1b[31m✖ ${msg}\x1b[0m`)
  process.exit(1)
}

const weights = process.argv[2]
if (!weights) fail('Give the trained weights: npm run update:detector -- "<path to best.pt>"')
if (!existsSync(weights) || !statSync(weights).isFile()) fail(`Not found: ${weights}`)
if (!weights.toLowerCase().endsWith('.pt')) fail(`${basename(weights)} isn't a .pt checkpoint`)
if (!python) {
  fail('ml/.venv not found. Set up the ML venv first (ml/README.md, "Setup").')
}

// A copy in ml/weights (gitignored), so the exported model can always be traced to its .pt.
step('Keeping a copy of the weights in ml/weights/grocery_detector/best.pt')
mkdirSync(dirname(keptWeights), { recursive: true })
if (resolve(weights) !== keptWeights) copyFileSync(weights, keptWeights)
ok('Copied')

step('Exporting it for the browser (a few seconds)')
const exported = spawnSync(
  python,
  ['grocery_detector/export_web.py', '--weights', keptWeights],
  { cwd: mlDir, stdio: 'inherit' },
)
if (exported.status !== 0) fail('The export failed. Read the messages above.')

step('Checking its classes are foods the app can add')
const labels = JSON.parse(readFileSync(labelsFile, 'utf8'))
const foods = readFileSync(join(root, 'web', 'src', 'data', 'haulFoods.js'), 'utf8')
const unknown = labels.filter((label) => !foods.includes(`'${label}'`))
if (unknown.length) {
  fail(
    `The app doesn't know ${unknown.join(', ')}, so it would ignore them. Add each to LABELS in ` +
      'api/app/services/haul.py and FOOD_LABELS in web/src/data/haulFoods.js, then run this again.',
  )
}
ok(`${labels.length} classes, all known to the app`)

step('Staging it with git')
const added = spawnSync('git', ['add', onnx, labelsFile], { cwd: root, stdio: 'inherit' })
if (added.status !== 0) fail('git add failed. Read the messages above.')
const megabytes = (statSync(onnx).size / 1e6).toFixed(1)
ok(`Staged web/public/models/grocery.onnx (${megabytes} MB) and grocery.labels.json`)

console.log(
  '\nTry it: restart `npm run dev` and take a photo on Add loose items.\n' +
    'Then commit and push, and the deployed site uses it after Railway rebuilds:\n' +
    '  git commit -m "feat(ml): update the grocery detector (<what changed, e.g. mAP50 0.80>)"\n' +
    '  git push',
)
