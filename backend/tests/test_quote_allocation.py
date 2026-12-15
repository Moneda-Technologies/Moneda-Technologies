from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest

from app.finance import quote_allocation as allocation
from app.finance.ledger import reconcile_ledger
from app.finance.publication import PublicationError, atomic, confirm_receipt, lock_source, publish_final
from app.finance.settlements import balances
from app.finance.calculation import CalculationError
from app.finance.quote_allocation import parse_recipients, preview
from app.finance.service import IncentiveConfigurationError
from app.repositories.store import MemoryStore, utcnow
from auth_helpers import seed_authenticated_session
from test_commission_lifecycle import prepare, receipt, seed


def test_quote_rates_replace_defaults_without_changing_user_configuration():
    store = MemoryStore()
    _, order = seed(store)
    assert preview(store, order)["total"] == "4.00"
    choices = parse_recipients([
        {"user_id": "lc-employee", "rates": {"blankets": "2.5"}},
        {"user_id": "lc-manager", "rates": {"blankets": "0"}},
    ])
    calculated = preview(store, order, choices)
    assert calculated["total"] == "2.50"
    assert [r["amount"] for r in calculated["recipients"]] == ["2.50", "0.00"]
    assert preview(store, order, choices[:1])["total"] == "2.50"
    assert preview(store, order, [])["total"] == "0.00"
    assert preview(store, order)["total"] == "4.00"


def test_default_allocation_omits_inactive_recipients():
    store = MemoryStore()
    _, order = seed(store)
    store.update_one("users", {"_id": "lc-manager"}, {"active": False})

    result = preview(store, order)

    assert [recipient["user_id"] for recipient in result["recipients"]] == ["lc-employee"]
    assert result["total"] == "3.00"


def test_category_overrides_use_authoritative_eur_line_bases():
    store = MemoryStore()
    _, order = seed(store)
    order["currency"] = "INR"
    order["lines"] = [
        {"item_id": "one", "category_id": "blankets", "master_final_total": "80", "line_total": 8000},
        {"item_id": "two", "category_id": "chemicals", "master_final_total": "20", "line_total": 2000},
    ]
    choices = parse_recipients([{"user_id": "lc-employee", "rates": {"blankets": 2, "chemicals": 5}}])
    result = preview(store, order, choices)
    assert result["currency"] == "EUR"
    assert result["total"] == "2.60"
    assert [row["amount"] for row in result["recipients"][0]["lines"]] == ["1.60", "1.00"]


def test_invalid_recipient_lists_are_rejected():
    row = {"user_id": "lc-employee", "rates": {"blankets": 2}}
    with pytest.raises(CalculationError, match="unique"):
        parse_recipients([row, row])
    with pytest.raises(CalculationError, match="0.5% steps"):
        parse_recipients([{**row, "rates": {"blankets": 2.13}}])


def test_preview_accepts_higher_than_default_only_without_explicit_cap():
    store = MemoryStore()
    _, order = seed(store)
    choices = parse_recipients([{"user_id": "lc-employee", "rates": {"blankets": 5}}])
    assert preview(store, order, choices)["total"] == "5.00"
    store.insert_one("incentive_rules", {"allocation_type": "creator", "client_type": "DEALER",
        "category_id": "blankets", "recipient_role": "user", "rule_kind": "maximum", "maximum_rate": 4})
    with pytest.raises(IncentiveConfigurationError, match="configured maximum"):
        preview(store, order, choices)


def test_anonymous_quote_preview_is_rejected(client):
    response = client.get("/api/v1/quotations/lc-quote/incentive-allocation/preview")
    assert response.status_code == 401


def test_quote_preview_api_does_not_write_financial_records(app, authenticated):
    store = app.extensions["store"]
    _, order = seed(store)
    quote = store.update_one("quotations", {"_id": "lc-quote"}, {key: order[key] for key in
        ("lines", "eur_totals", "currency", "customer_id", "created_by_user_id", "created_by_role",
         "manager_id_at_creation", "client_type_at_creation")})
    url = "/api/v1/quotations/lc-quote/incentive-allocation/preview"
    response = authenticated.get(url)
    assert response.status_code == 200
    assert response.get_json()["data"]["total"] == "4.00"
    response = authenticated.post(url, json={"recipients": [{"user_id": "lc-employee", "rates": {"blankets": 2}}]})
    assert response.status_code == 200
    assert response.get_json()["data"]["total"] == "2.00"
    assert store.find_one("quotations", {"_id": "lc-quote"}) == quote
    assert store.count("incentives") == store.count("commission_ledger") == 0


@pytest.fixture
def managed():
    store = MemoryStore()
    actor, source = seed(store)
    store.update_one("quotations", {"_id": "lc-quote"}, {"customer_id": "lc-customer"})
    return store, actor, source


def save_revision(store, actor, number, rates):
    return allocation.save(store, "lc-quote", actor["_id"], {"revision": number, "request_id": f"r{number}",
        "recipients": [{"user_id": uid, "rates": {"blankets": rate}} for uid, rate in rates]},
        lambda fresh, quote: bool(quote and fresh["role_id"] == "superadmin"))


def send_event(store, actor, final):
    def record(tx):
        source = lock_source(tx, final["_id"])
        sent = tx.upsert_one("email_logs", {"_id": "oc-send-test"}, {"created_at": utcnow(),
                "status": "sent", "order_id": final["_id"], "message_type": "order_confirmation", "client_send": True})
        allocation.maybe_lock(tx, source, actor=actor, send=sent)
    atomic(store, record)


