# # Runs the user script's main() and captures prints to stdout.txt (in the same dir)
# import importlib.util, io, json, traceback, types, contextlib
# from pathlib import Path

# def load_module_from_path(name, path):
#     spec = importlib.util.spec_from_file_location(name, path)
#     mod = importlib.util.module_from_spec(spec)
#     spec.loader.exec_module(mod)
#     return mod

# def run():
#     buf = io.StringIO()
#     payload = {}
#     try:
#         here = Path(__file__).resolve().parent
#         user_script_path = here / "user_script.py"
#         mod = load_module_from_path("user_script", str(user_script_path))
#         if not hasattr(mod, "main") or not isinstance(mod.main, types.FunctionType):
#             payload = {"ok": False, "error": "No main() function found."}
#         else:
#             with contextlib.redirect_stdout(buf):
#                 ret = mod.main()
#             try:
#                 json.dumps(ret)  # ensure JSON-serializable
#             except TypeError:
#                 payload = {"ok": False, "error": "Invalid return value: main() must return JSON-serializable data."}
#             else:
#                 payload = {"ok": True, "result": ret}
#     except Exception:
#         payload = {"ok": False, "error": traceback.format_exc()}

#     try:
#         (Path(__file__).resolve().parent / "stdout.txt").write_text(buf.getvalue(), encoding="utf-8")
#     except Exception:
#         pass

#     print(json.dumps(payload))

# if __name__ == "__main__":
#     run()
    
    
# ------------------------- ^ With docker ^ -------------------------



"""
Runner: loads /work/user_script.py, calls main(), captures prints to stdout.txt,
and emits a single JSON line to stdout:
  {"ok": True, "result": ...}  or  {"ok": False, "error": "..."}
"""

import importlib.util
import io
import json
import traceback
import types
import contextlib
import os
import socket
from pathlib import Path

# ---------- Soft sandbox helpers (used on Cloud Run / local fallback) ----------

def _disable_network():
    """Monkey-patch socket so any network attempt fails immediately."""
    class _BlockedSocket(socket.socket):
        def __new__(cls, *a, **k):
            raise OSError("Network disabled")
    try:
        socket.socket = _BlockedSocket  # type: ignore
        socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(OSError("Network disabled"))
        socket.getaddrinfo = lambda *a, **k: (_ for _ in ()).throw(OSError("Network disabled"))
        socket.gethostbyname = lambda *a, **k: (_ for _ in ()).throw(OSError("Network disabled"))
        socket.gethostbyname_ex = lambda *a, **k: (_ for _ in ()).throw(OSError("Network disabled"))
        socket.gethostbyaddr = lambda *a, **k: (_ for _ in ()).throw(OSError("Network disabled"))
    except Exception:
        # Best effort: if patching fails, we still proceed
        pass

def _apply_rlimits():
    """Tighten a few rlimits (best effort; no-op on platforms that lack resource)."""
    try:
        import resource

        # ~2s CPU time for the user script; wall clock still limited by parent proc timeout
        resource.setrlimit(resource.RLIMIT_CPU, (2, 2))

        # Address space ~256 MiB
        MEM = 256 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (MEM, MEM))

        # Max file size ~5 MiB
        resource.setrlimit(resource.RLIMIT_FSIZE, (5 * 1024 * 1024, 5 * 1024 * 1024))

        # Open files cap (optional, modest)
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
        except Exception:
            pass

        # No core dumps
        try:
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        except Exception:
            pass

    except Exception:
        # Not fatal on macOS/Windows or restricted envs
        pass

# ------------------------------------------------------------------------------

def load_module_from_path(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    assert spec and spec.loader
    spec.loader.exec_module(mod)  # type: ignore[attribute-defined-outside-init]
    return mod

def run():
    # Soft locks if requested (Cloud Run passes DISABLE_NETWORK=1 via server)
    if os.getenv("DISABLE_NETWORK", "1") == "1":
        _disable_network()
    _apply_rlimits()

    buf = io.StringIO()
    payload = {}
    try:
        here = Path(__file__).resolve().parent
        user_script_path = here / "user_script.py"

        mod = load_module_from_path("user_script", str(user_script_path))
        if not hasattr(mod, "main") or not isinstance(mod.main, types.FunctionType):
            payload = {"ok": False, "error": "No main() function found."}
        else:
            with contextlib.redirect_stdout(buf):
                ret = mod.main()

            # Ensure the return value is JSON-serializable
            try:
                json.dumps(ret)
            except TypeError:
                payload = {
                    "ok": False,
                    "error": "Invalid return value: main() must return JSON-serializable data."
                }
            else:
                payload = {"ok": True, "result": ret}

    except Exception:
        payload = {"ok": False, "error": traceback.format_exc()}

    # Persist captured prints next to runner.py (i.e., /work/stdout.txt in the jail)
    try:
        (Path(__file__).resolve().parent / "stdout.txt").write_text(buf.getvalue(), encoding="utf-8")
    except Exception:
        pass

    # Emit exactly one JSON line to stdout for the parent process to parse
    print(json.dumps(payload))

if __name__ == "__main__":
    run()