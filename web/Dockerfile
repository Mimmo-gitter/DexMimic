# Stage 1: Build React 19 + Vite 6 bundle
FROM node:20-alpine AS build

WORKDIR /app

COPY package.json package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

COPY . .
RUN npm run build

# Stage 2: Serve static SPA + reverse proxy API/Edge via Nginx
FROM nginx:1.27-alpine

ENV EDGE_UPSTREAM=iot-edge:8090 \
    NGINX_ENVSUBST_FILTER=EDGE_UPSTREAM

COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1

CMD ["nginx", "-g", "daemon off;"]
