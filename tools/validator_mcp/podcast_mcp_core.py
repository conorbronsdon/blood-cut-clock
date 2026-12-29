"""Stdlib-only core for a read-only MCP proof of concept over five podcast validators.

Nothing here imports the MCP SDK. The caller supplies only an array of plan
objects and picks one of five fixed tool names. Binary locations, arguments and
environment are never caller-controlled.
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path

TOOLS = {
    "validate_caption": "caption",
    "validate_clip": "clip",
    "validate_podcast": "podcast",
    "validate_audio": "audio",
    "validate_sponsor": "sponsor",
}
EXE_NAME = "check.exe" if os.name == "nt" else "check"
MAX_PLANS = 256
MAX_PAYLOAD = 65536
MAX_OUTPUT = 65536
MAX_LINE = 400
MAX_DEPTH = 6
DEFAULT_TIMEOUT = 10.0
MAX_TIMEOUT = 30.0
NL = chr(10)


class ValidatorError(Exception):
    """The request or the validator output was rejected."""


def check_timeout(timeout):
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise ValidatorError("timeout must be a number")
    if not 0 < timeout <= MAX_TIMEOUT:
        raise ValidatorError("timeout out of range")
    return float(timeout)


def validate_root(bin_root):
    """Require an explicit absolute directory; return it resolved."""
    if not isinstance(bin_root, (str, Path)) or not str(bin_root):
        raise ValidatorError("binary root is required")
    path = Path(bin_root)
    if not path.is_absolute():
        raise ValidatorError("binary root must be absolute")
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        raise ValidatorError("binary root does not exist")
    if not resolved.is_dir():
        raise ValidatorError("binary root is not a directory")
    return resolved


def resolve_binary(bin_root, name):
    """Return <root>/<name>/check, rejecting symlinks, non-files and non-executables."""
    if name not in TOOLS.values():
        raise ValidatorError("unknown validator")
    root = validate_root(bin_root)
    candidate = root / name / EXE_NAME
    try:
        real = candidate.resolve(strict=True)
    except OSError:
        raise ValidatorError("validator binary not found")
    if real != candidate or not real.is_file():
        raise ValidatorError("validator binary must be a regular file inside the root")
    if os.name != "nt" and not os.access(real, os.X_OK):
        raise ValidatorError("validator binary is not executable")
    return real


def _check_value(value, depth):
    if depth > MAX_DEPTH:
        raise ValidatorError("plan nesting too deep")
    if value is None or isinstance(value, (bool, int, float, str)):
        return
    if isinstance(value, list):
        for item in value:
            _check_value(item, depth + 1)
    elif isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValidatorError("object keys must be strings")
            _check_value(item, depth + 1)
    else:
        raise ValidatorError("unsupported value type")


def encode_plans(plans):
    """Validate shape and size, then return compact UTF-8 JSON for stdin."""
    if not isinstance(plans, list) or not plans:
        raise ValidatorError("plans must be a nonempty array")
    if len(plans) > MAX_PLANS:
        raise ValidatorError("too many plans")
    for plan in plans:
        if not isinstance(plan, dict):
            raise ValidatorError("each plan must be an object")
        _check_value(plan, 1)
    try:
        data = json.dumps(plans, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        raise ValidatorError("plans are not finite JSON")
    if len(data) > MAX_PAYLOAD:
        raise ValidatorError("payload too large")
    return data


def parse_verdicts(stdout, count):
    """Accept exactly one well-formed line per plan; anything else is rejected."""
    if not isinstance(stdout, bytes) or len(stdout) > MAX_OUTPUT:
        raise ValidatorError("validator output missing or too large")
    try:
        text = stdout.decode("utf-8")
    except UnicodeDecodeError:
        raise ValidatorError("validator output is not UTF-8")
    if not text.endswith(NL):
        raise ValidatorError("validator output is not newline terminated")
    lines = text[:-1].split(NL)
    if len(lines) != count:
        raise ValidatorError("expected %d verdicts, got %d" % (count, len(lines)))
    verdicts = []
    for index, line in enumerate(lines):
        if not line or line != line.strip() or len(line) > MAX_LINE:
            raise ValidatorError("malformed verdict at position %d" % index)
        if any(ord(c) < 32 or ord(c) == 127 for c in line):
            raise ValidatorError("control character in verdict at position %d" % index)
        if line == "empty batch" or (line.lower().startswith("ok") and line != "ok"):
            raise ValidatorError("ambiguous verdict at position %d" % index)
        ok = line == "ok"
        verdicts.append({"index": index, "ok": ok, "message": None if ok else line})
    return verdicts


def _env():
    keep = ("SYSTEMROOT",) if os.name == "nt" else ()
    return {k: os.environ[k] for k in keep if k in os.environ}


def _run_process(argv, payload, timeout):
    with tempfile.TemporaryDirectory() as cwd:
        try:
            proc = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=cwd,
                env=_env(),
                shell=False,
            )
        except OSError:
            raise ValidatorError("could not start validator")
        try:
            out, err = proc.communicate(payload, timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise ValidatorError("validator timed out")
        return proc.returncode, out, err


def run_validator(tool, plans, bin_root, timeout=DEFAULT_TIMEOUT, runner=None):
    """Run one allowlisted validator. runner(argv, payload, timeout) is for tests."""
    name = TOOLS.get(tool) if isinstance(tool, str) else None
    if name is None:
        raise ValidatorError("unknown tool")
    timeout = check_timeout(timeout)
    payload = encode_plans(plans)
    exe = resolve_binary(bin_root, name)
    code, out, err = (runner or _run_process)([str(exe)], payload, timeout)
    if code != 0:
        raise ValidatorError("%s exited with status %s" % (name, code))
    if err:
        raise ValidatorError("%s wrote to stderr" % name)
    verdicts = parse_verdicts(out, len(plans))
    return {
        "tool": tool,
        "count": len(verdicts),
        "accepted": all(v["ok"] for v in verdicts),
        "verdicts": verdicts,
    }
