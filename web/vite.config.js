import basicSsl from '@vitejs/plugin-basic-ssl'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

const THEME_COLOR = '#2f7d4f'
const BACKGROUND_COLOR = '#f6f7f5'

// https://vite.dev/config/
export default defineConfig(({ mode }) => ({
  plugins: [
    react(),
    tailwindcss(),
    // `npm run dev:phone` serves over HTTPS so phone cameras work on the LAN.
    mode === 'phone' && basicSsl(),
    VitePWA({
      registerType: 'prompt',
      includeAssets: ['brand/*', 'icons/*'],
      manifest: {
        name: 'Pantry Pilot',
        short_name: 'PantryPilot',
        description: 'Your co-pilot for using food before it spoils.',
        start_url: '/app/welcome',
        scope: '/',
        display: 'standalone',
        orientation: 'portrait',
        theme_color: THEME_COLOR,
        background_color: BACKGROUND_COLOR,
        icons: [
          { src: 'brand/pwa-64x64.png', sizes: '64x64', type: 'image/png' },
          { src: 'brand/pwa-192x192.png', sizes: '192x192', type: 'image/png' },
          { src: 'brand/pwa-512x512.png', sizes: '512x512', type: 'image/png' },
          {
            src: 'brand/maskable-icon-512x512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'maskable',
          },
        ],
      },
      workbox: {
        globPatterns: ['**/*.{js,css,html,svg,png,ico,webmanifest}'],
        // Never serve API calls from the SPA fallback.
        navigateFallbackDenylist: [/^\/api/],
        // Push and notification-click handlers (best-before notifications) live in public/.
        importScripts: ['push-sw.js'],
        // Cache the Inter web font so the app looks right offline.
        runtimeCaching: [
          {
            urlPattern: /^https:\/\/fonts\.(googleapis|gstatic)\.com\/.*/i,
            handler: 'CacheFirst',
            options: {
              cacheName: 'google-fonts',
              expiration: { maxEntries: 10, maxAgeSeconds: 60 * 60 * 24 * 365 },
              cacheableResponse: { statuses: [0, 200] },
            },
          },
          {
            // The grocery detector (public/models/) and ONNX Runtime's WebAssembly are too big
            // to precache, so keep them after first use and the camera works offline. The
            // detector keeps its name when it's retrained, so the cached copy is used at once and
            // a newer one fetched in the background for next time (not CacheFirst, which would
            // keep the first model forever).
            urlPattern: ({ url }) =>
              url.pathname.startsWith('/models/') || url.pathname.endsWith('.wasm'),
            handler: 'StaleWhileRevalidate',
            options: {
              // v2: before the model was deployed, /models/grocery.onnx answered with the app's
              // HTML page, and the first cache kept that as the model ("detector isn't set up"
              // until the app was opened again). A new name leaves those copies behind.
              cacheName: 'grocery-detector-v2',
              expiration: { maxEntries: 10 },
              cacheableResponse: { statuses: [200] },
              plugins: [
                {
                  // Never keep a web page as a model or WebAssembly file.
                  cacheWillUpdate: async ({ response }) =>
                    response.headers.get('content-type')?.includes('text/html') ? null : response,
                },
              ],
            },
          },
        ],
      },
      devOptions: {
        enabled: false,
      },
    }),
  ],
  server: {
    proxy: {
      '/api': {
        // 127.0.0.1, not localhost: Windows tries IPv6 (::1) first for localhost, so another
        // server on [::]:8000 would answer instead of the API, which listens on 127.0.0.1.
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
  preview: {
    proxy: {
      '/api': {
        // 127.0.0.1, not localhost: Windows tries IPv6 (::1) first for localhost, so another
        // server on [::]:8000 would answer instead of the API, which listens on 127.0.0.1.
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: './src/test/setup.js',
  },
}))
