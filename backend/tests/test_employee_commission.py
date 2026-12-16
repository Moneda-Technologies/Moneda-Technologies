from copy import deepcopy

from app.finance.publication import publish_final
from app.finance.service import build_internal_incentive_lines
from app.services.business_logic import resolve_incentive_configuration
from test_commission_lifecycle import prepare, seed


DIRECTORY = "/api/v1/admin/commission-employees"


def employee(store, key, *, role="user", **fields):
    return store.insert_one("users", {
        "_id": key, "name": key.replace("-", " ").title(), "email": f"{key}@example.test",
        "active": True, "role_id": role, **fields,
    })


def save(client, employee_id, slot, recipient_id, rate, segment="DEALER", status="ENABLED"):
    return client.put(f"{DIRECTORY}/{employee_id}/settings", json={
        "slot": slot, "recipient_id": recipient_id, "client_type": segment,
        "categories": {"blankets": {"status": status, "rate": rate}},
    })


def test_directory_search_role_filter_pagination_and_data_minimization(app, authenticated):
    store = app.extensions["store"]
    for number in range(107):
        employee(store, f"directory-fixture-{number:03}", password_hash="private")
    employee(store, "directory-inactive")
    store.update_one("users", {"_id": "directory-inactive"}, {"active": False})
    entries = []
    for page in range(1, 6):
        response = authenticated.get(DIRECTORY, query_string={"q": "directory-", "role": "user", "page": page})
        assert response.status_code == 200
        data = response.json["data"]
        assert data["total"] == 107 and data["pages"] == 5
        entries.extend(row["id"] for row in data["items"])
        for row in data["items"]:
            assert set(row) == {"id", "name", "email", "role", "role_id", "managers", "summary"}
    assert len(set(entries)) == 107
    for query in ("Directory Fixture 106", "directory-fixture-106@example.test"):
        data = authenticated.get(DIRECTORY, query_string={"q": query}).json["data"]
        assert [row["id"] for row in data["items"]] == ["directory-fixture-106"]
    data = authenticated.get(DIRECTORY, query_string={"q": "manager", "role": "user"}).json["data"]
    assert data["total"] == 0


def test_assignments_validate_and_open_correct_recipients(app, authenticated):
    store = app.extensions["store"]
    person = employee(store, "workspace-salesperson")
    first = employee(store, "workspace-first", role="manager_sales_admin")
    second = employee(store, "workspace-second", role="manager")
    path = f"/api/v1/admin/users/{person['_id']}"
    assert authenticated.patch(path, json={"manager_id": first["_id"], "second_manager_id": second["_id"]}).status_code == 200
    assignments = authenticated.get("/api/v1/admin/users").json["data"]["items"]
    user = next(row for row in assignments if row["_id"] == person["_id"])
    assert ", ".join([user["manager"]["name"], user["second_manager"]["name"]]) == "Workspace First, Workspace Second"
    slots = authenticated.get(f"{DIRECTORY}/{person['_id']}/settings").json["data"]["slots"]
    for slot, recipient in (("creator", person), ("manager", first), ("second_manager", second)):
        assert slots[slot]["recipient"]["id"] == recipient["_id"]
        assert slots[slot]["editable"]
    for invalid in (person["_id"], first["_id"], "missing"):
        assert authenticated.patch(path, json={"second_manager_id": invalid}).status_code == 422
    assert authenticated.patch(path, json={"second_manager_id": None}).status_code == 200
    slots = authenticated.get(f"{DIRECTORY}/{person['_id']}/settings").json["data"]["slots"]
    assert slots["second_manager"]["recipient"] is None and "No manager" in slots["second_manager"]["issue"]
    assert slots["manager"]["recipient"]["id"] == first["_id"]


