"""Action signatures and conditional transitions: synthetic MemoryStore only."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
import time
import pytest
from itsdangerous.timed import TimestampSigner
from app.finance.settlements import action_authorization, approve, finish, settlement, balances
from app.finance.publication import PublicationError, TransactionStore
from test_commission_settlements import ready, approval, payment


def issued(store, actor, action, body, key=None):
    body = {k:v for k,v in body.items() if k != "authorization_token"}
    auth = action_authorization(store, actor, action, body, key)
    return {**body, "authorization_token": auth["authorization_token"]}

@pytest.mark.parametrize("field,value", [("amount_decimal","1.00"),("currency","USD"),("recipient_id","someone"),("recipient_category","MANAGER_COMMISSION"),("idempotency_key","different")])
def test_changed_approval_request_rejects_without_effect(ready, field, value):
    store, actor = ready
    body = issued(store,actor,"approval",approval(store))
    body[field] = value
    before = deepcopy(store._data)
    with pytest.raises(PublicationError): approve(store,actor,body)
    assert store._data == before

@pytest.mark.parametrize("field,value", [("amount_decimal","1.00"),("currency","USD"),("recipient_id","lc-manager"),("status","SETTLED"),("lifecycle_version",99),("beneficiary_reference","changed"),("approved_by","other")])
def test_changed_settlement_invalidates_payment(ready, field, value):
    store, actor = ready
    record = approve(store,actor,issued(store,actor,"approval",approval(store)))
    body = issued(store,actor,"payment",payment(store,record),record["_id"])
    store.update_one("commission_settlements",{"_id":record["_id"]},{field:value})
    before = deepcopy(store._data)
    with pytest.raises(PublicationError): finish(store,actor,record["_id"],body)
    assert store._data == before

@pytest.mark.parametrize("action", ["approval","payment"])
@pytest.mark.parametrize("change", ["bank","actor","expired","forged","missing","source","demoted","inactive"])
def test_authorization_context_and_expiry(ready,monkeypatch,action,change):
    store,actor=ready
    record = approve(store,actor,issued(store,actor,"approval",approval(store))) if action == "payment" else None
    key = record["_id"] if record else None
    body = payment(store,record) if record else approval(store)
    if change == "expired":
        with monkeypatch.context() as patch:
            patch.setattr(TimestampSigner,"get_timestamp",lambda self:int(time.time())-301)
            body=issued(store,actor,action,body,key)
    else: body=issued(store,actor,action,body,key)
    if change == "bank": store.insert_one("user_bank_details",{"_id":"bank","user_id":"lc-employee","account_number":"synthetic"})
    if change == "actor":
        actor=store.insert_one("users",{"_id":"second-admin","role_id":"superadmin","active":True})
    if change == "demoted": store.update_one("users",{"_id":actor["_id"]},{"role_id":"admin"})
    if change == "inactive": store.update_one("users",{"_id":actor["_id"]},{"active":False})
    if change == "forged": body["authorization_token"]="fake"
    if change == "missing": body.pop("authorization_token")
    if change == "source": store.update_one("orders",{"_id":"lc-source"},{"status":"Cancelled"})
    before=deepcopy(store._data)
    with pytest.raises(PublicationError):
        if record: finish(store,actor,key,body)
        else: approve(store,actor,body)
    assert store._data == before

def test_wrong_action_and_replay_have_no_second_effect(ready):
    store,actor=ready
    body=issued(store,actor,"approval",approval(store))
    record=approve(store,actor,body)
    assert approve(store,actor,body)==record
    pay=issued(store,actor,"payment",payment(store,record),record["_id"])
    bad={**pay,"authorization_token":body["authorization_token"]}
    before=deepcopy(store._data)
    with pytest.raises(PublicationError): finish(store,actor,record["_id"],bad)
    assert store._data==before
    paid=finish(store,actor,record["_id"],pay)
    assert finish(store,actor,record["_id"],pay)==paid
    with pytest.raises(PublicationError): finish(store,actor,record["_id"],{**pay,"idempotency_key":"replay"})
    assert balances(store)["discrepancies"]==[]

def test_conditional_transition_mismatch_rolls_back_all_effects(ready,monkeypatch):
    store,actor=ready
    record=approve(store,actor,issued(store,actor,"approval",approval(store)))
    body=issued(store,actor,"payment",payment(store,record),record["_id"])
    original=TransactionStore.update_one
    def mismatch(self,collection,query,changes,**kw):
        if collection=="commission_settlements":
            assert query["status"]=="PENDING_SETTLEMENT" and query["lifecycle_version"]==1
            return None
        return original(self,collection,query,changes,**kw)
    monkeypatch.setattr(TransactionStore,"update_one",mismatch)
    before=deepcopy(store._data)
    with pytest.raises(PublicationError): finish(store,actor,record["_id"],body)
    assert store._data==before

def test_concurrent_replay_one_reservation(ready):
    store,actor=ready
    body=issued(store,actor,"approval",approval(store))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:approve(store,actor,body),range(2)))
    assert results[0]==results[1]
    assert store.count("commission_settlements")==1
    assert balances(store)["discrepancies"]==[]

@pytest.mark.parametrize("field,value", [("payment_reference","CHANGED"),("payment_method","changed"),("payment_date","2020-01-01T00:00:00Z")])
def test_changed_payment_request_rejects(ready,field,value):
    store,actor=ready
    record=approve(store,actor,issued(store,actor,"approval",approval(store)))
    body=issued(store,actor,"payment",payment(store,record),record["_id"])
    body[field]=value
    before=deepcopy(store._data)
    with pytest.raises(PublicationError): finish(store,actor,record["_id"],body)
    assert store._data==before

def test_customer_authorization_stays_blocked(ready):
    store,actor=ready
    with pytest.raises(PublicationError):
        issued(store,actor,"approval",approval(store,"1.00","CUSTOMER_INCENTIVE"))
