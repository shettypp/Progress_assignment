#!/bin/bash
# First deployment only. Run from an interactive Session Manager terminal.
set -euo pipefail
umask 022
export PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin
base=/opt/team-data-hub
user=team-data-hub
py=$base/.venv/bin/python
units=/etc/systemd/system
cd "$base/app"
[[ $EUID == 0 && $(stat -c %u .) == 0 ]] || { echo 'Use sudo with the root-owned release'; exit 1; }
as_app() { runuser -u "$user" -- env -i PATH="$PATH" HOME=/var/lib/team-data-hub "$@"; }
download() { curl --proto '=https' --proto-redir '=https' -fsSL --connect-timeout 10 --max-time 90 --retry 1 "$1" -o "$2"; }
owner() {
    read -rp 'RDS DNS endpoint only: ' endpoint
    [[ $endpoint =~ ^team-data-hub\.[a-z0-9-]+\.ap-south-2\.rds\.amazonaws\.com$ ]] || exit 1
    PGSSLMODE=verify-full PGSSLROOTCERT="$base/rds.pem" PGCONNECT_TIMEOUT=10 \
        psql -X -W -v ON_ERROR_STOP=1 -h "$endpoint" -p 5432 -U tdh_owner -d team_data_hub "$@"
}

case "$1" in
install)
    command -v aws psql curl runuser
    as_app "$py" -c 'import sys; assert sys.version_info[:2] == (3,12) and sys.prefix != sys.base_prefix'
    as_app "$py" -m pip install --no-cache-dir --only-binary=:all: --timeout 25 --retries 2 -r requirements.txt
    as_app "$py" -m pip check
    as_app "$py" -c 'import streamlit, authlib, sqlalchemy, psycopg; print(streamlit.__version__)'
    download https://truststore.pki.rds.amazonaws.com/ap-south-2/ap-south-2-bundle.pem "$base/rds.pem.new"
    openssl x509 -in "$base/rds.pem.new" -noout -subject
    mv "$base/rds.pem.new" "$base/rds.pem"
    ;;
init)
    owner -f deploy/initialize.sql
    ;;
check)
    as_app "$py" -m deploy.runtime check
    ;;
web)
    site=$2
    [[ $site =~ ^[a-z0-9][a-z0-9-]*\.duckdns\.org$ ]] || exit 1
    getent ahostsv4 "$site"
    as_app "$py" -m deploy.runtime check
    tmp=$(mktemp -d)
    trap 'rm -f "$tmp/caddy.tgz" "$tmp/caddy"; rmdir "$tmp"' EXIT
    download https://github.com/caddyserver/caddy/releases/download/v2.11.9/caddy_2.11.9_linux_amd64.tar.gz "$tmp/caddy.tgz"
    echo "5b8cb7faf8726a2028ad96a66e54e6e81e8f361bc6175e5d22bbd997cc5177fb  $tmp/caddy.tgz" | sha256sum -c -
    tar -xzf "$tmp/caddy.tgz" -C "$tmp" caddy
    install -m 0755 "$tmp/caddy" /usr/local/bin/tdh-caddy
    printf '%s {\n    reverse_proxy 127.0.0.1:8501\n}\n' "$site" > /etc/tdh-Caddyfile
    tdh-caddy validate --config /etc/tdh-Caddyfile --adapter caddyfile
    sed "s/SITE_HOST/$site/" deploy/tdh-web.service > "$units/tdh-web.service"
    install -m 0644 deploy/tdh-caddy.service "$units/"
    systemctl daemon-reload
    systemd-analyze verify "$units/tdh-web.service" "$units/tdh-caddy.service"
    systemctl enable --now tdh-web.service
    curl -fsS --retry 12 --retry-connrefused --retry-delay 3 --max-time 5 http://127.0.0.1:8501/_stcore/health
    systemctl enable --now tdh-caddy.service
    echo "Check https://$site/_stcore/health after certificate issuance"
    ;;
pending)
    owner -c "SELECT id,email FROM users WHERE status='pending' ORDER BY created_at"
    ;;
admin)
    [[ $2 =~ ^[a-f0-9-]{36}$ ]] || exit 1
    as_app "$py" -m deploy.runtime bootstrap --user-id "$2" --confirm
    ;;
jobs)
    install -m 0644 deploy/tdh-job@.service deploy/tdh-*.timer "$units/"
    systemctl daemon-reload
    systemd-analyze verify "$units/tdh-collect.timer" "$units/tdh-retention.timer"
    for task in collect retention; do
        systemctl start "tdh-job@$task.service"
        journalctl -u "tdh-job@$task.service" --no-pager -n 6
    done
    ;;
timers)
    systemctl enable --now tdh-collect.timer tdh-retention.timer
    systemctl list-timers 'tdh-*' --no-pager
    ;;
*) echo 'Expected install, init, check, web, pending, admin, jobs or timers'; exit 1 ;;
esac