def test_scope_ceiling_and_oc_publication_history(app, authenticated):
    store = app.extensions["store"]
    actor, source = seed(store)
    second = employee(store, "workspace-second", role="manager_sales_admin")
    emp = "lc-employee"
    first = "lc-manager"
    store.update_one("users", {"_id": emp}, {"manager_id": first, "second_manager_id": second["_id"]})
    employee(store, "workspace-other", manager_id=first)
    source = store.update_one("orders", {"_id": source["_id"]}, {"second_manager_id_at_creation": second["_id"]})
    store.update_one("users", {"_id": second["_id"]}, {"incentive_rates": {"blankets": 1}})
    default_lines, _, _ = build_internal_incentive_lines(store, source)
    assert {line["recipient_user_id"] for line in default_lines} == {emp, first}
    store.insert_one("incentive_rules", {"allocation_type": "manager_override", "client_type": "DEALER",
        "recipient_role": "manager_sales_admin", "category_id": "blankets", "active": True,
        "rule_kind": "maximum", "maximum_rate": 3})
    for slot, recipient, rate in (("creator", emp, 2.5), ("manager", first, 2), ("second_manager", second["_id"], 1.5)):
        response = save(authenticated, emp, slot, recipient, rate)
        assert response.status_code == 200, response.json
    assert save(authenticated, emp, "second_manager", second["_id"], 3.5).status_code == 422
    assert save(authenticated, emp, "second_manager", second["_id"], True).status_code == 422
    assert save(authenticated, emp, "second_manager", first, 2).status_code == 409
    assert save(authenticated, "workspace-other", "manager", first, 0.5).status_code == 200
    for employee_id, rate in ((emp, 2), ("workspace-other", 0.5)):
        result = resolve_incentive_configuration(
            store, recipient=store.find_one("users", {"_id": first}), client_type="DEALER", category_id="blankets",
            allocation_type="manager_override", commission_employee_id=employee_id, strict=True,
        )
        assert result["rate"] == rate
    store.update_one("quotations", {"_id": "lc-quote"}, {
        "created_by_user_id": emp, "created_by_role": "user", "manager_id_at_creation": first,
        "second_manager_id_at_creation": second["_id"], "customer_id": source["customer_id"],
        "client_type_at_creation": "DEALER", "currency": "EUR", "lines": source["lines"],
        "eur_totals": source["eur_totals"],
    })
    lookup = authenticated.get("/api/v1/quotations/lc-quote/incentive-allocation/employees",
                               query_string={"q": "Workspace Second"})
    assert lookup.status_code == 200, lookup.json
    projection, = lookup.json["data"]["items"]
    assert projection["configured_rates"] == {"blankets": "1.5"}
    assert projection["projection"]["total"] == "1.50"
    result = publish_final(store, source["_id"], actor, prepare)
    parent = store.find_one("incentives", {"order_id": result["final"]["_id"]})
    assert parent["second_manager_user_id"] == second["_id"]
    expected = {"creator": (emp, "2.50"), "manager_override": (first, "2.00"),
                "second_manager_override": (second["_id"], "1.50")}
    assert {line["allocation_type"]: (line["recipient_user_id"], line["incentive_amount_decimal"])
            for line in parent["incentive_lines"] if "allocation_type" in line} == expected
    allocations = store.list("incentive_allocations", {"incentive_id": parent["_id"]}, limit=20)[0]
    assert len(allocations) == 4  # Three employee identities and the existing customer projection.
    assert len({row["_id"] for row in allocations}) == 4
    ledger_before = store.list("commission_ledger", {"source_incentive_id": parent["_id"]}, limit=20)[0]
    assert len(ledger_before) == 4
    assert len({row["_id"] for row in ledger_before}) == 4
    historical = deepcopy(parent["incentive_lines"])
    assert save(authenticated, emp, "second_manager", second["_id"], 2.5).status_code == 200
    assert not publish_final(store, source["_id"], actor, prepare)["created"]
    assert store.find_one("incentives", {"_id": parent["_id"]})["incentive_lines"] == historical
    assert store.count("incentive_allocations", {"incentive_id": parent["_id"]}) == 4
    assert store.list("commission_ledger", {"source_incentive_id": parent["_id"]}, limit=20)[0] == ledger_before


def test_unprivileged_salesperson_cannot_read_or_change_other_employee_settings(app, authenticated):
    store = app.extensions["store"]
    target = employee(store, "workspace-target")
    store.update_one("users", {"_id": "user-demo-admin"}, {"role_id": "user"})
    assert authenticated.get(DIRECTORY).status_code == 403
    assert authenticated.get(f"{DIRECTORY}/{target['_id']}/settings").status_code == 403
    assert save(authenticated, target["_id"], "creator", target["_id"], 1).status_code == 403


