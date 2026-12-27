FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SJ_HOME=/srv/state SJ_FONT=/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc SJ_BOLD=/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc SJ_SERIF=/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends fonts-wqy-zenhei fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY engine/requirements.txt base.txt
COPY team/requirements.txt team.txt
RUN pip install --no-cache-dir -r base.txt -r team.txt && pip check
RUN mkdir -p /srv/state && chown 10001:10001 /srv/state
COPY engine/ engine/
COPY assets/lookbook.png assets/demo.mp4 assets/
COPY team/pipeline/ pipeline/
USER 10001:10001
CMD ["python","-m","uvicorn","pipeline.api:app","--host","0.0.0.0","--port","8000","--no-access-log"]