def test_revisions_initial_publication_and_exact_ledger_differences(managed):
    store, actor, source = managed
    first = save_revision(store, actor, 0, [("lc-manager", 1)])
    second = save_revision(store, actor, 1, [("lc-employee", 3), ("lc-manager", 0)])
    assert allocation.confirm(store, "lc-quote", actor["_id"], 2, lambda *_: True)["confirmed_revision"] == 2
    outcome = publish_final(store, source["_id"], actor, prepare)
    initial = store.list("commission_ledger", {})[0]
    assert publish_final(store, source["_id"], actor, prepare)["created"] is False
    assert store.find_one("incentives", {"order_id": outcome["final"]["_id"]})["quote_allocation_revision"] == 2
    store.insert_one("users", {"_id": "new-employee", "role_id": "user", "active": True, "incentive_rates": {"blankets": 2}})
    third = save_revision(store, actor, 2, [("lc-manager", 1), ("new-employee", 2)])
    assert save_revision(store, actor, 2, [("lc-manager", 1), ("new-employee", 2)]) == third
    for original in initial:
        assert store.find_one("commission_ledger", {"_id": original["_id"]}) == original
    assert store.find_one(allocation.REVISIONS, {"_id": first["_id"]}) == first
    assert store.find_one(allocation.REVISIONS, {"_id": second["_id"]}) == second
    movements = store.list("commission_ledger", {"quote_revision_id": third["_id"]})[0]
    assert {r["recipient_id"]: r["amount_decimal"] for r in movements} == {
        "lc-employee": "-3.00", "lc-manager": "1.00", "new-employee": "2.00"}
    assert reconcile_ledger(store)["complete"]
    projected = balances(store)
    assert {r["recipient_id"]: r["accrued_decimal"] for r in projected["entries"] if r["recipient_category"] != "CUSTOMER_INCENTIVE"} == {
        "lc-employee": "0.00", "lc-manager": "1.00", "new-employee": "2.00"}


@pytest.mark.parametrize("receipt_first", [True, False])
def test_lock_waits_for_both_events(managed, receipt_first):
    store, actor, source = managed
    save_revision(store, actor, 0, [("lc-employee", 3)])
    final = publish_final(store, source["_id"], actor, prepare)["final"]
    payment = receipt(store)
    confirm = lambda: confirm_receipt(store, payment["_id"], actor)
    send = lambda: send_event(store, actor, final)
    (confirm if receipt_first else send)()
    assert not store.find_one(allocation.STATES, {"_id": "lc-quote"}).get("locked_at")
    save_revision(store, actor, 1, [("lc-employee", 2)])
    (send if receipt_first else confirm)()
    state = store.find_one(allocation.STATES, {"_id": "lc-quote"})
    assert state["locked_revision"] == 2
    assert state["lock_receipt_id"] == payment["_id"]
    assert state["lock_send_id"] == "oc-send-test"
    confirm()
    send()
    assert store.find_one(allocation.STATES, {"_id": "lc-quote"}) == state
    with pytest.raises(PublicationError, match="locked"):
        save_revision(store, actor, 2, [])


def test_void_reverses_adjusted_accruals_and_preserves_history(managed):
    store, actor, source = managed
    save_revision(store, actor, 0, [("lc-employee", 3)])
    final = publish_final(store, source["_id"], actor, prepare)["final"]
    save_revision(store, actor, 1, [("lc-employee", 2)])
    def cancel(tx):
        locked = lock_source(tx, final["_id"])
        assert allocation.void(tx, locked, actor)
    atomic(store, cancel)
    count = store.count("commission_ledger")
    atomic(store, cancel)
    assert store.count("commission_ledger") == count
    assert store.count(allocation.REVISIONS) == 2
    assert store.find_one("incentives", {"order_id": final["_id"]})["status"] == "VOIDED"
    assert sorted(r["amount_decimal"] for r in store.list("commission_reversals", {})[0]) == ["2.00", "4.00"]
    assert all(float(r["available_decimal"]) == 0 for r in balances(store)["entries"])
    assert reconcile_ledger(store)["complete"]


def test_concurrent_save_and_second_event_never_diverge(managed):
    store, actor, source = managed
    save_revision(store, actor, 0, [("lc-employee", 3)])
    final = publish_final(store, source["_id"], actor, prepare)["final"]
    payment = receipt(store)
    confirm_receipt(store, payment["_id"], actor)
    barrier = Barrier(2)

    def save():
        barrier.wait(timeout=5)
        try:
            save_revision(store, actor, 1, [("lc-employee", 2)])
            return True
        except PublicationError as exc:
            assert exc.status == 423
            return False

    def send():
        barrier.wait(timeout=5)
        send_event(store, actor, final)

    with ThreadPoolExecutor(max_workers=2) as pool:
        edit, sent = pool.submit(save), pool.submit(send)
        changed = edit.result(timeout=10)
        sent.result(timeout=10)
    state = store.find_one(allocation.STATES, {"_id": "lc-quote"})
    assert state["locked_revision"] == state["revision"] == (2 if changed else 1)
    assert reconcile_ledger(store)["complete"]


def test_failed_delivery_and_pending_receipt_do_not_lock(app, managed, monkeypatch):
    from app.orders.routes import _deliver_order_email
    store, actor, source = managed
    app.extensions["store"] = store
    save_revision(store, actor, 0, [("lc-employee", 3)])
    final = publish_final(store, source["_id"], actor, prepare)["final"]
    final["to"] = ["test@example.org"]
    payment = receipt(store)
    email = app.extensions["email_service"]

    def failed(**_):
        raise RuntimeError("synthetic provider rejection")

    monkeypatch.setattr(email, "send_order_confirmation", failed)
    with app.app_context(), pytest.raises(RuntimeError, match="provider rejection"):
        _deliver_order_email(final, "order_confirmation", b"PDF", recovery_id="mock-send", actor_id=actor["_id"])
    assert not store.find_one(allocation.STATES, {"_id": "lc-quote"}).get("first_send_id")
    monkeypatch.setattr(email, "send_order_confirmation", lambda **_: {"id": "mock-provider", "diagnostic_id": "mock"})
    with app.app_context():
        _deliver_order_email(final, "order_confirmation", b"PDF", recovery_id="mock-send", actor_id=actor["_id"])
    state = store.find_one(allocation.STATES, {"_id": "lc-quote"})
    assert state["first_send_id"] == "mock-send" and not state.get("locked_at")
    confirm_receipt(store, payment["_id"], actor)
    assert store.find_one(allocation.STATES, {"_id": "lc-quote"})["lock_send_id"] == "mock-send"


