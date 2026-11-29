# The web app image for Railway (the "web" service): build the PWA, then serve it with Caddy,
# which also passes /api/* to the API service (web/Caddyfile). Build from the repo root:
#   docker build -f web/Dockerfile -t pantry-web .
FROM node:24-alpine AS build
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
# Vite bakes these into the app at build time. Railway passes the service's variables as build
# arguments. The grocery detector (web/public/models/grocery.onnx) is committed and built in;
# VITE_DETECTOR_MODEL is only for pointing the app at a model hosted somewhere else.
ARG VITE_SUPABASE_URL
ARG VITE_SUPABASE_PUBLISHABLE_KEY
ARG VITE_DETECTOR_MODEL
RUN npm run build

FROM caddy:2-alpine
COPY web/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /web/dist /srv
