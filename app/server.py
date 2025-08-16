# import os, json, tempfile, shutil, subprocess
# from pathlib import Path
# from flask import Flask, request, jsonify
# from app.validation import validate_script, clamp_text

# PYTHON_BIN = "python"  # uses your local interpreter inside the container or venv

# app = Flask(__name__)

# def write_job_files(jobdir: Path, script_src: str):
#     (jobdir / "user_script.py").write_text(script_src, encoding="utf-8")
#     runner_src = Path(__file__).parent / "runner.py"
#     shutil.copy(runner_src, jobdir / "runner.py")

# @app.post("/execute")
# def execute():
#     data = request.get_json(force=True, silent=True) or {}
#     script = data.get("script")

#     ok, err = validate_script(script)
#     if not ok:
#         return jsonify(error=err), 422

#     jobdir = Path(tempfile.mkdtemp(prefix="job_"))
#     try:
#         write_job_files(jobdir, script)

#         # LOCAL RUN (no nsjail): run a dedicated Python to execute runner.py
#         proc = subprocess.run(
#             [PYTHON_BIN, str(jobdir / "runner.py")],
#             capture_output=True, text=True, timeout=10
#         )

#         # runner prints exactly one JSON line to stdout
#         try:
#             payload = json.loads(proc.stdout.strip() or "{}")
#         except json.JSONDecodeError:
#             payload = {"ok": False, "error": "Runner emitted non-JSON."}

#         out_path = jobdir / "stdout.txt"
#         captured = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
#         captured = clamp_text(captured, 1_000_000)

#         if payload.get("ok"):
#             return jsonify(result=payload["result"], stdout=captured), 200
#         else:
#             diagnostics = {
#                 "exit_code": proc.returncode,
#                 "stderr": (proc.stderr[-2000:] if proc.stderr else ""),
#                 "runner_stdout_raw": (proc.stdout[:500] if proc.stdout else "")
#             }
#             return jsonify(error=payload.get("error", "Execution failed"), stdout=captured, diagnostics=diagnostics), 422

#     except subprocess.TimeoutExpired:
#         return jsonify(error="Execution timed out", stdout=""), 422
#     finally:
#         shutil.rmtree(jobdir, ignore_errors=True)

# @app.get("/healthz")
# def healthz():
#     return {"ok": True}

# if __name__ == "__main__":
#     # Local dev entrypoint
#     app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))

# ------------------------- ^ Without docker ^ -------------------------




# import os
# import json
# import tempfile
# import shutil
# import subprocess
# from pathlib import Path
# from shutil import which
# from flask import Flask, request, jsonify
# from app.validation import validate_script, clamp_text

# PYTHON_BIN = "/usr/local/bin/python"  # use "python" if running outside Docker

# app = Flask(__name__)

# def write_job_files(jobdir: Path, script_src: str):
#     (jobdir / "user_script.py").write_text(script_src, encoding="utf-8")
#     runner_src = Path(__file__).parent / "runner.py"
#     shutil.copy(runner_src, jobdir / "runner.py")

# def _nsjail_cmd(jobdir: Path):
#     ro_candidates = [
#         "/usr", "/usr/local", "/usr/local/bin", "/usr/local/lib",
#         "/lib", "/lib64", "/bin", "/sbin", "/etc", "/dev"
#     ]
#     cmd = [
#         "nsjail",
#         "-Mo",
#         "--time_limit", "5",
#         "--cwd", "/work",
#         "--bindmount", f"{str(jobdir)}:/work",   # writable
#         "--proc_ro",
#         "--env", "PYTHONUNBUFFERED=1",
#     ]
#     for p in ro_candidates:
#         if os.path.exists(p):
#             cmd += ["--bindmount_ro", f"{p}:{p}"]
#     cmd += ["--", PYTHON_BIN, "/work/runner.py"]
#     return cmd

# @app.post("/execute")
# def execute():
#     data = request.get_json(force=True, silent=True) or {}
#     script = data.get("script")

