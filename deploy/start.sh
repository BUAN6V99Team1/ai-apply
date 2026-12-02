#!/bin/sh
# Start the workspace. Paid execution stays OFF until an administrator switches it on
# (deploy/as-app.sh python -m aiapply.admin paid on); the OpenAI key is read from the OPENAI_API_KEY environment variable.
#
# Hosts mount the persistent volume owned by root, so the container starts as root only long enough to give the data
# directory to the unprivileged app user (uid 10001), then runs the app as that user.
set -e
DATA="${AIAPPLY_DATA_ROOT:-/data}"
if [ "$(id -u)" = "0" ]; then
  mkdir -p "$DATA"
  chown -R app:app "$DATA"
  exec setpriv --reuid=app --regid=app --init-groups env HOME=/home/app "$0" "$@"
fi
mkdir -p "$DATA"
# Error details: the browser shows only the exception type; full tracebacks go to the host's private logs.
exec streamlit run streamlit_app.py --server.address 0.0.0.0 --server.port "${PORT:-8501}" \
     --server.headless true --server.enableXsrfProtection true --browser.gatherUsageStats false \
     --client.showErrorDetails type
