#!/bin/sh
# Run a maintenance command as the app user, so files it creates in the data volume stay writable by the app.
# Host shells (fly ssh console, railway ssh, docker exec) usually open as root. Examples:
#   deploy/as-app.sh python -m aiapply.admin add-user USERNAME --name "Display Name"   (asks for the password)
#   deploy/as-app.sh python -m aiapply.admin paid status
#   deploy/as-app.sh python deploy/backup.py /data/backups
set -e
if [ "$(id -u)" = "0" ]; then
  exec setpriv --reuid=app --regid=app --init-groups env HOME=/home/app "$@"
fi
exec "$@"
