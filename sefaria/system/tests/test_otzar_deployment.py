"""Exercise the production Compose startup options without starting Docker."""

import gzip
import importlib.util
import re
import shlex
import shutil
import subprocess
import sys
import warnings
from pathlib import Path

import yaml
from django.core.management import call_command
from django.test import override_settings
from django.utils.module_loading import import_string

from sefaria.system.gunicorn_logger import ScrubbingLogger

ROOT = Path(__file__).resolve().parents[3]
COMPOSE = ROOT / "deploy/docker-compose.otzar.yml"
SERVICES = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]
WEB = SERVICES["web"]
STARTUP = shlex.split(WEB["command"][-1])


def test_compose_uses_scrubbing_logger():
    assert import_string(STARTUP[STARTUP.index("--logger-class") + 1]) is ScrubbingLogger


def test_recollect_removes_stale_gzip(tmp_path):
    source, output = tmp_path / "source", tmp_path / "output"
    source.mkdir()
    asset = source / "example.js"
    collect = STARTUP.index("collectstatic")
    options = STARTUP[collect + 1 : STARTUP.index("&&", collect)]
    with override_settings(
        DEBUG=False,
        STATIC_URL="/static/",
        STATIC_ROOT=output,
        STATICFILES_DIRS=[source],
        STATICFILES_FINDERS=["django.contrib.staticfiles.finders.FileSystemFinder"],
        STORAGES={"staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"}},
    ):
        asset.write_bytes(b"const previous = 1;\n" * 100)
        call_command("collectstatic", *options, verbosity=0)
        assert gzip.decompress((output / "example.js.gz").read_bytes()) == asset.read_bytes()

        # A short replacement no longer benefits from compression. The
        # previous .gz must not survive even when mtimes are in the same second.
        asset.write_bytes(b"const current = 2;")
        call_command("collectstatic", *options, verbosity=0)
        assert (output / "example.js").read_bytes() == asset.read_bytes()
        assert not (output / "example.js.gz").exists()


def _load_deploy_init():
    spec = importlib.util.spec_from_file_location("deploy_init", ROOT / "deploy/init.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_env_example_covers_compose_variables():
    interpolated = set(re.findall(r"\$\{([A-Z_][A-Z0-9_]*)", COMPOSE.read_text(encoding="utf-8")))
    example = {}
    for line in (ROOT / "deploy/.env.example").read_text(encoding="utf-8").splitlines():
        match = re.match(r"([A-Z_][A-Z0-9_]*)=(.*)", line)
        if match:
            example[match.group(1)] = match.group(2)
    assert interpolated <= set(example), f"missing from .env.example: {interpolated - set(example)}"
    # Required secrets stay empty so an unchanged copy fails closed.
    for secret in ("SECRET_KEY", "JWT_SIGNING_KEY", "SEMANTIC_SEARCH_API_TOKEN", "PGVECTOR_PASSWORD"):
        assert example[secret] == ""


def test_gitignore_tracks_env_example_but_not_operator_files():
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "!deploy/.env.example" in gitignore
    assert "/deploy/local_settings.py" in gitignore
    if shutil.which("git"):

        def ignored(path):
            # safe.directory: the checkout may be owned by another
            # user inside the web container.
            return (
                subprocess.run(
                    ["git", "-c", f"safe.directory={ROOT}", "check-ignore", "-q", path],
                    cwd=ROOT,
                    check=False,
                ).returncode
                == 0
            )

        assert not ignored("deploy/.env.example")
        assert ignored("deploy/.env")
        assert ignored("deploy/local_settings.py")
        assert ignored("sefaria/local_settings.py")


def test_node_service_builds_bundles_and_web_waits_for_it():
    node = SERVICES["node"]
    assert node["build"]["dockerfile"] == "deploy/node/Dockerfile"
    assert "image" not in node
    assert "healthz" in " ".join(node["healthcheck"]["test"])
    assert WEB["depends_on"]["node"]["condition"] == "service_healthy"
    assert any(v.startswith("js-bundles:") for v in node["volumes"])
    assert any(v.startswith("js-bundles:") and v.endswith(":ro") for v in WEB["volumes"])
    assert any(v.startswith("js-stats:") for v in node["volumes"])
    assert any(v.startswith("js-stats:") and v.endswith(":ro") for v in WEB["volumes"])
    dockerfile = (ROOT / "deploy/node/Dockerfile").read_text(encoding="utf-8")
    assert "npm run build-prod" in dockerfile
    assert "node_modules" in dockerfile


def test_web_startup_order():
    command = WEB["command"][-1]
    positions = [
        command.index("deploy/ensure_mongo_indices.py;"),
        command.index("deploy/init.py &&"),
        command.index("collectstatic"),
        command.index("exec gunicorn"),
    ]
    assert positions == sorted(positions)


def test_init_remote_config_rows_and_bundle_check(tmp_path):
    init = _load_deploy_init()
    assert init.REMOTE_CONFIG_ROWS == (
        ("feature.chatbot.anonymous_enabled", "0", "bool"),
        ("feature.chatbot.anonymous_free_answers", "2", "int"),
    )
    try:
        init.check_bundles(tmp_path)
    except RuntimeError as exc:
        assert "missing" in str(exc)
    else:
        raise AssertionError("check_bundles must fail closed on an empty tree")
    for rel in init.REQUIRED_BUNDLES:
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("// bundle", encoding="utf-8")
    for rel in init.REQUIRED_STATS:
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
    client = tmp_path / init.CLIENT_BUNDLE_DIR
    client.mkdir(parents=True, exist_ok=True)
    (client / "main.1234abcd.js").write_text("// client", encoding="utf-8")
    init.check_bundles(tmp_path)


def _write_operator(root, rel, body):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def test_local_settings_loader_precedence(tmp_path):
    from sefaria.system.local_settings_loader import load_operator_settings

    previous = sys.modules.pop("sefaria.local_settings", None)
    try:
        namespace = {}
        assert load_operator_settings(tmp_path, namespace) is None
        assert namespace == {}

        _write_operator(tmp_path, "sefaria/local_settings.py", "MARKER = 'legacy'\n")
        namespace = {}
        loaded = load_operator_settings(tmp_path, namespace)
        assert loaded == tmp_path / "sefaria/local_settings.py"
        assert namespace["MARKER"] == "legacy"

        _write_operator(
            tmp_path,
            "deploy/local_settings.py",
            "MARKER = 'deploy'\n_PRIVATE = 1\n",
        )
        namespace = {}
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            loaded = load_operator_settings(tmp_path, namespace)
        assert loaded == tmp_path / "deploy/local_settings.py"
        assert namespace["MARKER"] == "deploy"
        assert "_PRIVATE" not in namespace
        assert any("Both" in str(w.message) for w in caught)
        # Legacy imports of sefaria.local_settings see the loaded file.
        assert sys.modules["sefaria.local_settings"].MARKER == "deploy"
    finally:
        sys.modules.pop("sefaria.local_settings", None)
        if previous is not None:
            sys.modules["sefaria.local_settings"] = previous
