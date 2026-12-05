FROM nginx:1.28-alpine

RUN apk add --no-cache openssl

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY tls.sh /docker-entrypoint.d/10-tls.sh

RUN chmod +x /docker-entrypoint.d/10-tls.sh
