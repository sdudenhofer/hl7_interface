FROM nginx:stable-alpine
RUN apk add --no-cache openssl
COPY default.conf /etc/nginx/conf.d/default.conf
# The nginx image runs the scripts in this folder before it starts.
COPY --chmod=755 certificate.sh /docker-entrypoint.d/10-certificate.sh
