import { defineConfig } from 'vite'
import { viteStaticCopy } from 'vite-plugin-static-copy'

export default defineConfig({
  plugins: [viteStaticCopy({
    targets: ['cmaps', 'standard_fonts', 'wasm'].map(name => ({
      src: 'node_modules/pdfjs-dist/' + name,
      dest: 'pdf-assets',
    })),
  })],
  server: {
    proxy: {
      '/api': {
        target: process.env.BOOKWORM_API_URL || 'http://127.0.0.1:8000',
        rewrite: path => path.slice(4),
      },
    },
  },
})
