import {defineConfig} from 'vite'
import tailwindcss from '@tailwindcss/vite'

const proxy = {target: 'http://127.0.0.1:8002', changeOrigin: true,
  configure(server) {
    server.on('proxyReq', (request, incoming) => {
      if (incoming.headers.origin === 'http://127.0.0.1:5173') {
        request.setHeader('origin', 'http://127.0.0.1:8002')
      }
    })
  },
}

export default defineConfig({
  plugins: [tailwindcss()],
  server: {host: '127.0.0.1', port: 5173, strictPort: true, proxy: {'/local-console': proxy}},
})
