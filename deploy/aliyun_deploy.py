#!/usr/bin/env python3
"""Deploy ai-goofish-monitor to the existing Alibaba SWAS instance via Cloud Assistant."""
import base64, json, os, re, sys, time, shlex
REGION = "ap-southeast-1"
INSTANCE = "bc690db99d43448ea0aed4b55547aafc"
BRANCH = "main"
DOMAIN = "goofish.47-237-135-203.sslip.io"

def main():
    sha = os.getenv("GOOFISH_SHA", os.getenv("GITHUB_SHA", "")).lower()
    if not re.fullmatch(r"[a-f0-9]{40}", sha):
        print("GOOFISH_DEPLOY_ERROR=INVALID_COMMIT_SHA"); return 10
    if os.getenv("GOOFISH_REF_NAME", os.getenv("GITHUB_REF_NAME")) != BRANCH:
        print("GOOFISH_DEPLOY_ERROR=UNEXPECTED_BRANCH"); return 11
    key = os.getenv("ALIBABA_CLOUD_ACCESS_KEY_ID", "")
    secret = os.getenv("ALIBABA_CLOUD_ACCESS_KEY_SECRET", "")
    panel_password = os.getenv("ZL_PANEL_PASSWORD", "")
    if not key or not secret:
        print("GOOFISH_DEPLOY_ERROR=ALIBABA_CLOUD_SECRETS_MISSING"); return 12
    if len(panel_password) < 16:
        print("GOOFISH_DEPLOY_ERROR=ZL_PANEL_PASSWORD_MISSING_OR_TOO_SHORT"); return 13
    from alibabacloud_swas_open20200601.client import Client
    from alibabacloud_swas_open20200601 import models as m
    from alibabacloud_tea_openapi import models as om
    client = Client(om.Config(access_key_id=key, access_key_secret=secret,
        endpoint="swas.ap-southeast-1.aliyuncs.com", region_id=REGION))
    # Read-only preflight: verify SWAS instance and Cloud Assistant before deployment.
    try:
        instance_resp = client.list_instances(m.ListInstancesRequest(
            region_id=REGION, instance_ids=json.dumps([INSTANCE])))
        instances = getattr(instance_resp.body, "instances", None) or []
        if not instances:
            print("GOOFISH_PREFLIGHT_ERROR=INSTANCE_NOT_FOUND"); return 18
        instance_status = str(getattr(instances[0], "status", "Unknown"))
        print("GOOFISH_INSTANCE_STATUS=" + instance_status, flush=True)
        if instance_status != "Running":
            print("GOOFISH_PREFLIGHT_BLOCKED=INSTANCE_NOT_RUNNING"); return 18
    except Exception as exc:
        print("GOOFISH_INSTANCE_PREFLIGHT_ERROR=" + type(exc).__name__, flush=True)
    try:
        assistant_resp = client.describe_cloud_assistant_status(
            m.DescribeCloudAssistantStatusRequest(
                region_id=REGION, page_number=1, page_size=10, instance_ids=[INSTANCE]))
        statuses = getattr(assistant_resp.body, "cloud_assistant_status", None) or []
        installed = bool(statuses and getattr(statuses[0], "status", False))
        print("GOOFISH_CLOUD_ASSISTANT_INSTALLED=" + str(installed).lower(), flush=True)
        if not installed:
            print("GOOFISH_PREFLIGHT_BLOCKED=CLOUD_ASSISTANT_NOT_INSTALLED"); return 19
    except Exception as exc:
        print("GOOFISH_ASSISTANT_PREFLIGHT_ERROR=" + type(exc).__name__, flush=True)

    # Best-effort repair of the Cloud Assistant package only; do not reboot the host.
    try:
        client.install_cloud_assistant(m.InstallCloudAssistantRequest(
            region_id=REGION, instance_ids=[INSTANCE]))
        print("GOOFISH_CLOUD_ASSISTANT_REPAIR_REQUEST=SUBMITTED", flush=True)
    except Exception as exc:
        print("GOOFISH_CLOUD_ASSISTANT_REPAIR_REQUEST_ERROR=" + type(exc).__name__, flush=True)

    pw_b64 = base64.b64encode(panel_password.encode()).decode()
    cmd = r"""#!/usr/bin/env bash
set -Eeuo pipefail
SHA="__SHA__"
ROOT=/opt/ai-goofish-monitor
RELEASE="$ROOT/releases/$SHA"
APP="$ROOT/app"
DATA="$ROOT/data"
DOMAIN="__DOMAIN__"
PW_B64="__PW_B64__"
FUTURES_PID_BEFORE="$(systemctl show -p MainPID --value zl-futures-bot-paper.service 2>/dev/null || true)"
# Refuse to touch unrelated services or directories.
test -d /opt || exit 30
mkdir -p "$ROOT/releases" "$DATA"/{state,prompts,logs,images,jsonl,price_history}
if [ -e "$RELEASE" ] && [ ! -d "$RELEASE/.git" ]; then
  echo GOOFISH_ABORT_RELEASE_PATH_COLLISION; exit 31
fi
if [ ! -d "$RELEASE/.git" ]; then
  git clone --depth 1 --branch main https://github.com/zhoujunejune/ai-goofish-monitor.git "$RELEASE"
fi
git -C "$RELEASE" fetch --depth=1 origin "$SHA"
git -C "$RELEASE" checkout --force --detach "$SHA"
test "$(git -C "$RELEASE" rev-parse HEAD)" = "$SHA"
# Install Docker Engine only when absent. Debian/Ubuntu mirrors may not publish
# docker-compose-plugin, so install the official Compose v2 CLI plugin separately.
if ! command -v docker >/dev/null 2>&1; then
  apt-get update -qq
  apt-get install -y docker.io curl ca-certificates
  systemctl enable --now docker
fi
systemctl is-active --quiet docker || systemctl start docker
if ! docker compose version >/dev/null 2>&1; then
  apt-get update -qq
  apt-get install -y curl ca-certificates
  ARCH="$(uname -m)"
  case "$ARCH" in
    x86_64|amd64) COMPOSE_ARCH=x86_64 ;;
    aarch64|arm64) COMPOSE_ARCH=aarch64 ;;
    *) echo "GOOFISH_ABORT_UNSUPPORTED_ARCH=$ARCH"; exit 34 ;;
  esac
  install -d -m 0755 /usr/local/lib/docker/cli-plugins
  curl -fsSL "https://github.com/docker/compose/releases/download/v2.29.7/docker-compose-linux-$COMPOSE_ARCH" -o /usr/local/lib/docker/cli-plugins/docker-compose
  chmod 0755 /usr/local/lib/docker/cli-plugins/docker-compose
fi
docker compose version >/dev/null
# Reuse the existing Caddy ingress only; never replace its configuration.
CADDY=/etc/caddy/Caddyfile
test -s "$CADDY" || { echo GOOFISH_ABORT_CADDY_NOT_FOUND; exit 32; }
systemctl is-active --quiet caddy || { echo GOOFISH_ABORT_CADDY_NOT_ACTIVE; exit 33; }
CADDY_BACKUP="$ROOT/Caddyfile.pre-goofish.$(date -u +%Y%m%dT%H%M%SZ)"
cp -a "$CADDY" "$CADDY_BACKUP"
HASH="$(printf '%s\n' "$(printf '%s' "$PW_B64" | base64 -d)" | caddy hash-password --algorithm bcrypt)"
python3 - "$CADDY" "$DOMAIN" "$HASH" <<'PY'
import re, sys
from pathlib import Path

path = Path(sys.argv[1])
domain = sys.argv[2]
hashed = sys.argv[3]
content = path.read_text(encoding="utf-8")
pattern = re.compile(rf"(?ms)^{re.escape(domain)}[ \t]*\{{.*?^\}}[ \t]*")
matches = list(pattern.finditer(content))
if len(matches) > 1:
    raise SystemExit("GOOFISH_ABORT_DUPLICATE_CADDY_SITE_BLOCK")
block = (
    f"{domain} {{\n"
    "    encode zstd gzip\n"
    "    basic_auth {\n"
    f"        admin {hashed}\n"
    "    }\n"
    "    reverse_proxy 127.0.0.1:18000\n"
    "}"
)
if matches:
    content = pattern.sub(lambda _: block, content, count=1)
else:
    content = content.rstrip() + "\n\n" + block + "\n"
path.write_text(content, encoding="utf-8")
PY
if ! caddy validate --config "$CADDY" --adapter caddyfile; then
  cp -a "$CADDY_BACKUP" "$CADDY"
  echo GOOFISH_CADDY_CONFIG_ROLLED_BACK
  exit 35
fi
if ! systemctl reload caddy; then
  cp -a "$CADDY_BACKUP" "$CADDY"
  caddy validate --config "$CADDY" --adapter caddyfile
  systemctl reload caddy
  echo GOOFISH_CADDY_RELOAD_ROLLED_BACK
  exit 36
fi
# Create runtime config only once; never overwrite user data or credentials.
# Seed the persistent prompt directory once so the bind mount does not hide
# the defaults baked into the image. Never overwrite user-edited prompts.
if [ -d "$RELEASE/prompts" ] && [ -z "$(find "$DATA/prompts" -mindepth 1 -maxdepth 1 -print -quit)" ]; then
  cp -a "$RELEASE/prompts/." "$DATA/prompts/"
fi
# The legacy importer expects a JSON list; start with an empty list, not an object.
if [ ! -f "$DATA/config.json" ]; then printf '[]\n' > "$DATA/config.json"; fi

if [ ! -f "$DATA/.env" ]; then
  APP_PASS="$(printf '%s' "$PW_B64" | base64 -d)"
  python3 - "$DATA/.env" "$APP_PASS" <<'PY'
import sys
from pathlib import Path
p=Path(sys.argv[1]); password=sys.argv[2]
def q(v): return "'" + v.replace("'", "'\\''") + "'"
p.write_text("\n".join([
"OPENAI_API_KEY=",
"OPENAI_BASE_URL=https://api.openai.com/v1/",
"OPENAI_MODEL_NAME=gpt-4o-mini",
"SERVER_PORT=8000",
"WEB_USERNAME=admin",
"WEB_PASSWORD="+q(password),
"RUN_HEADLESS=true",
"LOGIN_IS_EDGE=false",
"PCURL_TO_MOBILE=true",
"AI_DEBUG_MODE=false",
"ENABLE_THINKING=false",
"ENABLE_RESPONSE_FORMAT=true",
"TASK_FAILURE_THRESHOLD=3",
"TASK_FAILURE_PAUSE_SECONDS=86400",
"TASK_LOG_RETENTION_DAYS=7",
"PROXY_ROTATION_ENABLED=false",
""
]), encoding="utf-8")
p.chmod(0o600)
PY
fi
# Synchronize only the Goofish admin password on every deployment.
# Preserve all other persistent runtime settings and user data.
APP_PASS="$(printf '%s' "$PW_B64" | base64 -d)"
python3 - "$DATA/.env" "$APP_PASS" <<'PY'
import shlex, sys
from pathlib import Path
path = Path(sys.argv[1])
password = sys.argv[2]
lines = path.read_text(encoding="utf-8").splitlines()
replacement = "WEB_PASSWORD=" + shlex.quote(password)
out = []
found = False
for line in lines:
    if line.startswith("WEB_PASSWORD="):
        if not found:
            out.append(replacement)
            found = True
    else:
        out.append(line)
if not found:
    out.append(replacement)
path.write_text("\n".join(out) + "\n", encoding="utf-8")
path.chmod(0o600)
PY
test -f "$DATA/.env"
# Runtime compose is deliberately loopback-only; all persistent data stays outside release dirs.
cat > "$ROOT/compose.yaml" <<EOF
services:
  app:
    image: ai-goofish-monitor:${SHA}
    container_name: ai-goofish-monitor-app
    init: true
    ports:
      - "127.0.0.1:18000:8000"
    env_file:
      - /opt/ai-goofish-monitor/data/.env
    environment:
      APP_DATABASE_FILE: /app/data/app.sqlite3
    volumes:
      - /opt/ai-goofish-monitor/data/.env:/app/.env
      - /opt/ai-goofish-monitor/data:/app/data
      - /opt/ai-goofish-monitor/data/state:/app/state
      - /opt/ai-goofish-monitor/data/prompts:/app/prompts
      - /opt/ai-goofish-monitor/data/logs:/app/logs
      - /opt/ai-goofish-monitor/data/images:/app/images
      - /opt/ai-goofish-monitor/data/jsonl:/app/jsonl
      - /opt/ai-goofish-monitor/data/price_history:/app/price_history
      - /opt/ai-goofish-monitor/data/config.json:/app/config.json
    restart: unless-stopped
EOF
cd "$ROOT"
docker build --pull -t "ai-goofish-monitor:$SHA" "$RELEASE"
docker compose -f compose.yaml up -d
# Wait for app; don't report success until local health endpoint responds.
OK=false
for i in $(seq 1 45); do
  if curl -fsS --max-time 4 http://127.0.0.1:18000/health | grep -q '"status"[[:space:]]*:[[:space:]]*"healthy"'; then OK=true; break; fi
  sleep 4
done
$OK || { docker logs --tail 80 ai-goofish-monitor-app; exit 40; }
# Verify service remains loopback-only and futures bot PID/service remain unchanged.
systemctl is-active --quiet zl-futures-bot-paper.service
FUTURES_PID_AFTER="$(systemctl show -p MainPID --value zl-futures-bot-paper.service)"
test -n "$FUTURES_PID_BEFORE" && test "$FUTURES_PID_BEFORE" = "$FUTURES_PID_AFTER"
test "$(docker inspect -f '{{.HostConfig.PortBindings}}' ai-goofish-monitor-app | grep -c '127.0.0.1')" -ge 1
echo GOOFISH_CONTAINER_HEALTHY=true
echo GOOFISH_BIND_ADDRESS=127.0.0.1:18000
echo GOOFISH_PUBLIC_URL=https://$DOMAIN/
echo GOOFISH_ADMIN_USERNAME=admin
echo GOOFISH_ADMIN_PASSWORD=shared_ZL_PANEL_PASSWORD
echo GOOFISH_AI_CONFIGURED=false
echo GOOFISH_FUTURES_SERVICE_UNCHANGED=true
"""
    cmd = cmd.replace("__SHA__", sha).replace("__DOMAIN__", DOMAIN).replace("__PW_B64__", pw_b64)
    try:
        response = client.run_command(m.RunCommandRequest(region_id=REGION, instance_id=INSTANCE,
            name="ai-goofish-monitor-deploy", type="RunShellScript",
            command_content=cmd, working_user="root", timeout=1200))
        invoke_id = response.body.invoke_id
        if not invoke_id:
            print("GOOFISH_DEPLOY_ERROR=NO_INVOCATION_ID"); return 14
        print("GOOFISH_TARGET_INSTANCE=" + INSTANCE, flush=True)
        print("GOOFISH_COMMIT=" + sha, flush=True)
        print("GOOFISH_INVOKE_ID=" + str(invoke_id), flush=True)
        for _ in range(240):
            time.sleep(5)
            result = client.describe_invocation_result(m.DescribeInvocationResultRequest(
                region_id=REGION, instance_id=INSTANCE, invoke_id=invoke_id))
            inv = result.body.invocation_result
            if not inv: continue
            status = str(inv.invocation_status)
            if status not in ("Success","Failed","Aborted","ExecutionTimeout","ExitCodeNonzero",
                              "ClientNotRunning","InstanceNotRunning","CommandNotApplicable","Invalid"):
                continue
            raw = inv.output or ""
            try:
                if re.fullmatch(r"[A-Za-z0-9+/=\\s]+", raw) and len(raw.strip()) % 4 == 0:
                    raw = base64.b64decode(raw, validate=True).decode("utf-8","replace")
            except Exception: pass
            print("GOOFISH_CLOUD_ASSISTANT_STATUS=" + status)
            print("GOOFISH_EXIT_CODE=" + str(inv.exit_code))
            print("GOOFISH_ERROR_CODE=" + str(getattr(inv, "error_code", "")))
            print("GOOFISH_ERROR_INFO=" + str(getattr(inv, "error_info", "")))
            print("GOOFISH_INVOKE_RECORD_STATUS=" + str(getattr(inv, "invoke_record_status", "")))
            # Never print the full command or secret-bearing output.
            for line in raw.splitlines():
                if line.startswith("GOOFISH_"): print(line)
            if status == "Success" and int(inv.exit_code or 0) == 0 and "GOOFISH_CONTAINER_HEALTHY=true" in raw:
                return 0
            print("GOOFISH_DEPLOY_LOG_TAIL=" + raw[-3500:])
            return 15
        print("GOOFISH_DEPLOY_ERROR=CLOUD_ASSISTANT_TIMEOUT"); return 16
    except Exception as exc:
        print("GOOFISH_DEPLOY_API_ERROR=" + type(exc).__name__); return 17

if __name__ == "__main__":
    sys.exit(main())
