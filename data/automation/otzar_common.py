"""Shared machinery for the OpenSefer VPS automations
(Spec A ingest poller + Spec B embedding sweep).

Jobs run as one-off web services in the deployment's Compose project.

Coordination (Spec B.3): ONE file lock,
~/sefaria-otzar/automation/embed.lock, shared by both automations.
Neither automation starts embed work while (a) the lock is held, or
(b) an embed_library_local.py process it did not start is alive —
which is how both defer to the manually launched full-library pass
of Nov 12, 2026 (it predates the lock; it announces itself through
its process and its progress log ~/sefaria-otzar/embed-full.log,
whose "Processing index:" lines name the book it is on).
"""

import fcntl
import json
import os
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = REPO_ROOT / "deploy" / "docker-compose.otzar.yml"
ROOT = Path(os.environ.get("OTZAR_ROOT", Path.home() / "sefaria-otzar"))
AUTO_DIR = Path(os.environ.get("OTZAR_AUTOMATION_DIR",
                               str(ROOT / "automation")))
DATA_DIR = (COMPOSE_FILE.parent / os.environ.get("OTZAR_DATA_DIR", "../../otzar-data")).resolve()
LOCK_PATH = AUTO_DIR / "embed.lock"
STATE_DIR = AUTO_DIR / "state"
LOG_DIR = AUTO_DIR / "logs"
EMBED_PASS_LOG = ROOT / "embed-full.log"

def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_dirs():
    for d in (AUTO_DIR, STATE_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)


class Logger:
    """Append-only run log (A.5) + echo to stdout for the journal."""

    def __init__(self, name):
        ensure_dirs()
        self.path = LOG_DIR / f"{name}.log"
        self.lines = []

    def log(self, msg):
        line = f"{now_iso()} {msg}"
        self.lines.append(line)
        print(line, flush=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def summary_block(self, title, lines):
        bar = "=" * 60
        self.log(bar)
        self.log(title)
        for ln in lines:
            self.log("  " + ln)
        self.log(bar)


class EmbedLock:
    """The one shared embedding lock (flock; released on close)."""

    def __init__(self):
        ensure_dirs()
        self._fh = None

    def acquire(self) -> bool:
        self._fh = open(LOCK_PATH, "a+")
        try:
            fcntl.flock(self._fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._fh.close()
            self._fh = None
            return False
        self._fh.seek(0)
        self._fh.truncate()
        self._fh.write(f"pid {os.getpid()} at {now_iso()}\n")
        self._fh.flush()
        return True

    def release(self):
        if self._fh:
            fcntl.flock(self._fh, fcntl.LOCK_UN)
            self._fh.close()
            self._fh = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()


def processes_matching(pattern, exclude_pids=()):
    """PIDs whose cmdline matches pattern (pgrep -f), minus ours."""
    out = subprocess.run(["pgrep", "-f", pattern],
                         capture_output=True, text=True)
    pids = []
    for tok in out.stdout.split():
        try:
            pid = int(tok)
        except ValueError:
            continue
        if pid == os.getpid() or pid in exclude_pids:
            continue
        pids.append(pid)
    return pids


def embed_pass_status():
    """(alive, current_index, pids) for embed jobs we did not start —
    the running full-library pass or a sibling's manual embed."""
    pids = processes_matching(r"embed_library_local\.py")
    current = None
    try:
        with open(EMBED_PASS_LOG, encoding="utf-8",
                  errors="replace") as f:
            for line in f:
                if "Processing index:" in line:
                    current = line.rsplit("Processing index:", 1)[1]
                    current = current.strip()
    except OSError:
        pass
    return bool(pids), current, pids


def load_in_progress():
    """A load-book run (ours or a sibling's) is in flight."""
    pids = processes_matching(r"load-book\.py")
    return bool(pids), pids


def run_container(argv, *, name, timeout=None, env_extra=None):
    """Use the deployed web image, settings, mounts and network."""
    job_name = f"{name}-{uuid.uuid4().hex[:12]}"
    cmd = ["docker", "compose", "-f", str(COMPOSE_FILE), "run",
           "--rm", "--no-deps", "-T", "--name", job_name,
           "-e", "DJANGO_SETTINGS_MODULE=sefaria.settings", "-e", "PYTHONPATH=/app",
           "-e", "OTZAR_VERIFY_BASE_URL=http://web:8000"]
    for key, value in (env_extra or {}).items():
        cmd.extend(["-e", f"{key}={value}"])
    cmd.extend(["web", *argv])
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout)
        return proc.returncode, (proc.stdout or "") + \
            (proc.stderr or "")
    except subprocess.TimeoutExpired as e:
        subprocess.run(["docker", "rm", "-f", job_name], capture_output=True)
        out = (e.stdout or b"").decode(errors="replace") \
            if isinstance(e.stdout, bytes) else (e.stdout or "")
        return 124, out + f"\nTIMEOUT after {timeout}s"


def run_django_script(script_container_path, name, timeout=None,
                      args=()):
    """Run a .py file inside a one-off container with Django set up
    by the script itself; returns (rc, output)."""
    return run_container(
        ["python", script_container_path, *args],
        name=name, timeout=timeout)


def load_json_file(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def save_json_file(path, obj):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    tmp.rename(path)
