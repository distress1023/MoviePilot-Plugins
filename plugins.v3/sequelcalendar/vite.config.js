import { defineConfig } from 'vite'
import { version } from './package.json'
import vue from '@vitejs/plugin-vue'
import federation from '@originjs/vite-plugin-federation'

export default defineConfig({
  plugins: [
    vue(),
    federation({
      name: 'SequelCalendar',
      filename: 'remoteEntry.js',
      exposes: {
        './Page': './src/components/Page.vue',
        './Config': './src/components/ConfigEntry.vue',
      },
      shared: {
        vue: {
          requiredVersion: false,
          generate: false,
        },
        vuetify: {
          requiredVersion: false,
          generate: false,
          singleton: true,
        },
        'vuetify/styles': {
          requiredVersion: false,
          generate: false,
          singleton: true,
        },
      },
      format: 'esm',
    }),
    {
      name: 'omit-unused-host-vuetify-css',
      enforce: 'post',
      generateBundle(_, bundle) {
        for (const name of Object.keys(bundle)) {
          if (!name.startsWith('assets/__federation_shared_vuetify/styles-') || !name.endsWith('.css')) continue
          const leaf = name.split('/').pop()
          const used = Object.values(bundle).some(file =>
            file.fileName !== name && (String(file.code || file.source || '').includes(leaf) ||
              file.viteMetadata?.importedCss?.has(name)))
          if (!used) delete bundle[name]
        }
      },
    },
    {
      // MP's federation loader does not await stylesheet links. Install the already
      // scoped, minified component CSS before setup so even a cold mount has dimensions.
      name: 'sequel-atomic-styles',
      enforce: 'post',
      generateBundle(_, bundle) {
        const entry = bundle['assets/remoteEntry.js']
        const find = (prefix, ext) => Object.keys(bundle).find(f => f.startsWith('assets/' + prefix) && f.endsWith(ext))
        const page = find('__federation_expose_Page-', '.js')
        const css = find('__federation_expose_Page-', '.css')
        const config = find('__federation_expose_Config-', '.js')
        const shared = find('__federation_fn_import-', '.js')
        if (!entry || !page || !css || !config || !shared) this.error('Incomplete calendar federation build')
        const leaf = css.split('/').pop()
        const link = JSON.stringify([leaf])
        if (!entry.code.includes(link)) this.error('Missing calendar styles')
        const id = JSON.stringify('sc-style-' + leaf)
        const text = JSON.stringify(String(bundle[css].source))
        bundle[page].code = 'if(typeof document!=="undefined"&&!document.getElementById(' + id + ')){' +
          'const s=document.createElement("style");s.id=' + id + ';s.textContent=' + text +
          ';document.head.appendChild(s)}\n' + bundle[page].code
        // Both exposes now reference the same stylesheet. Neither may request the deleted file.
        entry.code = entry.code.replaceAll(link, '[]')
        const html = bundle['index.html']
        if (html) html.source = String(html.source).split('\n').filter(line => !line.includes(leaf)).join('\n')
        delete bundle[css]

        // MP only grants immutable caching when the URL carries the current plugin version.
        // Fetch the helper in parallel. The component still waits for the host to initialize Vue.
        const versioned = f => './' + f.split('/').pop() + '?v=' + version
        for (const f of [page, config, shared]) {
          const name = f.split('/').pop()
          for (const out of Object.values(bundle)) {
            if (out.type === 'chunk') out.code = out.code.replaceAll('"./' + name + '"', JSON.stringify(versioned(f)))
          }
          if (html) html.source = html.source.replaceAll('/assets/' + name + '"', '/assets/' + name + '?v=' + version + '"')
        }
        entry.code += '\nimport(' + JSON.stringify(versioned(shared)) + ').catch(()=>{});\n'
      },
    },
  ],
  build: {
    target: 'esnext',
    minify: 'esbuild',
    cssMinify: true,
    cssCodeSplit: true,
  },
  css: {
    postcss: {
      plugins: [
        {
          postcssPlugin: 'internal:charset-removal',
          AtRule: {
            charset: (atRule) => {
              if (atRule.name === 'charset') {
                atRule.remove()
              }
            },
          },
        },
        {
          postcssPlugin: 'vuetify-filter',
          Root(root) {
            root.walkRules((rule) => {
              if (
                rule.selector &&
                (rule.selector.includes('.v-') || rule.selector.includes('.mdi-'))
              ) {
                rule.remove()
              }
            })
          },
        },
      ],
    },
  },
})
