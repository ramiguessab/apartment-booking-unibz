FROM nginx:1.27-alpine

COPY default.conf /etc/nginx/conf.d/default.conf
COPY index.html apartments.html bookings.html /usr/share/nginx/html/
COPY common.js apartments.js bookings.js style.css /usr/share/nginx/html/

EXPOSE 80