#     ok, err = validate_script(script)
#     if not ok:
#         return jsonify(error=err), 422

#     jobdir = Path(tempfile.mkdtemp(prefix="job_"))
#     try:
#         write_job_files(jobdir, script)

#         use_nsjail = which("nsjail") is not None
#         if use_nsjail:
#             cmd = _nsjail_cmd(jobdir)
#         else:
#             # local fallback: no jail
#             cmd = [PYTHON_BIN if which(PYTHON_BIN) else "python", str(jobdir / "runner.py")]

#         try:
#             proc = subprocess.run(cmd, capture_output=True, text=True, timeout=12)
#         except FileNotFoundError as e:
#             # nsjail missing or python path wrong
#             return jsonify(error=f"Executor not found: {e}"), 500

#         # runner prints a single JSON line to stdout
#         try:
#             payload = json.loads(proc.stdout.strip() or "{}")
#         except json.JSONDecodeError:
#             payload = {"ok": False, "error": "Runner emitted non-JSON."}

#         # captured prints
#         out_path = jobdir / "stdout.txt"
#         captured = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
#         captured = clamp_text(captured, 1_000_000)

#         meta = {"sandbox": "nsjail" if use_nsjail else "local"}

#         if payload.get("ok"):
#             return jsonify(result=payload["result"], stdout=captured, **meta), 200

#         diagnostics = {
#             "exit_code": proc.returncode,
#             "stderr": (proc.stderr[-2000:] if proc.stderr else ""),
#             "runner_stdout_raw": (proc.stdout[:500] if proc.stdout else "")
#         }
#         # If we tried nsjail and it failed with permission issues, hint at caps
#         if use_nsjail and "Operation not permitted" in diagnostics["stderr"]:
#             diagnostics["hint"] = ("Start the container with extra caps: "
#                 "--cap-add SYS_ADMIN --cap-add NET_ADMIN --cap-add SYS_CHROOT "
#                 "--cap-add SETUID --cap-add SETGID --security-opt seccomp=unconfined "
#                 "--security-opt apparmor=unconfined --cgroupns=host")

#         return jsonify(error=payload.get("error", "Execution failed"),
#                        stdout=captured, diagnostics=diagnostics, **meta), 422

#     except subprocess.TimeoutExpired:
#         return jsonify(error="Execution timed out", stdout=""), 422
#     except Exception as e:
#         # catch-all to avoid 500 HTML
#         return jsonify(error=f"Internal error: {e}"), 500
#     finally:
#         shutil.rmtree(jobdir, ignore_errors=True)

# @app.get("/healthz")
# def healthz():
#     return {"ok": True}

# if __name__ == "__main__":
#     # If you’re running outside Docker locally, this will still work
#     app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
    
    
# ------------------------- ^ With docker ^ -------------------------



"""
Flask API:
  POST /execute  { "script": "<python source with a main()>" }
  GET  /healthz  -> { "ok": true }

Locally / in Docker with extra caps: uses nsjail if present.
On Cloud Run: auto-skips nsjail and uses soft sandboxing in runner.py.
"""

import os
import json
import tempfile
import shutil
import subprocess
from pathlib import Path
from shutil import which
from flask import Flask, request, jsonify
from app.validation import validate_script, clamp_text

# Cloud Run sets K_SERVICE; use it to decide whether to skip nsjail
IN_CLOUDRUN = bool(os.getenv("K_SERVICE"))

# Prefer the container Python when available; fall back to "python" locally.
PYTHON_BIN = "/usr/local/bin/python"

app = Flask(__name__)

def write_job_files(jobdir: Path, script_src: str):
    """Write the user script and copy our runner into the per-request directory."""
    (jobdir / "user_script.py").write_text(script_src, encoding="utf-8")
    runner_src = Path(__file__).parent / "runner.py"
    shutil.copy(runner_src, jobdir / "runner.py")

