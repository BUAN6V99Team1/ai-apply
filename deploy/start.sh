#!/bin/sh
# Start the workspace. Paid execution stays OFF until an administrator switches it on
# (python -m aiapply.admin paid on); the OpenAI key is read from the OPENAI_API_KEY environment variable.
set -e
mkdir -p "${AIAPPLY_DATA_ROOT:-/data}"
exec streamlit run streamlit_app.py --server.address 0.0.0.0 --server.port "${PORT:-8501}" \
     --server.headless true --server.enableXsrfProtection true --browser.gatherUsageStats false