def test_paid_due_date_survives_adjustment_and_gates_payable_balance(managed, monkeypatch):
    store, actor, source = managed
    from app.finance import publication
    at = utcnow() - timedelta(days=31)
    monkeypatch.setattr(publication, "utcnow", lambda: at)
    save_revision(store, actor, 0, [("lc-employee", 3)])
    final = publish_final(store, source["_id"], actor, prepare)["final"]
    payment = receipt(store)
    confirm_receipt(store, payment["_id"], actor)
    save_revision(store, actor, 1, [("lc-employee", 2)])
    assert next(r for r in balances(store)["entries"] if r["recipient_id"] == "lc-employee")["available_decimal"] == "0"
    send_event(store, actor, final)
    row = next(r for r in balances(store)["entries"] if r["recipient_id"] == "lc-employee")
    assert row["available_decimal"] == "2.00"
    assert row["evidence"]["due_at"] == at + timedelta(days=30)


def test_save_history_confirmation_and_final_cancel_api(app, authenticated):
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    url = "/api/v1/quotations/lc-quote/incentive-allocation"
    payload = {"revision": 0, "request_id": "first-api", "recipients": []}
    response = authenticated.post(url, json=payload)
    assert response.status_code == 201, response.get_json()
    assert authenticated.get(url).get_json()["data"]["current"]["revision"] == 1
    assert authenticated.post(url + "/confirm", json={"revision": 1}).status_code == 200
    history = authenticated.get(url + "/history").get_json()["data"]
    assert history["total"] == 1 and history["confirmations"][0]["actor_id"] == actor["_id"]
    public = authenticated.get("/api/v1/quotations/lc-quote").get_json()["data"]
    assert not {"recipients", "incentive_revision_guard", "quote_allocation_revision"}.intersection(public)
    final = publish_final(store, source["_id"], actor, prepare)["final"]
    response = authenticated.patch(f"/api/v1/orders/{final['_id']}", json={"status": "Cancelled"})
    assert response.status_code == 200, response.get_json()
    assert authenticated.patch(f"/api/v1/orders/{final['_id']}", json={"status": "Cancelled"}).status_code == 200
    assert authenticated.get(url + "/status").get_json()["data"]["status"] == "VOIDED"


def test_legacy_zero_receipt_does_not_block_valid_confirmation_and_lock(app, authenticated):
    store = app.extensions["store"]
    actor, source = seed(store, "user-demo-admin")
    save_revision(store, actor, 0, [("lc-employee", 3)])
    final = publish_final(store, source["_id"], actor, prepare)["final"]
    legacy = receipt(store, amount=0, status="CONFIRMED", suffix="legacy-zero")
    legacy = store.update_one("payments", {"_id": legacy["_id"]}, {"confirmed_by_user_id": actor["_id"]})
    send_event(store, actor, final)
    url = "/api/v1/quotations/lc-quote/incentive-allocation"
    assert authenticated.get(url).get_json()["data"]["status"] == "EDITABLE"
    parent = store.find_one("incentives", {"order_id": final["_id"]})
    assert not parent.get("activation_payment_id")

    payment = receipt(store)
    confirm_url = f"/api/v1/payments/{payment['_id']}/confirm"
    response = authenticated.post(confirm_url, json={})
    assert response.status_code == 200, response.get_json()
    result = response.get_json()["data"]
    assert result["order"]["confirmed_received"] == 10
    assert result["payment"]["previous_paid_decimal"] == "0"
    assert result["incentive"]["activation_payment_id"] == payment["_id"]
    state = authenticated.get(url).get_json()["data"]
    assert state["status"] == "LOCKED"
    assert state["lock_receipt_id"] == payment["_id"]
    assert store.find_one("payments", {"_id": legacy["_id"]}) == legacy
    assert reconcile_ledger(store)["complete"]
    assert authenticated.post(confirm_url, json={}).status_code == 200
    assert authenticated.get(url).get_json()["data"] == state


def test_quote_creator_with_inherited_permission_cannot_save(app, authenticated, monkeypatch):
    import app.middleware.access as access
    import app.quotations.routes as routes
    store = app.extensions["store"]
    seed(store)
    employee = {"_id": "lc-employee", "role_id": "user", "permissions": ["quotations.view", "incentives.manage"]}
    monkeypatch.setattr(access, "current_user", lambda: employee)
    monkeypatch.setattr(access, "enforce_device_access", lambda _: None)
    monkeypatch.setattr(routes, "current_user", lambda: employee)
    response = authenticated.post("/api/v1/quotations/lc-quote/incentive-allocation", json={
        "revision": 0, "request_id": "denied", "recipients": [],
    })
    assert response.status_code == 403
    assert store.count(allocation.REVISIONS) == 0


EMPLOYEE_LOOKUP = "/api/v1/quotations/lc-quote/incentive-allocation/employees"