def _nsjail_cmd(jobdir: Path):
    """
    Build an nsjail command that:
      - gives a writable /work (bind-mounted jobdir)
      - mounts system dirs RO
      - mounts /proc read-only (safer; can be switched to --disable_proc if needed)
    Note: requires docker run with extra capabilities (SYS_ADMIN, etc.).
    """
    ro_candidates = [
        "/usr", "/usr/local", "/usr/local/bin", "/usr/local/lib",
        "/lib", "/lib64", "/bin", "/sbin", "/etc", "/dev"
    ]

    cmd = [
        "nsjail",
        "-Mo",                    # one-shot monitor mode
        "--time_limit", "5",
        "--cwd", "/work",
        "--bindmount", f"{str(jobdir)}:/work",
        "--proc_ro",
        # Environment
        "--env", "PYTHONUNBUFFERED=1",
    ]

    for p in ro_candidates:
        if os.path.exists(p):
            cmd += ["--bindmount_ro", f"{p}:{p}"]

    # Program to run
    cmd += ["--", PYTHON_BIN if which(PYTHON_BIN) else "python", "/work/runner.py"]
    return cmd
@app.get("/")
def index():
    return {"ok": True, "message": "Safe Python Exec service. Try /healthz or POST /execute."}


@app.post("/execute")
def execute():
    data = request.get_json(force=True, silent=True) or {}
    script = data.get("script")

    ok, err = validate_script(script)
    if not ok:
        return jsonify(error=err), 422

    jobdir = Path(tempfile.mkdtemp(prefix="job_"))
    try:
        write_job_files(jobdir, script)

        # Use nsjail only if present AND not on Cloud Run
        use_nsjail = which("nsjail") is not None and not IN_CLOUDRUN

        # Always pass DISABLE_NETWORK=1 so the runner applies soft network-off
        env = os.environ.copy()
        env["DISABLE_NETWORK"] = "1"

        if use_nsjail:
            cmd = _nsjail_cmd(jobdir)
        else:
            cmd = [PYTHON_BIN if which(PYTHON_BIN) else "python", str(jobdir / "runner.py")]

        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=12, env=env)
        except FileNotFoundError as e:
            return jsonify(error=f"Executor not found: {e}"), 500

        try:
            payload = json.loads(proc.stdout.strip() or "{}")
        except json.JSONDecodeError:
            payload = {"ok": False, "error": "Runner emitted non-JSON."}

        out_path = jobdir / "stdout.txt"
        captured = out_path.read_text(encoding="utf-8") if out_path.exists() else ""
        captured = clamp_text(captured, 1_000_000)

        meta = {"sandbox": "nsjail" if use_nsjail else "local"}

        if payload.get("ok"):
            return jsonify(result=payload["result"], stdout=captured, **meta), 200

        diagnostics = {
            "exit_code": proc.returncode,
            "stderr": (proc.stderr[-2000:] if proc.stderr else ""),
            "runner_stdout_raw": (proc.stdout[:500] if proc.stdout else "")
        }
        if use_nsjail and "Operation not permitted" in diagnostics["stderr"]:
            diagnostics["hint"] = (
                "Start the container with extra caps: "
                "--cap-add SYS_ADMIN --cap-add NET_ADMIN --cap-add SYS_CHROOT "
                "--cap-add SETUID --cap-add SETGID --security-opt seccomp=unconfined "
                "--security-opt apparmor=unconfined --cgroupns=host"
            )

        return jsonify(error=payload.get("error", "Execution failed"),
                       stdout=captured, diagnostics=diagnostics, **meta), 422

    except subprocess.TimeoutExpired:
        return jsonify(error="Execution timed out", stdout=""), 422
    except Exception as e:
        return jsonify(error=f"Internal error: {e}"), 500
    finally:
        shutil.rmtree(jobdir, ignore_errors=True)

@app.get("/healthz")
def healthz():
    return {"ok": True}

if __name__ == "__main__":
    # Works the same locally, in Docker, and on Cloud Run
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))


