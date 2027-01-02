import { createHash } from 'node:crypto'
import { readFile, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const offlineShell = {
  name: 'spendsmart-public-shell',
  apply: 'build',
  async writeBundle(options, bundle) {
    const assets = Object.keys(bundle).filter(file => file.startsWith('assets/') && !file.endsWith('.map')).sort()
    const template = await readFile('public/sw.js', 'utf8')
    const worker = template.replace('/* BUILD_ASSETS */', assets.map(file => ', ' + JSON.stringify('/' + file)).join(''))
    const version = createHash('sha256').update(worker).update(await readFile(resolve(options.dir, 'index.html')))
      .update(await readFile('public/manifest.webmanifest')).digest('hex').slice(0, 16)
    await writeFile(resolve(options.dir, 'sw.js'), worker.replace('spendsmart-shell-v3', 'spendsmart-shell-' + version))
  },
}

export default defineConfig({
  plugins: [react(), offlineShell],
})
