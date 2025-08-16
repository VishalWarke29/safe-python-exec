# Safe Python Script Execution Service

A minimal service that accepts a Python script, executes a `main()` function **safely**, and returns:
```json
{ "result": <any JSON-serializable>, "stdout": "<captured prints>\n" }
```

This repository includes:
- A **Flask** API (`/execute`, `/healthz`)
- A lightweight **sandbox** for user code
  - **Local/Docker:** uses `nsjail` when available (requires extra container caps)
  - **Cloud Run:** automatically **skips** nsjail (not supported there) and enforces **in-process** safety (no network, rlimits, short timeout)
- A **Dockerfile** (multi-stage) and step-by-step **Cloud Run** deployment
- Basic **validation** (syntax, `main()` presence/signature, blocked keywords)
- Unit **tests** for happy-path & error cases

---

## Contents

- [API Contract](#api-contract)
- [Security Model](#security-model)
- [Project Layout](#project-layout)
- [Prerequisites](#prerequisites)
- [Run Options](#run-options)
  - [A) Local (venv)](#a-local-venv)
  - [B) Docker (with nsjail locally)](#b-docker-with-nsjail-locally)
  - [C) Cloud Run (no nsjail)](#c-cloud-run-no-nsjail)
- [Testing](#testing)
- [Configuration](#configuration)
- [Troubleshooting](#troubleshooting)
- [FAQ](#faq)

---

## API Contract

### `POST /execute`
**Request body**
```json
{
  "script": "def main():\n    print('hello')\n    return {'x': 1}"
}
```
**Rules**
- The script **must** define a top-level **zero-argument** `main()` function.
- `main()` must **return a JSON-serializable object** (dict, list, str, int, float, bool, None).
- All `print()` output is captured and returned as `stdout`.


### `GET /healthz`
Returns `{"ok": true}` when the service is up.

---

## Security Model

### Local / Docker (with nsjail)
- Runs user code in an **nsjail** with:
  - read-only mounts for system dirs
  - a **writable** per-request `/work` dir (bind-mounted)
  - short **time limit** (5–12s end-to-end)
  - no network (you can disable network via jail options or rely on the runner's patch)
- Requires extra container capabilities (`SYS_ADMIN`, `NET_ADMIN`, etc.).

### Cloud Run (no nsjail support)
- Cloud Run’s fully managed platform **does not allow** the additional kernel caps nsjail needs. The app auto-detects Cloud Run and **skips** nsjail.
- In-process “soft” sandbox still applied:
  - **Network disabled** (socket monkey-patch)
  - **rlimits** (CPU ~2s, address space ~256MiB, file size ~5MiB)
  - per-request **temp directory**
  - short **timeout**
- The container itself runs under Google’s **gVisor** sandbox on Cloud Run.

> If hard nsjail is mandatory in prod, deploy to **GKE** or **Compute Engine** where you control capabilities.


---

## Project Layout

```
safe-python-exec/
├─ app/
│  ├─ server.py        # Flask API; chooses nsjail or local fallback automatically
│  ├─ runner.py        # Loads /work/user_script.py, captures prints, validates return
│  └─ validation.py    # AST-based validation and basic script checks
├─ tests/
│  └─ test_scripts.py  # Examples
├─ requirements.txt
├─ Dockerfile
└─ README.md
```

---

## Prerequisites

- **Python 3.11** recommended for local runs (wheels available for NumPy/Pandas).
- **Docker** (optional, for containerized runs).
- **gcloud CLI** (for Cloud Run deployment) with a Google Cloud Project & billing enabled.

`requirements.txt` (container-friendly pins):
```text
flask==3.0.3
numpy>=1.26,<3
pandas>=2.2,<3
```

> On Apple Silicon, prefer Python 3.11. Python 3.13 may try to build heavy deps from source.

---

## Run Options

### A) Local (venv)

```bash
# from repo root
python3.11 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt

# start the API (PORT defaults to 8080)
python3 -m app.server
```

Test:
```bash
curl -sS http://localhost:8080/healthz
curl -sS http://localhost:8080/execute   -H "Content-Type: application/json"   -d '{"script":"def main():
    print("hello")
    return {"x":1}"}'
```

Expected:
```json
{"result":{"x":1},"stdout":"hello
"}
```

> If port 8080 is in use, run `PORT=9090 python -m app.server` and curl `http://localhost:9090`.

---

### B) Docker (with nsjail locally)

Build:
```bash
docker build -t py-sandbox .
```

Run with required capabilities:
```bash
docker run --rm -p 9090:8080   --name py-sandbox   --cap-add SYS_ADMIN   --cap-add NET_ADMIN   --cap-add SYS_CHROOT   --cap-add SETUID   --cap-add SETGID   --security-opt seccomp=unconfined   --security-opt apparmor=unconfined   --cgroupns=host   py-sandbox
```

Test:
```bash
curl -sS http://localhost:9090/healthz
curl -sS http://localhost:9090/execute   -H "Content-Type: application/json"   -d '{"script":"def main():
    print("hello from docker")
    return {"ok":True}"}'
```

If you see “Operation not permitted” in diagnostics, you didn’t run with the caps above. If `/proc` mount still fails on your host, switch `--proc_ro` to `--disable_proc` in `server.py`’s `_nsjail_cmd()` and rebuild.

**Apple Silicon build (optional):**
```bash
docker buildx build --platform linux/amd64 -t py-sandbox .
```

---

### C) Cloud Run (no nsjail)

> This path uses the same codebase. The app detects Cloud Run (`K_SERVICE`) and auto-skips nsjail while keeping the in-process safety.

#### 1) Configure your project
```bash
export PROJECT_ID=YOUR_PROJECT_ID         # your project ID
export REGION=us-central1       # choose your region
gcloud config set project $PROJECT_ID

gcloud services enable run.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com
```

#### 2) Create Artifact Registry (one-time)
```bash
gcloud artifacts repositories create py-sandbox   --repository-format=docker   --location=$REGION   --description="Safe Python Exec images"
```

#### 3) Build & push
```bash
gcloud builds submit --tag $REGION-docker.pkg.dev/$PROJECT_ID/py-sandbox/safe-python-exec:v1
```

#### 4) Deploy
```bash
gcloud run deploy safe-python-exec \
  --image $REGION-docker.pkg.dev/$PROJECT_ID/py-sandbox/safe-python-exec:v1 \
  --region $REGION \
  --platform managed \
  --allow-unauthenticated \
  --port 8080 \
  --cpu 1 \
  --memory 512Mi \
  --timeout 15s \
  --max-instances 3 \
  --set-env-vars=PYTHONUNBUFFERED=1,DISABLE_NETWORK=1
```

Grab the service URL from the output, then test:
```bash
SERVICE_URL="https://safe-python-exec-xxxxxxxxx-uc.a.run.app"

curl -sS $SERVICE_URL/

curl -sS $SERVICE_URL/healthz

curl -sS $SERVICE_URL/execute   -H "Content-Type: application/json"   -d '{"script":"def main():
    print("hello from cloud")
    return {"cloud":True}"}'
```

Expected:
```json
{"result":{"cloud":true},"stdout":"hello from cloud"}
```

---

## Testing

Run unit tests locally:
```bash
python -m unittest -v
# or a single test
python -m unittest -v tests.test_scripts.TestScriptExecution.test_valid_script
```

Example failing case (non-serializable return) should surface as:
```
{"error":"Invalid return value: main() must return JSON-serializable data.","stdout":""}
```

---

## Configuration

Environment variables:
- `PORT` — server port (default `8080`)
- `DISABLE_NETWORK=1` — instructs the runner to block all socket operations
- `K_SERVICE` — auto-set by Cloud Run; used to skip nsjail there

Runtime behavior:
- **Local/Docker:** uses `nsjail` if present (and container caps are granted)
- **Cloud Run:** auto-skip nsjail; applies soft sandbox (network off + rlimits)

Dependency pins (container):
```text
flask==3.0.3
numpy>=1.26,<3
pandas>=2.2,<3
```

---

## Troubleshooting

- **curl: connection refused**
  - The server isn’t running or wrong port. Start the service and verify with `lsof -i :8080`.
- **nsjail “Operation not permitted”**
  - You must run the container with the `--cap-add` / `--security-opt` flags shown above.
- **/proc mount errors inside nsjail**
  - Replace `--proc_ro` with `--disable_proc` in `_nsjail_cmd()` and rebuild.
- **NumPy/Pandas fail to install on macOS**
  - Use Python **3.11** locally (wheels available), or run via Docker image.
- **Cloud Run deploy fails: billing / permissions**
  - Ensure billing is linked to the project and you’re `roles/run.admin` or equivalent.
- **Docker build on Apple Silicon**
  - Use `docker buildx build --platform linux/amd64 …` or rely on Cloud Build (recommended).

---

## FAQ

**Q: Why not use nsjail on Cloud Run?**  
Cloud Run doesn’t allow the kernel capabilities nsjail needs. The service ships with nsjail for local/Docker runs, and automatically switches to a soft sandbox on Cloud Run. Cloud Run itself uses gVisor for container isolation.

**Q: Can user scripts import external packages?**  
They can import what’s installed in the image (`flask`, `numpy`, `pandas`, stdlib). No network means no runtime pip installs.

**Q: How do we store or stream large output?**  
This sample captures prints into a text file per request and returns it in the JSON response. For large outputs, consider writing to GCS and returning a link.

**Q: How do we prevent infinite loops?**  
The runner enforces rlimits (CPU) and the parent process enforces a short wall timeout. You can tune these in code.

---

# VISHAL WARKE