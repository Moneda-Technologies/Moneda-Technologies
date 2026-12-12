"""Startup operation diagnostics and narrowly scoped quotation repair boundary."""
from copy import deepcopy

from app.finance.publication import PublicationError, atomic
from app.quotations.integrity import repair_stale_conversions


class StartupOperation:
    def __init__(self, app, name, *, required=True, mutating=True):
        self.app, self.name, self.required = app, name, required
        self.state = {"operation": name, "required": required, "stage": "begin",
            "mutation_began": None if mutating else False,
            "mutation_confirmed": None if mutating else False, "outcome_uncertain": mutating}

    def progress(self, stage, **facts):
        self.state.update(stage=stage, **facts)

    def run(self, operation):
        try:
            result = operation()
        except Exception as exc:
            self.state.update(status="failed", error=type(exc).__name__,
                recovery="review_original_evidence_then_retry_startup;do_not_replay_financial_commands")
            self.app.extensions.setdefault("startup_operations", []).append(dict(self.state))
            self.app.logger.error("startup_operation %s", self.state)
            if self.required:
                raise
            return None
        self.state.update(status="completed")
        self.app.extensions.setdefault("startup_operations", []).append(dict(self.state))
        self.app.logger.info("startup_operation %s", self.state)
        return result


def _invalid():
    raise PublicationError("Startup quotation repair requires evidence review", 409,
        "STARTUP_QUOTATION_REPAIR_REVIEW_REQUIRED")


class _QuotationPlan:
    """Capture the existing helper's writes; source records remain untouched."""
    def __init__(self, store):
        self.store, self.updates, self.inserts = store, [], []

    def find_one(self, collection, query):
        return self.store.find_one(collection, query)

    def list(self, collection, query=None, **kwargs):
        rows, total = self.store.list(collection, query, **kwargs)
        if total > len(rows):
            _invalid()  # Never repair a silently truncated history.
        return rows, total

    def update_one(self, collection, query, changes, *, unset_fields=None):
        row = self.find_one(collection, query)
        if set(query) != {"_id"} or not row:
            _invalid()
        self.updates.append((collection, deepcopy(row), deepcopy(changes), unset_fields))
        return {**row, **changes}

    def insert_one(self, collection, values):
        self.inserts.append((collection, deepcopy(values)))
        return values


def preflight_conversions(store):
    plan = _QuotationPlan(store)
    # Validate the whole input before even constructing proposed history events.
    rows, _ = plan.list("quotations", limit=100_000)
    for row in rows:
        if not row.get("_id") or not isinstance(row.get("history", []), list) or any(
                not isinstance(event, dict) for event in row.get("history", [])):
            _invalid()
    result = repair_stale_conversions(plan)
    return plan, result


def repair_startup_conversions(store, *, progress=None):
    notify = progress or (lambda *a, **kw: None)
    notify("preflight", mutation_began=False, mutation_confirmed=False, outcome_uncertain=False)
    plan, result = preflight_conversions(store)
    if not plan.updates and not plan.inserts:
        notify("noop", mutation_began=False, mutation_confirmed=False, outcome_uncertain=False)
        return result
    mutated = [False]
    def run(tx):
        mutated[0] = False
        notify("transaction_preflight", mutation_began=False, mutation_confirmed=False, outcome_uncertain=False)
        plan, result = preflight_conversions(tx)
        if not plan.updates and not plan.inserts:
            return result
        mutated[0] = True
        notify("apply", mutation_began=True, mutation_confirmed=None, outcome_uncertain=True)
        for collection, original, changes, unset in plan.updates:
            if not tx.update_one(collection, {"_id": original["_id"], "updated_at": original.get("updated_at")},
                    changes, unset_fields=unset):
                _invalid()
        for collection, values in plan.inserts:
            tx.insert_one(collection, values)
        return result
    result = atomic(store, run)
    notify("committed" if mutated[0] else "noop", mutation_began=mutated[0], mutation_confirmed=mutated[0], outcome_uncertain=False)
    return result
