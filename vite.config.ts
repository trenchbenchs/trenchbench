import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'
import { viteSingleFile } from 'vite-plugin-singlefile'
export default defineConfig({
  plugins: [
    viteSingleFile(),
    {
      name: 'bundled-licenses',
      transformIndexHtml(html) {
        const notices = readFileSync(new URL('./THIRD_PARTY_NOTICES.txt', import.meta.url), 'utf8')
        return html.replace(
          '</body>',
          () => '<script type="text/plain" id="licenses">' + notices + '</script></body>',
        )
      },
    },
  ],
  base: './',
  build: { target: 'es2022' },
})
