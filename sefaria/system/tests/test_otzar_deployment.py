"""Exercise the production Compose startup options without starting Docker."""

import gzip
import shlex
from pathlib import Path

import yaml
from django.core.management import call_command
from django.test import override_settings
from django.utils.module_loading import import_string

from sefaria.system.gunicorn_logger import ScrubbingLogger

COMPOSE = Path(__file__).resolve().parents[3] / "deploy/docker-compose.otzar.yml"
WEB = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]["web"]
STARTUP = shlex.split(WEB["command"][-1])


def test_compose_uses_scrubbing_logger():
    assert import_string(STARTUP[STARTUP.index("--logger-class") + 1]) is ScrubbingLogger


def test_recollect_removes_stale_gzip(tmp_path):
    source, output = tmp_path / "source", tmp_path / "output"
    source.mkdir()
    asset = source / "example.js"
    options = STARTUP[STARTUP.index("collectstatic") + 1 : STARTUP.index("&&")]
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