def test_segment_settings_inherit_disable_and_respect_existing_precedence(app, authenticated):
    store = app.extensions["store"]
    person = employee(store, "segment-salesperson", incentive_rates={"blankets": 1.5})
    user_id = person["_id"]
    path = f"{DIRECTORY}/{user_id}/settings"
    for segment, rate, maximum in (("WHOLESALER", 1, 4), ("DEALER", 2, 3), ("CUSTOMER", 2.5, 5)):
        for rule_kind, value in (("default", rate), ("maximum", maximum)):
            store.insert_one("incentive_rules", {
                "allocation_type": "creator", "recipient_role": "user", "category_id": "blankets",
                "client_type": segment, "rule_kind": rule_kind, "rate": value, "active": True,
            })

    def settings(segment):
        response = authenticated.get(path, query_string={"client_type": segment})
        assert response.status_code == 200
        data = response.json["data"]
        assert data["client_type"] == segment
        assert data["segments"] == [{"id": "WHOLESALER", "label": "Distributor"},
                                    {"id": "DEALER", "label": "Dealer"},
                                    {"id": "CUSTOMER", "label": "Customer"}]
        return {row["id"]: row for row in data["slots"]["creator"]["categories"]}

    wildcard = store.insert_one("incentive_configurations", {
        "user_id": user_id, "allocation_type": "creator", "scope": "category", "category_id": "blankets",
        "status": "ENABLED", "rate": 1.5, "employee_workspace": True,
    })
    # Reading the popup leaves the existing all-segment configuration untouched.
    before = store.count("incentive_configurations")
    assert settings("WHOLESALER")["blankets"]["effective_rate"] == 1.5
    assert settings("DEALER")["blankets"]["saved_rate"] is None
    assert settings("CUSTOMER")["mpacks"]["effective_rate"] is None
    assert store.count("incentive_configurations") == before
    assert save(authenticated, user_id, "creator", user_id, 3.5, "DEALER").status_code == 422
    assert save(authenticated, user_id, "creator", user_id, 3.5, "WHOLESALER").status_code == 200
    assert save(authenticated, user_id, "creator", user_id, 0, "DEALER", "DISABLED").status_code == 200
    assert save(authenticated, user_id, "creator", user_id, 0, "CUSTOMER", "INHERIT").status_code == 200
    assert save(authenticated, user_id, "creator", user_id, 0, None).status_code == 422
    assert settings("WHOLESALER")["blankets"]["effective_rate"] == 3.5
    assert settings("DEALER")["blankets"]["effective_status"] == "DISABLED"
    assert settings("DEALER")["blankets"]["saved_rate"] is None
    assert settings("CUSTOMER")["blankets"]["effective_rate"] == 2.5
    assert settings("CUSTOMER")["blankets"]["source"] == "CATEGORY_ROLE"
    assert settings("WHOLESALER")["mpacks"]["maximum"] is None
    assert save(authenticated, user_id, "creator", user_id, 0, "WHOLESALER", "INHERIT").status_code == 200
    assert settings("WHOLESALER")["blankets"]["effective_rate"] == 1
    assert store.find_one("incentive_configurations", {"_id": wildcard["_id"]}) == wildcard
    events = store.list("audit_logs", {"action": "incentive.employee_configuration_updated", "entity_id": user_id}, limit=20)[0]
    assert any(event["metadata"]["categories"][0]["previous_rate"] == 3.5 for event in events)

    for scope, field, value, rate in (("customer", "customer_id", "special-buyer", 2),
                                      ("product", "product_id", "special-product", 3)):
        store.insert_one("incentive_configurations", {
            "user_id": user_id, "allocation_type": "creator", "scope": scope, field: value,
            "status": "ENABLED", "rate": rate,
        })
    def applied(**context):
        return resolve_incentive_configuration(store, recipient=person, client_type="WHOLESALER",
                                               category_id="blankets", **context)["rate"]
    assert applied(customer_id="special-buyer", product_id="special-product") == 2
    assert applied(product_id="special-product") == 3


def test_embedded_ceiling_is_preserved_after_segment_override(app, authenticated):
    store = app.extensions["store"]
    user = employee(store, "embedded-ceiling-employee")
    user_id = user["_id"]
    store.insert_one("incentive_rules", {
        "allocation_type": "creator", "recipient_role": "user", "category_id": "blankets",
        "client_type": "DEALER", "rate": 1, "maximum_rate": 3,
    })
    def maximum():
        data = authenticated.get(f"{DIRECTORY}/{user_id}/settings?client_type=DEALER").json["data"]
        return data["slots"]["creator"]["categories"][0]["maximum"]

    assert maximum() == 3
    assert save(authenticated, user_id, "creator", user_id, 3.5).status_code == 422
    assert save(authenticated, user_id, "creator", user_id, 0, status="DISABLED").status_code == 200
    assert maximum() == 3
    assert save(authenticated, user_id, "creator", user_id, 2.5).status_code == 200
    assert save(authenticated, user_id, "creator", user_id, 3.5).status_code == 422
