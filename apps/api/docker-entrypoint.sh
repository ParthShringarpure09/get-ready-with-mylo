#!/bin/sh
# Container entrypoint for the API, worker and migration roles.
#
# 1. Secrets from files: for every MYLO_<NAME>_FILE variable, export
#    MYLO_<NAME> with that file's contents (Docker / Compose / Kubernetes
#    secrets). Platforms that inject plain environment variables need nothing.
# 2. If started as root, drop to the unprivileged `mylo` user, so the app
#    never runs as root. Already non-root (e.g. Kubernetes runAsNonRoot): run as is.
set -eu

for var in $(env | sed -n 's/^\(MYLO_[A-Z0-9_]*\)_FILE=.*/\1/p'); do
    file="$(printenv "${var}_FILE")"
    if [ ! -r "$file" ]; then
        echo "entrypoint: cannot read ${var}_FILE ($file)" >&2
        exit 1
    fi
    value="$(cat "$file")"
    export "$var=$value"
    unset "${var}_FILE"
done

if [ "$(id -u)" = "0" ]; then
    exec setpriv --reuid=mylo --regid=mylo --init-groups --inh-caps=-all -- "$@"
fi
exec "$@"
