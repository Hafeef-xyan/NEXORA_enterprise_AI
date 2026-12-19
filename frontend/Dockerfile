# syntax=docker/dockerfile:1.7
#
# NEXORA web: the built frontend, served by nginx, which also passes
# /api through to the API container (one origin: no CORS, and the
# refresh cookie stays first-party).

# Base images are pinned by version and digest (same Node as .nvmrc).
FROM node:26.15.1-alpine3.24@sha256:dd6f241b9c59c6b93629e3b597f4581a834bce342b9834a68cd6cb264abe113f AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.30.6-alpine3.24@sha256:f5116ed4606f3eb015dd4a8e28cb9b351476dc0ad4bc6e9f93b19cec130cdf03
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY security-headers.conf /etc/nginx/security-headers.conf
COPY --from=build /app/dist /usr/share/nginx/html
# 8081: stub_status for the metrics exporter, internal only.
EXPOSE 8080 8081
