"""Offline CI entry point. All backend tests run; failures block the artifact."""
import os
import socket
import tempfile
from pathlib import Path


def main():
    import dotenv
    dotenv.load_dotenv = lambda *args, **kwargs: False
    for key in list(os.environ):
        if key.startswith(("ZOHO_", "MAIL_", "MONGODB_", "SUPERADMIN_", "IP_GEO_", "GPS_", "EXCHANGE_RATE_", "FLASK_")) or key in {
            "SECRET_KEY", "INTEGRATION_ENCRYPTION_KEY", "RATELIMIT_STORAGE_URI", "DEMO_MODE", "AUTO_SEED", "DEV_AUTH_BYPASS"}:
            os.environ.pop(key, None)
    os.environ.update(SECRET_KEY="isolated-ci-only", INTEGRATION_ENCRYPTION_KEY="isolated-ci-only",
        MONGODB_URI="", RATELIMIT_STORAGE_URI="memory://", AUTO_SEED="false", DEMO_MODE="false")
    from app.config import Config, TestConfig
    root = Path(tempfile.mkdtemp(prefix="moneda-ci-"))
    for config in (Config, TestConfig):
        config.PDF_DIRECTORY = root / "pdf"
        config.UPLOAD_DIRECTORY = root / "uploads"
    def offline(*args, **kwargs):
        raise RuntimeError("Outbound network disabled in release validation")
    socket.socket.connect = offline
    socket.create_connection = offline
    import pytest
    return pytest.main([str(Path(__file__).parent / "tests"), "-q", "--tb=short",
        "--show-capture=no", "-p", "no:cacheprovider"])


if __name__ == "__main__":
    raise SystemExit(main())
