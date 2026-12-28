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

# nginx's stable branch. Runs as its unprivileged user (uid 101) on port
# 8080; nginx.conf keeps temporary files in /tmp.
FROM nginx:1.30.7-alpine3.24@sha256:caf4e1e032a20f9c3c5e28fc7f25ffd768ad8677b4975c54193075997b3a97e3
# The base image is pinned, but Alpine's security fixes land faster than
# it is rebuilt: apply them (Trivy checks the result in CI).
RUN apk upgrade --no-cache \
 && sed -i -e '/^user /d' -e 's|^pid .*|pid /tmp/nginx.pid;|' /etc/nginx/nginx.conf
# The start-up script writes the filled-in configuration here, as uid 101.
RUN chown -R 101:101 /etc/nginx/conf.d
USER 101
# Where the API is: compose's name for it. On Cloud Run both containers
# share one address (deploy/cloudrun/service.yaml).
ENV API_UPSTREAM=http://api:8000 \
    NGINX_ENVSUBST_FILTER=^API_UPSTREAM$
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY security-headers.conf /etc/nginx/security-headers.conf
COPY --from=build /app/dist /usr/share/nginx/html
# 8081: stub_status for the metrics exporter, internal only.
EXPOSE 8080 8081
