"""Isolated startup defaults and transaction serialization regressions."""
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch
import os
import multiprocessing
import time
import uuid

import pytest
from pymongo.errors import DuplicateKeyError
from app.repositories.store import MemoryStore, MongoStore
from app.services.seed import (ensure_business_logic_schema, sync_blanket_catalog,
    sync_underpacking_catalog, sync_machine_catalog, _insert_default, _STARTUP_GUARD)

DATA = Path(__file__).resolve().parents[2] / "data"


def mongo_worker(args):
    uri, name = args
    store = MongoStore(uri, name)
    try:
        store.insert_one("startup_test_barrier", {"_id": uuid.uuid4().hex})
        deadline = time.monotonic() + 15
        while store.count("startup_test_barrier") < 2:
            if time.monotonic() > deadline:
                raise AssertionError("Both initializer processes did not reach the barrier")
            time.sleep(0.02)
        initialize(store)
    finally:
        store.client.close()


def initialize(store):
    ensure_business_logic_schema(store, DATA)
    sync_blanket_catalog(store, DATA)
    sync_underpacking_catalog(store, DATA)
    sync_machine_catalog(store, DATA)


def test_two_missing_permission_initializers():
    store = MemoryStore()
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: initialize(store), range(2)))
    assert store.count("permissions", {"_id": "dashboard.view"}) == 1
    for collection in ["permissions", "roles", "system_migrations", "products", "machines"]:
        rows = store.list(collection, limit=10000)[0]
        assert len(rows) == len({r["_id"] for r in rows})


def test_custom_permission_and_repeated_initialization():
    store = MemoryStore()
    custom = store.insert_one("permissions", {"_id": "dashboard.view", "name": "Custom dashboard", "installation_value": 19})
    initialize(store)
    markers = store.count("system_migrations")
    initialize(store)
    assert store.find_one("permissions", {"_id": "dashboard.view"}) == custom
    assert store.count("system_migrations") == markers


def test_default_upsert_preserves_all_existing_fields():
    store = MemoryStore()
    original = store.insert_one("app_settings", {"_id": "system", "custom": True})
    assert _insert_default(store, "app_settings", {"_id": "system", "custom": False}) == original


@pytest.mark.parametrize("pattern,value,exists", [({"name": 1}, {"name": "other"}, True), ({"_id": 1}, {"_id": "other"}, True), ({"_id": 1}, {"_id": _STARTUP_GUARD}, False)])
def test_unexpected_duplicate_is_not_hidden(pattern, value, exists):
    store = MemoryStore()
    if exists:store.insert_one("system_migrations", {"_id": _STARTUP_GUARD})
    with patch.object(store, "upsert_one", side_effect=DuplicateKeyError("controlled", details={"keyPattern": pattern, "keyValue": value})):
        with pytest.raises(DuplicateKeyError):ensure_business_logic_schema(store, DATA)


def test_confirmed_guard_duplicate_retries_expected_record():
    store = MemoryStore()
    store.insert_one("system_migrations", {"_id": _STARTUP_GUARD})
    original = store.upsert_one
    def raced(collection, query, document):
        if document.get("_id") == _STARTUP_GUARD:
            raise DuplicateKeyError("controlled", details={"keyPattern": {"_id": 1}, "keyValue": {"_id": _STARTUP_GUARD}})
        return original(collection, query, document)
    with patch.object(store, "upsert_one", side_effect=raced):ensure_business_logic_schema(store, DATA)
    assert store.count("permissions", {"_id": "dashboard.view"}) == 1


def test_failed_schema_changes_rollback():
    store = MemoryStore()
    original = store.upsert_one
    def fail(collection, query, document):
        if collection == "roles":raise RuntimeError("controlled migration failure")
        return original(collection, query, document)
    with patch.object(store, "upsert_one", side_effect=fail):
        with pytest.raises(RuntimeError):ensure_business_logic_schema(store, DATA)
    assert store.count("permissions") == 0
    assert store.count("roles") == 0


@pytest.mark.skipif(not os.getenv("MONEDA_STARTUP_TEST_URI"), reason="explicit disposable replica-set URI required")
def test_real_replica_set_concurrent_initialization():
    uri = os.environ["MONEDA_STARTUP_TEST_URI"]
    assert uri == "mongodb://mongo1:27017,mongo2:27017,mongo3:27017/?replicaSet=acceptance-rs"
    name = "moneda_startup_regression_" + uuid.uuid4().hex
    store = MongoStore(uri, name)
    store.insert_one("permissions", {"_id": "products.view", "name": "Custom product view", "custom": True})
    custom = store.find_one("permissions", {"_id": "products.view"})
    with ProcessPoolExecutor(max_workers=2, mp_context=multiprocessing.get_context("spawn")) as pool:
        list(pool.map(mongo_worker, [(uri, name), (uri, name)]))
    initialize(store)
    assert store.count("permissions", {"_id": "dashboard.view"}) == 1
    assert store.find_one("permissions", {"_id": custom["_id"]}) == custom
    for collection in ["permissions", "roles", "system_migrations", "products", "machines"]:
        rows = store.list(collection, limit=10000)[0]
        assert len(rows) == len({r["_id"] for r in rows})
    print("Preserved isolated regression database", name)
    store.client.close()


def test_opt_in_seed_reuses_transaction_repository_operations():
    from app.services.seed import seed
    store = MemoryStore()
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: seed(store, DATA, demo_mode=False), range(2)))
    assert store.count("permissions", {"_id": "dashboard.view"}) == 1
    assert store.count("app_settings", {"_id": "system"}) == 1


def test_post_migration_role_customization_stays_authoritative():
    store = MemoryStore()
    ensure_business_logic_schema(store, DATA)
    custom = store.update_one("roles", {"_id": "user"}, {"permissions": ["installation.custom"], "note": "retained"})
    ensure_business_logic_schema(store, DATA)
    assert store.find_one("roles", {"_id": "user"}) == custom


def application_worker(args):
    from app import create_app
    from app.config import Config
    uri, name = args
    class IsolatedConfig(Config):
        MONGODB_URI = uri
        MONGODB_DATABASE = name
        AUTO_SEED = False
        DEMO_MODE = False
        LOGIN_SECURITY_EMAIL_ASYNC = False
        RATELIMIT_STORAGE_URI = "memory://"
        SECRET_KEY = "test-only-startup-factory-key"
        INTEGRATION_ENCRYPTION_KEY = "test-only-startup-factory-key"
        PDF_DIRECTORY = Path("/tmp/startup-test-pdfs")
        UPLOAD_DIRECTORY = Path("/tmp/startup-test-uploads")
    app = create_app(IsolatedConfig)
    assert app.test_client().get("/health").status_code == 200
    app.extensions["store"].client.close()


@pytest.mark.skipif(not os.getenv("MONEDA_STARTUP_TEST_URI"), reason="explicit disposable replica-set URI required")
def test_real_replica_set_two_complete_factories():
    uri = os.environ["MONEDA_STARTUP_TEST_URI"]
    assert uri == "mongodb://mongo1:27017,mongo2:27017,mongo3:27017/?replicaSet=acceptance-rs"
    name = "moneda_startup_regression_" + uuid.uuid4().hex
    with ProcessPoolExecutor(max_workers=2, mp_context=multiprocessing.get_context("spawn")) as pool:
        list(pool.map(application_worker, [(uri, name), (uri, name)]))
    print("Preserved complete-factory regression database", name)
