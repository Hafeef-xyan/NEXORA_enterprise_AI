# syntax=docker/dockerfile:1.7
#
# NEXORA web: the built frontend, served by nginx, which also passes
# /api through to the API container (one origin: no CORS, and the
# refresh cookie stays first-party).

FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.29-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
