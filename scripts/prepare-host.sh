#!/bin/bash
# Paste this whole block into AWS-RunShellScript on the approved EC2 instance.
bash -euo pipefail <<'PREPARE_HOST'
umask 027
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
fail() { echo "STOP: $1" >&2; exit 1; }
[[ $EUID == 0 ]] || fail 'Run through SSM Run Command'
source /etc/os-release
[[ $ID == amzn && $VERSION_ID == 2023 && $(uname -m) == x86_64 ]] || fail 'Unexpected host OS'
base=/opt/team-data-hub
home=/var/lib/team-data-hub
user=team-data-hub
# Use only the instance ID from IMDSv2. Replace EXPECTED_INSTANCE_ID locally.
meta=http://169.254.169.254/latest
token=$(curl -fsS --max-time 5 -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 30' "$meta/api/token")
instance=$(curl -fsS --max-time 5 -H "X-aws-ec2-metadata-token: $token" "$meta/meta-data/instance-id")
unset token
[[ $instance == EXPECTED_INSTANCE_ID ]] || fail 'Unexpected instance ID'

dnf -y install python3.12 python3.12-pip ca-certificates postgresql17 shadow-utils util-linux
for path in "$base" "$home" "$base/app" "$base/.venv"; do
    [[ ! -L $path ]] || fail "Refusing symlink $path"
done
if ! getent passwd "$user" >/dev/null; then
    [[ ! -e $home && ! -e $base ]] || fail 'Inspect existing directories before creating user'
    useradd --system --user-group --create-home --home-dir "$home" --shell /sbin/nologin "$user"
fi
[[ $(getent passwd "$user" | cut -d: -f6-7) == "$home:/sbin/nologin" ]] || fail 'Unexpected user'
[[ $(id -u "$user") != 0 && $(id -Gn "$user") == "$user" ]] || fail 'Unexpected privileges'
[[ $(stat -c '%U' "$home") == "$user" ]] || fail 'Unexpected home owner'
if [[ -e $base ]]; then
    [[ $(stat -c '%U:%G:%a' "$base") == "root:$user:750" ]] || fail 'Unexpected base directory'
fi
install -d -m 0750 -o root -g "$user" "$base"
for path in "$base/app" "$base/.venv"; do
    if [[ ! -e $path ]]; then
        install -d -m 0750 -o "$user" -g "$user" "$path"
    fi
    [[ $(stat -c '%U:%G:%a' "$path") == "$user:$user:750" ]] || fail 'Unexpected directory permissions'
done
cd "$base"
as_app() { runuser -u "$user" -- env -i HOME="$home" PATH=/usr/bin:/bin "$@"; }
as_app test -w "$base/app"
if [[ ! -f .venv/pyvenv.cfg ]]; then
    [[ -z $(ls -A .venv) ]] || fail 'Inspect incomplete virtual environment'
    as_app python3.12 -m venv "$base/.venv"
fi
python="$base/.venv/bin/python"
as_app "$python" -c 'import os,sys; assert os.getuid()!=0 and sys.version_info[:2]==(3,12) and sys.prefix=="/opt/team-data-hub/.venv" and sys.prefix!=sys.base_prefix; print(sys.version)'
as_app "$python" -m pip --version
as_app "$python" -m pip check
as_app psql --version
rpm -q ca-certificates python3.12 python3.12-pip postgresql17
id "$user"
stat -c '%U:%G %a %n' "$base" "$base/app" "$base/.venv"
echo 'Stage 8C host checks passed'
PREPARE_HOST
