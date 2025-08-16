# # FROM python:3.11-slim
# # ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
# # WORKDIR /app
# # COPY app/ /app/app/
# # RUN pip install flask==3.0.3
# # EXPOSE 8080
# # CMD ["python", "-m", "app.server"]

# # ---------- Stage 1: build nsjail ----------
# FROM debian:bookworm-slim AS nsjail-builder

# ENV DEBIAN_FRONTEND=noninteractive
# RUN apt-get update && apt-get install -y --no-install-recommends \
#     git build-essential make gcc g++ pkg-config flex bison \
#     protobuf-compiler libprotobuf-dev libprotoc-dev \
#     libcap-dev libnl-3-dev libnl-route-3-dev ca-certificates \
#  && rm -rf /var/lib/apt/lists/*

# RUN git clone --depth=1 https://github.com/google/nsjail /tmp/nsjail \
#  && make -C /tmp/nsjail -j"$(nproc)"

# # ---------- Stage 2: runtime (Python + nsjail + app) ----------
# FROM python:3.11-slim

# ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 DEBIAN_FRONTEND=noninteractive

# # nsjail runtime deps (protobuf .so, nl/cap libs, certs)
# RUN apt-get update && apt-get install -y --no-install-recommends \
#     libnl-3-200 libnl-route-3-200 libcap2-bin ca-certificates \
#     libprotobuf-dev \
#  && rm -rf /var/lib/apt/lists/*

# # nsjail binary from builder
# COPY --from=nsjail-builder /tmp/nsjail/nsjail /usr/local/bin/nsjail

# # app
# WORKDIR /app
# COPY requirements.txt /app/requirements.txt
# RUN pip install -r requirements.txt
# COPY app/ /app/app/

# # make sure files are readable (we’ll run as root for nsjail capability)
# RUN chmod -R a+rX /app

# EXPOSE 8080
# CMD ["python", "-m", "app.server"]

FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

# Install deps
COPY requirements.txt /app/requirements.txt
RUN pip install -r requirements.txt

# Copy app
COPY app/ /app/app/

EXPOSE 8080
# Flask dev server is OK for this use-case; swap to gunicorn below for hardening
# CMD ["python", "-m", "app.server"]
# add to requirements.txt: gunicorn==21.2.0
CMD ["gunicorn", "-w", "2", "-k", "gthread", "-b", "0.0.0.0:8080", "--timeout", "15", "app.server:app"]