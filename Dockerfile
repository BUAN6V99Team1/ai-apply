# AI Apply: one container for the Streamlit workspace. State (accounts, documents, spending ledger) lives only under
# /data, which must be a persistent volume. Secrets come from the environment (never baked into the image).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AIAPPLY_DATA_ROOT=/data \
    AIAPPLY_NO_DOTENV=1 \
    PORT=8501

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY aiapply ./aiapply
COPY data ./data
COPY evidence ./evidence
COPY .streamlit ./.streamlit
COPY streamlit_app.py ./
COPY deploy ./deploy

RUN useradd --create-home --uid 10001 app && mkdir -p /data && chown app:app /data && chmod +x deploy/*.sh
# No USER line: deploy/start.sh starts as root only to give the mounted volume to the app user (uid 10001), then
# runs the app as that user (setpriv). Maintenance commands go through deploy/as-app.sh for the same reason.

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:%s/_stcore/health' % os.environ.get('PORT','8501'),timeout=4)"
CMD ["deploy/start.sh"]
