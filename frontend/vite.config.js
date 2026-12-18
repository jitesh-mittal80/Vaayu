import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/advise':       'http://127.0.0.1:8000',
      '/voice-advise': 'http://127.0.0.1:8000',
      '/nearby':       'http://127.0.0.1:8000',
      '/health':       'http://127.0.0.1:8000',
      '/refresh':      'http://127.0.0.1:8000',
    },
  },
})
