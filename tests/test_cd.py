"""Exercise the fixed SSM shell against simulated host and AWS commands."""
import json
import os
from pathlib import Path
import subprocess
from textwrap import dedent

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "deploy/document.yml").read_text()
SCRIPT = dedent(DOC.split("<<'RELEASE'\n")[1].rsplit("          RELEASE", 1)[0])
BASH = r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else "/bin/bash"


def test_scope():
    policy = json.loads((ROOT / "docs/stage-8a/github-deploy.json").read_text())
    assert [s["Action"] for s in policy["Statement"]] == [
        ["ssm:SendCommand"], ["ssm:SendCommand"], ["logs:GetLogEvents"]]
    assert all("*" not in s["Resource"] for s in policy["Statement"])
    assert DOC.count("interpolationType: ENV_VAR") == 2
    assert "{{" not in DOC
    workflow = (ROOT / ".github/workflows/cd.yml").read_text()
    for guard in ("conclusion == 'success'", "event == 'push'", "head_branch == 'main'",
                  "head_sha == github.sha", "cancel-in-progress: false"):
        assert guard in workflow


@pytest.mark.parametrize("mode", ["pass", "stale", "ci", "check", "health", "busy", "invalid"])
def test_rollout(mode):
    mocks = r"""
stat() { echo 0; }
flock() { true; }
awk() { echo test.duckdns.org; }
timeout() { true; }
sleep() { true; }
runuser() { [[ $mode != check ]]; }
aws() { echo "$*" >&2; }
git() {
    case $1 in
        rev-parse) if [[ $2 == HEAD || $mode == stale ]]; then echo old; else echo "$sha"; fi ;;
        checkout) echo "checkout $3" >&2; current=$3 ;;
    esac
}
systemctl() {
    echo "$*" >&2
    if [[ $1 == show && $mode != busy ]]; then echo inactive; fi
}
curl() {
    if [[ $* == *api.github* ]]; then echo simulated
    elif [[ $mode != health || $current == old ]]; then echo ok; fi
}
python3.12() { cat >/dev/null; [[ $mode != ci ]]; }
"""
    body = SCRIPT.replace("9>/run/team-data-hub-deploy.lock", "9>/dev/null")
    body = body.replace("cd /opt/team-data-hub/app", ":")
    sha = "bad" if mode == "invalid" else "a" * 40
    result = subprocess.run([BASH], input=(mocks + body).encode(), capture_output=True,
                            env=dict(os.environ, mode=mode, SSM_Revision=sha, SSM_Run="123"),
                            timeout=10)
    log = result.stderr.decode()
    assert (result.returncode == 0) == (mode == "pass"), log
    assert (":success" in log) == (mode == "pass")
    assert ("checkout old" in log) == (mode in {"check", "health"})
    if mode in {"ci", "stale", "busy", "invalid"}:
        assert "checkout " not in log
    if mode in {"check", "health", "busy", "pass"}:
        assert "start tdh-collect.timer tdh-retention.timer" in log
