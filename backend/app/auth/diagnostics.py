"""Credential-free server-side authentication stage diagnostics."""
import json
import logging
import secrets

from flask import g, has_request_context


def auth_stage(stage: str, **flags) -> None:
    # Deliberately accept only booleans/None, never identifiers, payloads,
    # hashes, GPS coordinates, OTP values, cookies or provider exceptions.
    data = {"stage": stage}
    data.update({key: value for key, value in flags.items() if value is None or isinstance(value, bool)})
    if has_request_context():
        if not getattr(g, "auth_diagnostic_id", None):
            g.auth_diagnostic_id = secrets.token_hex(8)
        data["trace_id"] = g.auth_diagnostic_id
    logging.getLogger("app.auth").info("auth_diagnostic %s", json.dumps(data, sort_keys=True))
