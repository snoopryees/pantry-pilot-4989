import { defineConfig } from '@vite-pwa/assets-generator/config'

// favicon.ico from the Figma "Logo/App icon small", which is drawn for small sizes.
export default defineConfig({
  preset: {
    transparent: { sizes: [], favicons: [[48, 'favicon.ico']] },
    maskable: { sizes: [] },
    apple: { sizes: [] },
  },
  images: ['public/brand/app-icon-small.svg'],
})
