import { defineConfig } from '@vite-pwa/assets-generator/config'

// PWA icons from the Figma "Logo/App icon" (public/brand/app-icon.svg).
// Run `npm run icons` after changing the brand SVGs. Output lands next to the source in public/brand/.
const BRAND_GREEN = '#2F7D4F'

export default defineConfig({
  headLinkOptions: { preset: '2023' },
  preset: {
    transparent: { sizes: [64, 192, 512], favicons: [] },
    maskable: { sizes: [512], padding: 0.1, resizeOptions: { background: BRAND_GREEN } },
    apple: { sizes: [180], padding: 0, resizeOptions: { background: BRAND_GREEN } },
  },
  images: ['public/brand/app-icon.svg'],
})
