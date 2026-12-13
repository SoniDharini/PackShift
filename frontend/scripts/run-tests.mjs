import { readdir } from 'node:fs/promises'
import { spawn } from 'node:child_process'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const frontendRoot = path.join(path.dirname(fileURLToPath(import.meta.url)), '..')
const testsDir = path.join(frontendRoot, 'tests')
const files = (await readdir(testsDir))
  .filter((name) => name.endsWith('.test.ts'))
  .map((name) => path.join('tests', name))

if (files.length === 0) {
  console.error(`No *.test.ts files found in ${testsDir}`)
  process.exit(1)
}

const major = Number(process.versions.node.split('.')[0])
const args = major >= 22
  ? ['--experimental-strip-types', '--test', ...files]
  : ['--test', ...files]

const child = spawn(process.execPath, args, { stdio: 'inherit', cwd: frontendRoot })
child.on('exit', (code, signal) => {
  if (signal) process.kill(process.pid, signal)
  process.exit(code ?? 1)
})
