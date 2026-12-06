import {defineConfig} from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [
    react(),
    {
      name: 'local-console-only',
      configureServer(server) {
        server.middlewares.use((req, res, next) => {
          const peer = req.socket.remoteAddress
          if (!['127.0.0.1', '::1', '::ffff:127.0.0.1'].includes(peer || '')) {
            res.writeHead(403).end()
            return
          }
          next()
        })
      },
    },
  ],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {'/api/console': {target: 'http://127.0.0.1:8002', xfwd: false}},
  },
})
