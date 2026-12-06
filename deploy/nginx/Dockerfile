FROM node:24-alpine AS web

WORKDIR /web

COPY web_client/package.json web_client/package-lock.json ./

RUN npm ci

COPY web_client/ ./

RUN npm run build

FROM nginx:1.28-alpine

RUN apk add --no-cache openssl

COPY deploy/nginx/nginx.conf /etc/nginx/conf.d/default.conf
COPY deploy/nginx/tls.sh /docker-entrypoint.d/10-tls.sh
COPY --from=web /web/dist /usr/share/nginx/html

RUN chmod +x /docker-entrypoint.d/10-tls.sh
