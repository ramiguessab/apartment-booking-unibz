FROM nginx:1.27-alpine

COPY gateway/default.conf /etc/nginx/conf.d/default.conf
COPY documentation/openapi.json /usr/share/nginx/gateway/openapi.json

EXPOSE 80
