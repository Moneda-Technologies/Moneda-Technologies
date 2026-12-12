#!/usr/bin/env bash
# Consume a verified CI image bundle. Never fetch/reset/build or roll back data.
set -euo pipefail
bundle="${1:?bundle directory required}"
commit="${2:?full commit SHA required}"
manifest_hash="${3:?trusted CI manifest checksum required}"
project="${4:?reviewed existing Compose project name required}"
[[ "$commit" =~ ^[0-9a-f]{40}$ && "$manifest_hash" =~ ^[0-9a-f]{64}$ && "$project" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || exit 2
appdir=/opt/apps/moneda/calculator
bundle=$(realpath "$bundle")
[[ "$bundle" == "$appdir/releases/"* ]] || exit 2
for tool in python3 docker flock curl sha256sum; do command -v "$tool" >/dev/null; done
[[ -f "$appdir/.env" ]] || { echo 'Runtime configuration missing' >&2; exit 1; }
# The manifest hash arrives separately from the artifact through the CI job output.
printf '%s  %s\n' "$manifest_hash" "$bundle/manifest.json" | sha256sum --check --status
python3 "$bundle/release.py" verify "$bundle" "$commit"
python3 - "$bundle/release-gates.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1]))
expected={'mongodb_replica_set_acceptance','trusted_target_and_restore','database_compatible_rollback'}
if data.get('schema_version')!=1 or set(data.get('gates',{}))!=expected or any(g.get('status')!='PASS' for g in data['gates'].values()): raise SystemExit('Release gates remain blocked')
PY
exec 9>>"$appdir/.deployment.lock"
flock -n 9 || { echo 'Another deployment is active' >&2; exit 1; }
export MONEDA_APP_DIRECTORY="$appdir" MONEDA_COMPOSE_PROJECT="$project"
export MONEDA_BACKEND_IMAGE="moneda-release-backend:$commit" MONEDA_FRONTEND_IMAGE="moneda-release-frontend:$commit"
# Require the existing project; never create substitute database or file volumes.
for volume in "${project}_moneda_pdfs" "${project}_moneda_uploads"; do docker volume inspect "$volume" >/dev/null; done
docker network inspect "${project}_default" >/dev/null
for service in backend frontend; do
  [[ -n "$(docker ps -aq --filter "label=com.docker.compose.project=$project" --filter "label=com.docker.compose.service=$service")" ]] || { echo 'Existing target service missing' >&2; exit 1; }
done
# Keep prior image identities for reviewed rollback, without dumping environment/secrets.
python3 - "$bundle" "$project" <<'PY'
import json,subprocess,sys
from pathlib import Path
rows={}
for service in ('backend','frontend'):
    ids=subprocess.check_output(['docker','ps','-aq','--filter',f'label=com.docker.compose.project={sys.argv[2]}','--filter',f'label=com.docker.compose.service={service}'],text=True).split()
    if len(ids)!=1: raise SystemExit('Ambiguous existing target')
    rows[service]=subprocess.check_output(['docker','inspect',ids[0],'--format','{{.Image}}'],text=True).strip()
with (Path(sys.argv[1])/'previous-images.json').open('x') as out: json.dump(rows,out)
PY
docker load -i "$bundle/images.tar.gz" >/dev/null
python3 - "$bundle/manifest.json" <<'PY'
import json,subprocess,sys
for image in json.load(open(sys.argv[1]))['images'].values():
    actual=subprocess.check_output(['docker','image','inspect',image['tag'],'--format','{{.Id}}'],text=True).strip()
    if actual!=image['id']: raise SystemExit('Loaded image differs from validated artifact')
    platform=subprocess.check_output(['docker','image','inspect',image['tag'],'--format','{{.Os}}/{{.Architecture}}'],text=True).strip()
    server=subprocess.check_output(['docker','version','--format','{{.Server.Os}}/{{.Server.Arch}}'],text=True).strip()
    if platform!=server: raise SystemExit('Artifact platform differs from target')
PY
docker compose --project-name "$project" --env-file "$appdir/.env" -f "$bundle/release.compose.json" up -d --no-build --pull never --no-deps backend frontend
# Bounded application readiness; this is not financial transaction acceptance.
ready=false
for attempt in {1..30}; do
  if curl --fail --silent --max-time 5 http://127.0.0.1:5005/health | python3 -c 'import json,sys; sys.exit(0 if json.load(sys.stdin)["data"]["status"]=="healthy" else 1)' 2>/dev/null && curl --fail --silent --max-time 5 http://127.0.0.1:3005/login >/dev/null; then ready=true; break; fi
  sleep 2
done
[[ "$ready" == true ]] || { echo 'Readiness failed; inspect retained release and previous-images.json. No database rollback performed.' >&2; exit 1; }
python3 - "$bundle" "$project" <<'PY'
import json,subprocess,sys
from pathlib import Path
root=Path(sys.argv[1]); manifest=json.loads((root/'manifest.json').read_text())
for service,image in manifest['images'].items():
    ids=subprocess.check_output(['docker','ps','-q','--filter',f'label=com.docker.compose.project={sys.argv[2]}','--filter',f'label=com.docker.compose.service={service}'],text=True).split()
    if len(ids)!=1: raise SystemExit('Ambiguous running target')
    actual=subprocess.check_output(['docker','inspect',ids[0],'--format','{{.Image}}'],text=True).strip()
    if actual!=image['id']: raise SystemExit('Running image mismatch')
with (root/'deployed.json').open('x') as out: json.dump({'source_sha':manifest['source_sha'],'images':manifest['images']},out)
PY
echo "Release $commit passed application readiness; financial gates remain a separate prerequisite."
