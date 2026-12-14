import { rm, readdir, access } from 'node:fs/promises'
import { spawn } from 'node:child_process'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const frontendRoot = path.join(path.dirname(fileURLToPath(import.meta.url)), '..')
const outDir = path.join(frontendRoot, '.test-dist')
const testsOutDir = path.join(outDir, 'tests')
const tscBin = path.join(frontendRoot, 'node_modules', 'typescript', 'bin', 'tsc')

function run(command, args) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, { stdio: 'inherit', cwd: frontendRoot, shell: false })
    child.on('error', reject)
    child.on('exit', (code, signal) => {
      if (signal) reject(new Error(`killed by ${signal}`))
      else resolve(code ?? 1)
    })
  })
}

await rm(outDir, { recursive: true, force: true })

const compileCode = await run(process.execPath, [tscBin, '-p', 'tsconfig.test.json'])
if (compileCode !== 0) process.exit(compileCode)

try {
  await access(testsOutDir)
} catch {
  console.error(`Expected compiled tests at ${testsOutDir}, but the folder is missing.`)
  process.exit(1)
}

const compiled = (await readdir(testsOutDir)).filter((name) => name.endsWith('.test.js'))
if (compiled.length === 0) {
  console.error(`No compiled *.test.js files found in ${testsOutDir}`)
  process.exit(1)
}

const testCode = await run(process.execPath, ['--test', ...compiled.map((name) => path.join(testsOutDir, name))])
process.exit(testCode)
