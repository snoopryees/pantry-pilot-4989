import { defineConfig, minimal2023Preset } from '@vite-pwa/assets-generator/config'

// Run `npm run icons` after replacing public/logo.svg with the real Figma "Logo/Mark".
export default defineConfig({
  headLinkOptions: { preset: '2023' },
  preset: minimal2023Preset,
  images: ['public/logo.svg'],
})
