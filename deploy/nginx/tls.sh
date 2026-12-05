#!/bin/sh
set -eu

if [ ! -f /etc/nginx/tls/server.crt ]; then
    openssl req -x509 -nodes -newkey rsa:2048 -days 365 \
        -keyout /etc/nginx/tls/server.key \
        -out /etc/nginx/tls/server.crt \
        -subj /CN=localhost \
        -addext subjectAltName=DNS:localhost,IP:127.0.0.1
fi