def test_employee_lookup_allocation_admin_without_directory_access(app, client):
    store = app.extensions["store"]
    seed(store)
    permissions = ["quotations.view", "incentives.manage"]
    store.update_one("roles", {"_id": "admin"}, {"permissions": permissions})
    admin = store.insert_one("users", {"_id": "lookup-admin", "role_id": "admin", "active": True})
    authenticated = seed_authenticated_session(app, client, admin["_id"])

    expected = []
    for index in range(120):
        user_id = f"lookup-{index:03}"
        role = "manager_sales_admin" if index == 119 else "user"
        name = "Lookup Employee [Late]" if index == 119 else "Lookup Employee"
        expected.append({"_id": user_id, "name": name, "role_id": role, "eligible": True,
                         "configured_rates": {"blankets": "20"}})
        store.insert_one("users", {"_id": user_id, "name": name, "role_id": role, "active": True,
                                   "email": "private@example.test", "phone": "private",
                                   "bank_account": "private", "incentive_rates": {"blankets": 20}})
    store.insert_one("users", {"_id": "lookup-inactive", "name": "Lookup Employee Inactive", "role_id": "user", "active": False})
    store.insert_one("users", {"_id": "lookup-ineligible", "name": "Lookup Employee Ineligible", "role_id": "superadmin"})

    assert authenticated.get("/api/v1/admin/users").status_code == 403
    for page in range(1, 7):
        response = authenticated.get(EMPLOYEE_LOOKUP, query_string={"q": "lookup employee", "page": page})
        assert response.status_code == 200
        start = (page - 1) * 25
        data = response.get_json()["data"]
        assert [{key: item[key] for key in expected[0]} for item in data["items"]] == expected[start:start + 25]
        assert (data["page"], data["page_size"], data["total"]) == (page, 25, 120)
        assert data["combined_hypothetical_total"] is None  # This legacy test quote has no lines.
    for search in ("[late]", "LOOKUP-119"):
        response = authenticated.get(EMPLOYEE_LOOKUP, query_string={"q": search})
        assert [{key: item[key] for key in expected[0]} for item in response.get_json()["data"]["items"]] == expected[-1:]
    assert authenticated.get(EMPLOYEE_LOOKUP, query_string={"q": ".*"}).get_json()["data"]["items"] == []
    assert authenticated.get(EMPLOYEE_LOOKUP, query_string={"page": "bad"}).status_code == 422
    assert authenticated.get(EMPLOYEE_LOOKUP, query_string={"q": "employee\x00"}).status_code == 422
    assert authenticated.get(EMPLOYEE_LOOKUP.replace("lc-quote", "missing")).status_code == 403
    store.update_one("roles", {"_id": "admin"}, {"permissions": ["quotations.view"]})
    assert authenticated.get(EMPLOYEE_LOOKUP).status_code == 403


def test_employee_lookup_shows_saved_category_rates_without_financial_writes(app, authenticated):
    store = app.extensions["store"]
    seed(store, "user-demo-admin")
    store.update_one("users", {"_id": "lc-employee"}, {
        "name": "Configured Employee", "incentive_rates": {"blankets": 2, "mpacks": 2, "chemicals": 0},
    })
    store.update_one("users", {"_id": "lc-manager"}, {
        "name": "Configured Manager", "incentive_rates": {"blankets": 1.5, "mpacks": 0, "chemicals": 0},
    })
    store.insert_one("users", {"_id": "inactive-configured", "name": "Inactive Configured", "role_id": "user",
                               "active": False, "incentive_rates": {"blankets": 5}})
    before = {name: store.count(name) for name in ("incentives", "commission_ledger", "quote_incentive_revisions", "payments")}
    response = authenticated.get(EMPLOYEE_LOOKUP, query_string={"q": "Configured"})
    assert response.status_code == 200, response.get_json()
    people = {item["name"]: item for item in response.get_json()["data"]["items"]}
    assert set(people) == {"Configured Employee", "Configured Manager"}
    assert people["Configured Employee"]["configured_rates"] == {"blankets": "2", "mpacks": "2", "chemicals": "0"}
    assert people["Configured Manager"]["configured_rates"] == {"blankets": "1.5", "mpacks": "0", "chemicals": "0"}
    assert all(set(item) == {"_id", "name", "role_id", "eligible", "configured_rates",
                             "order_rates", "overridden", "projection"} for item in people.values())
    assert {name: store.count(name) for name in before} == before


def test_employee_projections_use_authoritative_eur_bases_per_account(app, authenticated):
    store = app.extensions["store"]
    seed(store, "user-demo-admin")
    store.update_one("quotations", {"_id": "lc-quote"}, {
        "currency": "EUR", "eur_totals": {"grand_total": "496.77"}, "client_type_at_creation": "DEALER",
        "lines": [
            {"item_id": "b", "category_id": "blankets", "master_final_total": "300.00", "line_total": 999},
            {"item_id": "m", "category_id": "mpacks", "master_final_total": "100.00", "line_total": 999},
            {"item_id": "c", "category_id": "chemicals", "master_final_total": "96.77", "line_total": 999},
        ],
    })
    store.update_one("users", {"_id": "lc-employee"}, {"name": "Test Employee", "incentive_rates": {
        "blankets": 2, "mpacks": 2, "chemicals": 0}})
    store.insert_one("users", {"_id": "other-admin", "name": "Test Admin", "role_id": "admin", "active": True,
                                    "incentive_rates": {"blankets": 1, "mpacks": 0, "chemicals": 0}})
    before = {name: store.count(name) for name in ("incentives", "commission_ledger", "quote_incentive_revisions")}
    response = authenticated.get(EMPLOYEE_LOOKUP, query_string={"q": "Test "})
    assert response.status_code == 200, response.get_json()
    data = response.get_json()["data"]
    people = {row["_id"]: row for row in data["items"]}
    assert people["lc-employee"]["projection"]["total"] == "8.00"
    assert people["other-admin"]["projection"]["total"] == "3.00"
    assert data["combined_hypothetical_total"] == "11.00"
    categories = people["lc-employee"]["projection"]["categories"]
    assert [(categories[key]["eligible_value"], categories[key]["amount"]) for key in ("blankets", "mpacks", "chemicals")] == [
        ("300.00", "6.00"), ("100.00", "2.00"), ("96.77", "0.00")]
    assert people["other-admin"]["configured_rates"]["blankets"] == "1"
    assert {name: store.count(name) for name in before} == before


