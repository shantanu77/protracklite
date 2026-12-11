#!/usr/bin/env bash
set -euo pipefail

REMOTE_HOST="${REMOTE_HOST:-root@37.27.6.17}"
REMOTE_APP_DIR="${REMOTE_APP_DIR:-/opt/protracklite}"
REMOTE_ENV_FILE="${REMOTE_ENV_FILE:-/etc/protracklite.env}"
SSH_KEY="${SSH_KEY:-/home/shantanu/mykey.key}"
SSH_OPTS=(-i "$SSH_KEY" -o StrictHostKeyChecking=no)
TIMESTAMP="$(date +%Y%m%d%H%M%S)"
ARCHIVE_NAME="protracklite-${TIMESTAMP}.tar.gz"
REMOTE_TMP="/tmp/${ARCHIVE_NAME}"

require_clean_worktree() {
  if ! git diff --quiet || ! git diff --cached --quiet; then
    echo "Refusing to deploy with unstaged or uncommitted changes."
    echo "Commit or stash your changes first."
    exit 1
  fi
}

push_code() {
  if [[ "${SKIP_PUSH:-0}" == "1" ]]; then
    echo "Skipping git push because SKIP_PUSH=1."
    return
  fi
  echo "Pushing main to origin..."
  git push origin main
}

build_archive() {
  echo "Building release archive..."
  git archive --format=tar.gz -o "$ARCHIVE_NAME" HEAD
}

upload_archive() {
  echo "Uploading archive to ${REMOTE_HOST}..."
  scp "${SSH_OPTS[@]}" "$ARCHIVE_NAME" "${REMOTE_HOST}:${REMOTE_TMP}"
}

deploy_remote() {
  echo "Deploying on ${REMOTE_HOST}..."
  ssh "${SSH_OPTS[@]}" "$REMOTE_HOST" \
    "set -euo pipefail
    mkdir -p '${REMOTE_APP_DIR}'
    tar -xzf '${REMOTE_TMP}' -C '${REMOTE_APP_DIR}'
    rm -f '${REMOTE_TMP}'
    if [ ! -f '${REMOTE_ENV_FILE}' ] && [ -f '${REMOTE_APP_DIR}/.env' ]; then
      cp '${REMOTE_APP_DIR}/.env' '${REMOTE_ENV_FILE}'
      chmod 600 '${REMOTE_ENV_FILE}'
    fi
    cd '${REMOTE_APP_DIR}'
    python3 -m venv .venv
    .venv/bin/pip install --upgrade pip
    .venv/bin/pip install -r requirements.txt
    install -m 644 deploy/protracklite.service /etc/systemd/system/protracklite.service
    install -m 644 deploy/protracklite-effort-reminder.service /etc/systemd/system/protracklite-effort-reminder.service
    install -m 644 deploy/protracklite-effort-reminder.timer /etc/systemd/system/protracklite-effort-reminder.timer
    install -m 644 deploy/protracklite-list-target-reminder.service /etc/systemd/system/protracklite-list-target-reminder.service
    install -m 644 deploy/protracklite-list-target-reminder.timer /etc/systemd/system/protracklite-list-target-reminder.timer
    install -m 644 deploy/protracklite-list-activity-digest.service /etc/systemd/system/protracklite-list-activity-digest.service
    install -m 644 deploy/protracklite-performance-digest.service /etc/systemd/system/protracklite-performance-digest.service
    install -m 644 deploy/protracklite-list-activity-digest.timer /etc/systemd/system/protracklite-list-activity-digest.timer
    install -m 644 deploy/protracklite-performance-digest.timer /etc/systemd/system/protracklite-performance-digest.timer
    install -m 644 deploy/protracklite-team-goal-digest.service /etc/systemd/system/protracklite-team-goal-digest.service
    install -m 644 deploy/protracklite-team-goal-digest.timer /etc/systemd/system/protracklite-team-goal-digest.timer
    install -m 644 deploy/protracklite-capacity-digest.service /etc/systemd/system/protracklite-capacity-digest.service
    install -m 644 deploy/protracklite-capacity-digest.timer /etc/systemd/system/protracklite-capacity-digest.timer
    install -m 644 deploy/protracklite-manager-effort-digest.service /etc/systemd/system/protracklite-manager-effort-digest.service
    install -m 644 deploy/protracklite-manager-effort-digest.timer /etc/systemd/system/protracklite-manager-effort-digest.timer
    install -m 644 deploy/protracklite-monthly-attendance-effort.service /etc/systemd/system/protracklite-monthly-attendance-effort.service
    install -m 644 deploy/protracklite-monthly-attendance-effort.timer /etc/systemd/system/protracklite-monthly-attendance-effort.timer
    install -m 644 deploy/protracklite-monthly-work-report.service /etc/systemd/system/protracklite-monthly-work-report.service
    install -m 644 deploy/protracklite-monthly-work-report.timer /etc/systemd/system/protracklite-monthly-work-report.timer
    systemctl daemon-reload
    systemctl enable --now protracklite-effort-reminder.timer
    systemctl disable --now protracklite-list-target-reminder.timer || true
    systemctl enable --now protracklite-list-activity-digest.timer
    systemctl enable --now protracklite-capacity-digest.timer
    systemctl enable --now protracklite-manager-effort-digest.timer
    systemctl enable --now protracklite-monthly-attendance-effort.timer
    systemctl restart protracklite
    systemctl enable --now protracklite-monthly-work-report.timer
    systemctl enable --now protracklite-performance-digest.timer
    systemctl enable --now protracklite-team-goal-digest.timer
    systemctl --no-pager --full status protracklite
    systemctl --no-pager --full status protracklite-effort-reminder.timer
    systemctl --no-pager --full status protracklite-list-activity-digest.timer
    systemctl --no-pager --full status protracklite-capacity-digest.timer
    systemctl --no-pager --full status protracklite-manager-effort-digest.timer
    systemctl --no-pager --full status protracklite-monthly-attendance-effort.timer
    systemctl --no-pager --full status protracklite-team-goal-digest.timer
    "
}

cleanup() {
  rm -f "$ARCHIVE_NAME"
}

main() {
  require_clean_worktree
  trap cleanup EXIT
  push_code
  build_archive
  upload_archive
  deploy_remote
  echo "Deployment complete."
}

main "$@"
