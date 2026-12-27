import { defineConfig } from 'vite'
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
        './Config': './src/components/Config.vue',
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
        for (const name of ['Page', 'Config']) {
          const files = Object.keys(bundle).filter(k => k.startsWith('assets/__federation_expose_' + name + '-'))
          const chunk = bundle[files.find(k => k.endsWith('.js'))]
          const css = files.find(k => k.endsWith('.css'))
          const link = JSON.stringify([css?.split('/').pop()])
          if (!chunk || !css || !entry?.code.includes(link)) this.error('Missing scoped styles for ' + name)
          const id = JSON.stringify('sc-style-' + css.split('/').pop())
          const text = JSON.stringify(String(bundle[css].source))
          chunk.code = 'if(typeof document!=="undefined"&&!document.getElementById(' + id + ')){' +
            'const s=document.createElement("style");s.id=' + id + ';s.textContent=' + text +
            ';document.head.appendChild(s)}\n' + chunk.code
          entry.code = entry.code.replace(link, '[]')
          delete bundle[css]
        }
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