def test_employee_projection_distinguishes_missing_from_saved_zero(app, authenticated):
    store = app.extensions["store"]
    seed(store, "user-demo-admin")
    store.update_one("quotations", {"_id": "lc-quote"}, {
        "currency": "EUR", "eur_totals": {"grand_total": "100.00"},
        "lines": [{"item_id": "b", "category_id": "blankets", "master_final_total": "100.00"}],
    })
    store.update_one("users", {"_id": "lc-employee"}, {"name": "Same Name", "incentive_rates": {"blankets": 0}})
    store.insert_one("users", {"_id": "separate-person", "name": "Same Name", "role_id": "user", "active": True,
                                    "incentive_rates": {}})
    data = authenticated.get(EMPLOYEE_LOOKUP, query_string={"q": "Same Name"}).get_json()["data"]
    people = {row["_id"]: row for row in data["items"]}
    assert len(people) == 2
    assert people["lc-employee"]["configured_rates"]["blankets"] == "0"
    assert people["lc-employee"]["projection"]["categories"]["blankets"]["amount"] == "0.00"
    assert people["separate-person"]["configured_rates"] == {}
    assert people["separate-person"]["projection"]["categories"]["blankets"]["status"] == "NOT_CONFIGURED"
    assert people["separate-person"]["projection"]["total"] is None
    assert data["combined_hypothetical_total"] is None


def test_employee_lookup_reads_persisted_category_configuration_without_user_map(app, authenticated):
    store = app.extensions["store"]
    seed(store, "user-demo-admin")
    store.update_one("quotations", {"_id": "lc-quote"}, {
        "currency": "EUR", "eur_totals": {"grand_total": "100.00"},
        "lines": [{"item_id": "b", "category_id": "blankets", "master_final_total": "100.00"}],
    })
    store.update_one("users", {"_id": "lc-employee"}, {"name": "Configured Record", "incentive_rates": {}})
    store.insert_one("incentive_configurations", {"user_id": "lc-employee", "recipient_role": "user",
        "allocation_type": "creator", "scope": "category", "category_id": "blankets", "status": "ENABLED", "rate": 2})
    response = authenticated.get(EMPLOYEE_LOOKUP, query_string={"q": "Configured Record"})
    assert response.status_code == 200, response.get_json()
    row = response.get_json()["data"]["items"][0]
    assert row["configured_rates"]["blankets"] == "2"
    assert row["projection"]["categories"]["blankets"]["amount"] == "2.00"


def test_order_rates_are_quote_scoped_persisted_and_reset_without_financial_writes(app, authenticated):
    store = app.extensions["store"]
    _, order = seed(store, "user-demo-admin")
    store.update_one("users", {"_id": "lc-employee"}, {"name": "Rate Employee", "incentive_rates": {"blankets": 2}})
    for quote_id in ("lc-quote", "other-quote"):
        values = {"currency": "EUR", "eur_totals": {"grand_total": "100.00"},
                  "lines": [{"item_id": "b", "category_id": "blankets", "master_final_total": "100.00"}]}
        if quote_id == "lc-quote":
            store.update_one("quotations", {"_id": quote_id}, values)
        else:
            store.insert_one("quotations", {"_id": quote_id, "status": "Sent", **values})
    store.insert_one("orders", {"_id": "unrelated-order", "quotation_id": "other-quote", "status": "Working"})
    before_finance = {key: store.count(key) for key in ("incentives", "commission_ledger", "payments", "quote_incentive_revisions")}
    path = EMPLOYEE_LOOKUP.removesuffix("/employees")
    rates_url = path + "/order-rates"
    first = authenticated.post(rates_url, json={"revision": 0, "request_id": "specific-a",
        "changes": [{"user_id": "lc-employee", "rates": {"blankets": 3}}]})
    assert first.status_code == 200, first.get_json()
    assert first.get_json()["data"]["revision"] == 1
    assert authenticated.get(rates_url).get_json()["data"]["overrides"]["lc-employee"] == {"blankets": "3"}
    employee = authenticated.get(EMPLOYEE_LOOKUP, query_string={"q": "Rate Employee"}).get_json()["data"]["items"][0]
    assert employee["configured_rates"]["blankets"] == "2"
    assert employee["order_rates"]["blankets"] == "3"
    assert employee["projection"]["total"] == "3.00"
    assert store.find_one("users", {"_id": "lc-employee"})["incentive_rates"]["blankets"] == 2
    assert store.find_one("orders", {"_id": order["_id"]})["quote_incentive_rate_overrides"]["lc-employee"] == {"blankets": "3"}
    assert store.find_one("orders", {"_id": "unrelated-order"}).get("quote_incentive_rate_overrides") is None
    other = authenticated.get(EMPLOYEE_LOOKUP.replace("lc-quote", "other-quote"), query_string={"q": "Rate Employee"})
    assert other.get_json()["data"]["items"][0]["order_rates"]["blankets"] == "2"
    store.update_one("users", {"_id": "lc-employee"}, {"incentive_rates": {"blankets": 4}})
    assert authenticated.get(EMPLOYEE_LOOKUP, query_string={"q": "Rate Employee"}).get_json()["data"]["items"][0]["order_rates"]["blankets"] == "3"
    assert authenticated.get(EMPLOYEE_LOOKUP.replace("lc-quote", "other-quote"),
                             query_string={"q": "Rate Employee"}).get_json()["data"]["items"][0]["order_rates"]["blankets"] == "4"
    assert authenticated.post(rates_url, json={"revision": 0, "request_id": "specific-a",
        "changes": [{"user_id": "lc-employee", "rates": {"blankets": 3}}]}).status_code == 200
    assert authenticated.post(rates_url, json={"revision": 0, "request_id": "stale",
        "changes": [{"user_id": "lc-employee", "rates": {"blankets": 4}}]}).status_code == 409
    second = authenticated.post(rates_url, json={"revision": 1, "request_id": "second-employee",
        "changes": [{"user_id": "lc-manager", "rates": {"blankets": 1}}]})
    assert second.status_code == 200, second.get_json()
    assert set(second.get_json()["data"]["overrides"]) == {"lc-employee", "lc-manager"}
    individual = authenticated.post(rates_url, json={"revision": 2, "request_id": "reset-one",
        "changes": [{"user_id": "lc-employee", "rates": None}]})
    assert individual.get_json()["data"]["overrides"] == {"lc-manager": {"blankets": "1"}}
    reset = authenticated.post(rates_url, json={"revision": 3, "request_id": "reset-a", "changes": None})
    assert reset.status_code == 200, reset.get_json()
    assert reset.get_json()["data"]["overrides"] == {}
    assert authenticated.get(EMPLOYEE_LOOKUP, query_string={"q": "Rate Employee"}).get_json()["data"]["items"][0]["order_rates"]["blankets"] == "4"
    assert {key: store.count(key) for key in before_finance} == before_finance
    assert store.count(allocation.RATE_REVISIONS, {"quotation_id": "lc-quote"}) == 4


