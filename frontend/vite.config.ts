import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // Keep authentication same-origin in development. A hard-coded
    // localhost API breaks the httpOnly session when the UI is opened via
    // 127.0.0.1 (and vice versa) because SameSite=Lax cookies are not sent.
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: false,
      },
    },
  },
})
