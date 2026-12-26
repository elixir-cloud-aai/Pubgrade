#!/usr/bin/env bash
# Runs an image of the updater as the chart does (`helm/templates/updater/`),
# against a stub of the Kubernetes API and of Pubgrade (`updater_stub.py`), and
# checks that it reports the build that succeeded, and only that one: with the
# image's own user, and with an arbitrary user ID as on OpenShift. Needs
# Docker on Linux (host network), Python and OpenSSL.
# Usage: tests/updater.sh <image>

set -euo pipefail

image="$1"
root="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"
name="pubgrade-updater-test-$$"
stub=""

cleanup() {
  docker rm --force "${name}" > /dev/null 2>&1 || true
  [ -z "${stub}" ] || kill "${stub}" 2> /dev/null || true
  rm -rf "${work}"
}
trap cleanup EXIT

# The service account's files, as Kubernetes mounts them into pods; readable
# for any user ID, the certificate's key only for the stub
account="${work}/account"
mkdir "${account}"
printf 'service-account-token' > "${work}/token"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=kubernetes \
  -addext 'subjectAltName=IP:127.0.0.1' \
  -keyout "${work}/tls.key" -out "${work}/ca.crt" 2> /dev/null
cp "${work}/token" "${work}/ca.crt" "${account}/"
printf 'builds' > "${account}/namespace"
chmod 755 "${account}"
chmod 644 "${account}"/*

python3 "${root}/updater_stub.py" "${work}" 2> "${work}/stub.log" &
stub="$!"
for _ in $(seq 1 50); do
  [ -f "${work}/ports" ] && break
  sleep 0.2
done
if [ ! -f "${work}/ports" ]; then
  echo "::error::Stub of the Kubernetes API and of Pubgrade did not start"
  cat "${work}/stub.log"
  exit 1
fi
read -r kubernetes pubgrade < "${work}/ports"

expected='{"path": "/repositories/repo/builds/done", "token": "token-done", "body": {"id": "done"}}'

# Start the updater, with extra arguments of `docker run`, and check its reports
check() {
  local user="$1" reports=""
  shift
  : > "${work}/reports"
  docker run --detach --name "${name}" --network host \
    --read-only --cap-drop ALL --security-opt no-new-privileges "$@" \
    --volume "${account}:/var/run/secrets/kubernetes.io/serviceaccount:ro" \
    --env KUBERNETES_SERVICE_HOST=127.0.0.1 \
    --env KUBERNETES_SERVICE_PORT="${kubernetes}" \
    --env NAMESPACE=builds \
    --env BROKER_URL="http://127.0.0.1:${pubgrade}" \
    "${image}" > /dev/null
  # Two rounds of the updater (every 5 seconds), so that it keeps running
  for _ in $(seq 1 60); do
    [ "$(wc -l < "${work}/reports")" -ge 2 ] && break
    sleep 0.5
  done
  reports="$(sort -u "${work}/reports")"
  if [ "$(wc -l < "${work}/reports")" -lt 2 ] || [ "${reports}" != "${expected}" ]; then
    echo "::error::Updater (${user}): unexpected reports '${reports}', expected '${expected}' twice"
    docker logs "${name}"
    cat "${work}/stub.log"
    return 1
  fi
  docker rm --force "${name}" > /dev/null
  echo "OK: updater reports builds (${user})"
}

# Kubernetes only starts the image with `runAsNonRoot`, the chart's default,
# if its user is a number
user="$(docker image inspect --format '{{.Config.User}}' "${image}")"
if [[ ! "${user}" =~ ^[1-9][0-9]*(:[0-9]+)?$ ]]; then
  echo "::error::The image's user '${user}' isn't the ID of a non-root user"
  exit 1
fi

check "user ${user} of the image"
check "arbitrary user ID" --user 12345:0