def test_order_rate_preview_and_lock_permissions(app, authenticated):
    store = app.extensions["store"]
    seed(store, "user-demo-admin")
    store.update_one("quotations", {"_id": "lc-quote"}, {"currency": "EUR",
        "lines": [{"item_id": "b", "category_id": "blankets", "master_final_total": "100.00"}]})
    path = EMPLOYEE_LOOKUP.removesuffix("/employees") + "/order-rates"
    preview_path = path + "/preview"
    before = store.count(allocation.RATE_STATES)
    response = authenticated.post(preview_path, json={"changes": [
        {"user_id": "lc-employee", "rates": {"blankets": 3}},
        {"user_id": "lc-manager", "rates": {"blankets": 1}},
    ]})
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["data"]["combined_hypothetical_total"] == "4.00"
    assert store.count(allocation.RATE_STATES) == before
    assert app.test_client().get(path).status_code == 401
    ordinary = app.test_client()
    seed_authenticated_session(app, ordinary, "lc-employee")
    assert ordinary.post(path, json={"revision": 0, "request_id": "forbidden",
        "changes": [{"user_id": "lc-employee", "rates": {"blankets": 3}}]}).status_code == 403
    assert authenticated.post(path, json={"revision": 0, "request_id": "bad",
        "changes": [{"user_id": "lc-employee", "rates": {"blankets": 2.3}}]}).status_code == 422
    assert authenticated.post(path, json={"revision": 0, "request_id": "unknown",
        "changes": [{"user_id": "lc-employee", "rates": {"not-a-category": 2}}]}).status_code == 422
    store.insert_one(allocation.STATES, {"_id": "lc-quote", "revision": 0, "locked_at": utcnow()})
    assert authenticated.post(path, json={"revision": 0, "request_id": "locked",
        "changes": [{"user_id": "lc-employee", "rates": {"blankets": 3}}]}).status_code == 423
    assert store.count(allocation.RATE_STATES) == before


def test_concurrent_quote_rate_saves_only_accept_one_revision():
    store = MemoryStore()
    actor, _ = seed(store)
    barrier = Barrier(2)
    def update(rate):
        barrier.wait()
        try:
            result = allocation.save_order_rates(store, "lc-quote", actor["_id"], {
                "revision": 0, "request_id": f"race-{rate}",
                "changes": [{"user_id": "lc-employee", "rates": {"blankets": rate}}],
            }, lambda _actor, _quote: True)
            return result["revision"]
        except PublicationError as exc:
            return exc.status
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(update, (2, 3)))
    assert sorted(results) == [1, 409]
    assert store.count(allocation.RATE_REVISIONS, {"quotation_id": "lc-quote"}) == 1


def test_rate_change_updates_existing_selected_recipient_in_same_transaction():
    store = MemoryStore()
    actor, _ = seed(store)
    store.update_one("users", {"_id": "lc-employee"}, {"incentive_rates": {"blankets": 2}})
    allocation.save(store, "lc-quote", actor["_id"], {"revision": 0, "request_id": "initial-recipient",
        "recipients": [{"user_id": "lc-employee", "rates": {"blankets": "2"}}]}, lambda _actor, _quote: True)
    before_finance = {key: store.count(key) for key in ("incentives", "commission_ledger", "payments")}
    result = allocation.save_order_rates(store, "lc-quote", actor["_id"], {"revision": 0,
        "request_id": "rate-update", "changes": [{"user_id": "lc-employee", "rates": {"blankets": 3}}]},
        lambda _actor, _quote: True)
    assert result["revision"] == 1
    state = store.find_one(allocation.STATES, {"_id": "lc-quote"})
    assert state["revision"] == 2
    revised = store.find_one(allocation.REVISIONS, {"_id": "lc-quote:2"})
    assert revised["recipients"] == [{"user_id": "lc-employee", "rates": {"blankets": "3"}}]
    assert revised["preview"]["total"] == "3.00"
    assert store.find_one("users", {"_id": "lc-employee"})["incentive_rates"]["blankets"] == 2
    assert {key: store.count(key) for key in before_finance} == before_finance
    assert allocation.save_order_rates(store, "lc-quote", actor["_id"], {"revision": 0,
        "request_id": "rate-update", "changes": [{"user_id": "lc-employee", "rates": {"blankets": 3}}]},
        lambda _actor, _quote: True) == result
    assert store.count(allocation.REVISIONS, {"quotation_id": "lc-quote"}) == 2


