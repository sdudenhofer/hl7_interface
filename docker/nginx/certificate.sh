#!/bin/sh
# Makes a self-signed certificate if there is none, if ours expires soon, or if it is for another hostname.
# A certificate that wasn't made here is never replaced.
set -eu

dir=/etc/nginx/certs
host="${HL7_HOSTNAME:-localhost}"
made_here="HL7 interface self-signed"

case "$host" in
    *[!0-9.]*) san="DNS:$host"; check="-checkhost" ;;
    *) san="IP:$host"; check="-checkip" ;;
esac

if [ -f "$dir/cert.pem" ] && [ -f "$dir/key.pem" ]; then
    if ! openssl x509 -in "$dir/cert.pem" -noout -issuer | grep -q "$made_here"; then
        echo "Using the certificate that was installed"
        exit 0
    fi
    if openssl x509 -in "$dir/cert.pem" -noout -checkend $((30 * 24 * 60 * 60)) >/dev/null &&
        openssl x509 -in "$dir/cert.pem" -noout "$check" "$host" | grep -q "does match"; then
        exit 0
    fi
fi

echo "Making a self-signed certificate for $host"
umask 077
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 397 \
    -keyout "$dir/key.new" -out "$dir/cert.new" -subj "/O=$made_here/CN=$host" \
    -addext "subjectAltName=$san,DNS:localhost,IP:127.0.0.1,IP:::1" \
    -addext "basicConstraints=critical,CA:FALSE" -addext "extendedKeyUsage=serverAuth" 2>/dev/null
mv "$dir/key.new" "$dir/key.pem"
mv "$dir/cert.new" "$dir/cert.pem"
