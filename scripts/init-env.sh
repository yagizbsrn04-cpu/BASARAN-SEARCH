#!/bin/sh
# Create .env with random secrets. Never overwrites an existing file.
set -eu
cd "$(dirname "$0")/.."

if [ -e .env ]; then
    echo ".env already exists. Nothing changed."
    exit 0
fi

admin_key=$(openssl rand -hex 32)
admin_hash=$(printf %s "$admin_key" | openssl dgst -sha256 -r | cut -d' ' -f1)

umask 077
{
    echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)"
    echo "GRAFANA_PASSWORD=$(openssl rand -hex 16)"
    echo "NOVA_ADMIN_KEY_SHA256=$admin_hash"
    echo "# A URL or mailto: address where site owners can reach you. The crawler needs it."
    echo "NOVA_CRAWLER_CONTACT="
} > .env

echo "Created .env. Your admin key, shown only once:"
echo "$admin_key"