def test_employee_lookup_rejects_unauthenticated_and_nonadmin(app, client):
    store = app.extensions["store"]
    seed(store)
    assert client.get(EMPLOYEE_LOOKUP).status_code == 401
    store.update_one("roles", {"_id": "user"}, {"permissions": ["quotations.view", "incentives.manage"]})
    employee = seed_authenticated_session(app, client, "lc-employee")
    assert employee.get(EMPLOYEE_LOOKUP).status_code == 403


@pytest.mark.parametrize("change", [{"active": False}, {"role_id": "superadmin"}])
def test_employee_lookup_preserves_saved_recipient_after_eligibility_changes(app, authenticated, change):
    store = app.extensions["store"]
    seed(store, "user-demo-admin")
    url = EMPLOYEE_LOOKUP.removesuffix("/employees")
    store.update_one("users", {"_id": "lc-employee"}, {"name": "Original recipient"})
    recipient = {"user_id": "lc-employee", "rates": {"blankets": "2"}}
    response = authenticated.post(url, json={"revision": 0, "request_id": "original", "recipients": [recipient]})
    assert response.status_code == 201, response.get_json()
    original = response.get_json()["data"]
    duplicate = authenticated.post(url, json={"revision": 1, "request_id": "duplicate", "recipients": [recipient, recipient]})
    assert duplicate.status_code == 422

    store.update_one("users", {"_id": "lc-employee"}, {**change, "name": "Changed name"})
    lookup = authenticated.get(EMPLOYEE_LOOKUP, query_string={"q": "lc-employee"}).get_json()["data"]
    assert lookup["items"] == []
    response = authenticated.post(url, json={"revision": 1, "request_id": "retry", "recipients": [recipient]})
    assert response.status_code == 422
    assert store.count(allocation.REVISIONS) == 1
    for status, changes in (("EDITABLE", {}), ("LOCKED", {"locked_at": utcnow()}), ("VOIDED", {"voided_at": utcnow()})):
        if changes:
            store.update_one(allocation.STATES, {"_id": "lc-quote"}, changes)
        current = authenticated.get(url).get_json()["data"]
        assert current["status"] == status and current["current"] == original
        history = authenticated.get(url + "/history").get_json()["data"]
        assert history["status"] == status and history["items"] == [original]
    assert original["lines"][0]["recipient_snapshot"]["name"] == "Original recipient"


def test_corrupt_adjustment_is_quarantined_and_cannot_be_extended(managed):
    store, actor, source = managed
    save_revision(store, actor, 0, [("lc-employee", 3)])
    publish_final(store, source["_id"], actor, prepare)
    save_revision(store, actor, 1, [("lc-employee", 2)])
    row = store.find_one("commission_ledger", {"entry_type": allocation.ADJUSTMENT})
    store.update_one("commission_ledger", {"_id": row["_id"]}, {"amount_decimal": "-0.99"})
    assert not reconcile_ledger(store)["complete"]
    assert all(float(entry["available_decimal"]) == 0 for entry in balances(store)["entries"])
    with pytest.raises(PublicationError, match="does not reconcile"):
        save_revision(store, actor, 2, [("lc-employee", 1)])
    assert store.count(allocation.REVISIONS) == 2


@pytest.mark.parametrize("override", [{"amount": 0, "payment_amount": 0}, {"confirmed_by_user_id": None}, {"currency": "USD"}])
def test_positive_verified_receipt_is_required_even_after_email(managed, override):
    store, actor, source = managed
    save_revision(store, actor, 0, [("lc-employee", 3)])
    final = publish_final(store, source["_id"], actor, prepare)["final"]
    payment = receipt(store)
    store.update_one("payments", {"_id": payment["_id"]}, {"status": "CONFIRMED", "confirmed_at": utcnow(),
                                                          "confirmed_by_user_id": actor["_id"], **override})
    send_event(store, actor, final)
    assert not store.find_one(allocation.STATES, {"_id": "lc-quote"}).get("locked_at")


def test_post_oc_category_deltas_are_calculated_per_line(managed):
    store, actor, source = managed
    store.update_one("orders", {"_id": source["_id"]}, {"lines": [
        {"item_id": "blanket", "category_id": "blankets", "master_final_total": 80},
        {"item_id": "cleaner", "category_id": "chemicals", "master_final_total": 20},
    ]})

    def save_category(number, blanket, chemical):
        return allocation.save(store, "lc-quote", actor["_id"], {"revision": number, "request_id": str(number),
            "recipients": [{"user_id": "lc-employee", "rates": {"blankets": blanket, "chemicals": chemical}}]},
            lambda *_: True)

    save_category(0, 3, 2)
    publish_final(store, source["_id"], actor, prepare)
    revision = save_category(1, 2, 5)
    assert revision["preview"]["total"] == "2.60"
    rows = store.list("commission_ledger", {"entry_type": allocation.ADJUSTMENT})[0]
    assert {row["source_product_line_id"]: row["amount_decimal"] for row in rows} == {"blanket": "-0.80", "cleaner": "0.60"}
    assert reconcile_ledger(store)["complete"]


