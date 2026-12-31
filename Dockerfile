FROM python:3.11-slim
ENV ALUMNX_ENV=production PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SCALE_SQLITE_PATH=/data/alumnx.db
WORKDIR /srv
COPY requirements.txt requirements-scale.txt ./
RUN pip install --no-cache-dir -r requirements-scale.txt && useradd --create-home assistant && mkdir /data && chown assistant:assistant /data
COPY app/ app/
COPY web/ web/
COPY scripts/setup_semantic.py scripts/index_knowledge.py scripts/__init__.py scripts/
COPY --chown=assistant:assistant data/overview.pdf data/overview.pdf
RUN chown assistant:assistant /srv/data
USER assistant
RUN python -m scripts.setup_semantic && python -m scripts.index_knowledge
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=4s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/ready',timeout=3)"
CMD ["python","-m","uvicorn","app.scale:app","--host","0.0.0.0","--port","8000","--no-access-log"]
