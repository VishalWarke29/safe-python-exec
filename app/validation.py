import ast
from typing import Tuple, Optional

MAX_SCRIPT_LENGTH = 100_000  # 100KB
BLOCKED_KEYWORDS = {'exec', 'eval', 'compile', 'importlib', '__import__'}

def validate_script(src: str) -> Tuple[bool, Optional[str]]:
    # Size limit
    if not isinstance(src, str) or not src.strip():
        return False, "Missing or empty 'script'"
    if len(src) > MAX_SCRIPT_LENGTH:
        return False, f"Script exceeds maximum length of {MAX_SCRIPT_LENGTH} bytes"

    # Parse & basic checks
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return False, f"SyntaxError: {e}"

    has_main = False
    for node in ast.walk(tree):
        # require top-level zero-arg main()
        if isinstance(node, ast.FunctionDef) and node.name == "main":
            if (len(node.args.args) == 0) and not node.args.vararg and not node.args.kwarg:
                has_main = True
            else:
                return False, "main() must take zero arguments"
        # block risky identifiers/imports
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in BLOCKED_KEYWORDS:
                return False, f"Use of {node.func.id}() is not allowed"
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for n in node.names:
                if any(b in n.name for b in BLOCKED_KEYWORDS):
                    return False, f"Import of {n.name} is not allowed"

    if not has_main:
        return False, "Script must contain a top-level main() function"
    return True, None

def clamp_text(s: str, max_len: int = 1_000_000) -> str:
    return s if len(s) <= max_len else s[:max_len] + "\n[truncated]"