def test_customer_commission_view_reuses_order_basis_and_final_snapshot(app, authenticated):
    store = app.extensions["store"]
    actor, order = seed(store, "user-demo-admin")
    customer = {"_id": order["customer_id"]}
    quote = {"_id": order["quotation_id"]}
    store.update_one("quotations", quote, {"customer_id": order["customer_id"], "currency": "EUR",
                                          "eur_totals": {"grand_total": 80}, "status": "Sent"})
    store.delete_one("orders", {"_id": order["_id"]})
    url = "/api/v1/quotations/lc-quote/incentive-allocation/customer-commission"
    assert app.test_client().get(url).status_code == 401
    projected = authenticated.get(url).json["data"]
    assert projected["basis"] == "quotation"
    assert projected["recipient"]["company"] == "Synthetic customer"
    assert projected["recipient"]["bearer"] == "Bearer"
    assert projected["recipient"]["amount"] == "3.20"
    assert not store.count("incentives")
    assert not store.count("commission_ledger")

    store.insert_one("orders", order)
    projected = authenticated.get(url).json["data"]
    assert projected["basis"] == "order"
    assert projected["recipient"]["amount"] == "4.00"
    assert preview(store, order)["total"] == "4.00"  # employee/manager only
    assert authenticated.post(url, json={}).status_code == 405

    publish_final(store, order["_id"], actor, prepare)
    store.update_one("customers", customer, {"incentive_bearer_name": "Replacement", "customer_incentive_percentage": 10})
    recorded = authenticated.get(url).json["data"]
    assert recorded["state"] == "recorded"
    assert recorded["recipient"]["bearer"] == "Bearer"
    assert recorded["recipient"]["amount"] == "4.00"
    store.update_one("users", {"_id": actor["_id"]}, {"role_id": "admin"})
    assert authenticated.get(url).status_code == 403


def test_customer_category_commission_aggregates_net_eur_and_freezes_defaults():
    from app.finance.service import customer_incentive_snapshot, freeze_customer_incentive
    from app.services.business_logic import customer_category_rates, validate_customer_category_rates

    store = MemoryStore()
    client = {"_id": "category-customer", "name": "Category customer", "have_to_give_incentive": True,
              "incentive_bearer_name": "Synthetic bearer", "incentive_designation": "Buyer",
              "customer_incentive_percentage": 1.5}
    assert customer_category_rates(client) == dict.fromkeys(("blankets", "mpacks", "chemicals"), 1.5)
    assert customer_category_rates({**client, "customer_incentive_rates": {"blankets": 0}}) == {"blankets": 0}
    assert validate_customer_category_rates({"blankets": 0, "mpacks": None}) == {"blankets": 0}
    with pytest.raises(ValueError):
        validate_customer_category_rates({"blankets": 1.25})
    store.insert_one("customers", {**client, "customer_incentive_rates": {"blankets": 1.5, "mpacks": 2, "chemicals": 0}})
    order = {"_id": "category-order", "quotation_id": "category-quote", "customer_id": client["_id"], "currency": "INR",
             "lines": [{"category_id": "blankets", "quantity": 2, "master_final_total": "200.00", "discount_percent": 10},
                       {"category_id": "blankets", "master_final_total": "226.50"},
                       {"category_id": "mpacks", "master_final_total": "70.27"},
                       {"category_id": "chemicals", "master_final_total": "80.00"},
                       {"category_id": "transport", "master_final_total": "25.00"}]}
    freeze_customer_incentive(store, order)
    store.update_one("customers", {"_id": client["_id"]}, {"customer_incentive_rates": {"blankets": 10},
                     "incentive_bearer_name": "Later bearer"})
    frozen = customer_incentive_snapshot(store, order)
    assert frozen["bearer_name_snapshot"] == "Synthetic bearer"
    assert frozen["amount_decimal"] == "7.81"
    assert [(r["base"], r["rate"], r["amount"]) for r in frozen["category_breakdown"]] == [
        ("426.50", "1.5", "6.40"), ("70.27", "2", "1.41"), ("80.00", "0", "0.00")]
    assert not store.count("incentives")


def test_customer_category_rate_migration_and_partial_edit(app, authenticated):
    from pathlib import Path

    from app.services.seed import ensure_business_logic_schema

    store = app.extensions["store"]
    legacy = {"_id": "category-migration", "name": "Legacy customer", "active": True,
              "have_to_give_incentive": True, "incentive_bearer_name": "Legacy bearer",
              "incentive_designation": "Buyer", "customer_incentive_percentage": 1.5}
    store.insert_one("customers", legacy)
    directory = Path(app.config["DATA_DIRECTORY"])
    ensure_business_logic_schema(store, directory)
    saved = store.find_one("customers", {"_id": legacy["_id"]})
    assert saved["customer_incentive_rates"] == {"blankets": 1.5, "mpacks": 1.5, "chemicals": 1.5}
    path = f"/api/v1/customers/{legacy['_id']}"
    changed = authenticated.patch(path, json={"customer_incentive_rates": {"mpacks": 2, "chemicals": 0}})
    assert changed.status_code == 200, changed.json
    ensure_business_logic_schema(store, directory)
    saved = store.find_one("customers", {"_id": legacy["_id"]})
    assert saved["customer_incentive_rates"] == {"blankets": 1.5, "mpacks": 2, "chemicals": 0}
    assert saved["customer_incentive_percentage"] == 1.5
    store.update_one("users", {"_id": "user-demo-admin"}, {"role_id": "admin"})
    denied = authenticated.patch(path, json={"customer_incentive_rates": {"blankets": 10}})
    assert denied.status_code in (403, 404)
