# Moneda commission system flowcharts

Inspected main at 1af0302 on 2026-12-01. These diagrams describe **current code**, including exception paths, not the proposed redesign. Source and evidence labels: [current-state investigation](moneda-commission-system-current-state.md). There is no numeric revenue slab engine in the inspected implementation.

## A. Configuration and rate selection

Sources: admin/routes.py configuration handlers; services/business_logic.py:resolve_incentive_configuration/resolve_incentive_maximum; services/seed.py:_seed_default_incentive_rules.

~~~mermaid
flowchart TD
    A["Configure incentive"] --> B{"Configuration path?"}
    B -->|Individual configuration or legacy user rates| C{"Actor is Superadmin?"}
    C -->|No| DENY["403; no authorized write"]
    C -->|Yes| VALID["Validate scope, role, status, rate and dates"]
    VALID --> CAP{"Individual enabled rate exceeds maximum?"}
    CAP -->|Yes| ERR["422"]
    CAP -->|No| STORE["Persist configuration; audit; future OCs only"]
    B -->|Default or maximum rules| PERM{"Actor has incentives.manage?"}
    PERM -->|No| DENY
    PERM -->|Yes| RULE["Validate identity, rate and dates; write rules; audit"]
    RULE --> STORE
    B -->|Customer bearer incentive| CUSTOMER["Customer permission and enabled-field validation"]
    CUSTOMER --> STORE
    STORE --> RESOLVE["At finalization: resolve for each recipient and line"]
    RESOLVE --> ELIG{"Supported recipient role?"}
    ELIG -->|No| ZERO["Zero / ineligible snapshot"]
    ELIG -->|Yes| SPEC["Individual scopes: customer, product, category, client type, person, default"]
    SPEC --> STATUS{"Most specific applicable status?"}
    STATUS -->|Disabled| ZERO
    STATUS -->|Inherit or not configured| NEXT["Continue broader scope"]
    NEXT --> SPEC
    STATUS -->|Enabled| MAX["Resolve maximum and validate individual rate"]
    SPEC -->|No selected individual config| LEGACY{"Nonzero legacy category map?"}
    LEGACY -->|Yes, category present| LEGACYRATE["Use legacy rate; compatibility ceiling exception"]
    LEGACY -->|Yes, category absent| ZERO
    LEGACY -->|No| DEFAULT["Match persisted rules by specificity, role and latest timestamp"]
    DEFAULT -->|No match| ZERO
    DEFAULT -->|Match| FALLBACK["Use rule; default ceiling compatibility exception"]
    MAX -->|Rate exceeds maximum| FAIL["Configuration validation error"]
    MAX -->|Valid| SNAP["Snapshot rate, source, ceiling and base label"]
    FALLBACK --> SNAP
    LEGACYRATE --> SNAP
~~~

The scope loop is conceptual: code iterates each scope once; INHERIT/NOT_CONFIGURED advances to the next scope. Date windows are inclusive. The configured base label does not dispatch different internal formulas. Startup adds no fresh default rates; legacy migration behavior is separate.

## B. Quotation through final OC calculation

Sources: orders/routes.py:convert_quotation, _recalculate_working_order, finalize_order; finance/service.py:create_incentive_for_order; finance/routes.py:confirm_payment.

~~~mermaid
flowchart TD
    Q["Server-priced quotation"] --> W["Convert to editable working Order"]
    W --> CTX["Snapshot converter role, manager ID, customer type and commercial lines"]
    CTX --> EDIT["Optional item edits; server totals; reset materials gate"]
    EDIT --> TERMS{"Advance payment terms?"}
    TERMS -->|Yes| RECORD["Record receipt awaiting Superadmin"]
    RECORD --> CONF{"Superadmin confirms receipt?"}
    CONF -->|Reject| CORRECT["Correct / resubmit payment"]
    CORRECT --> RECORD
    CONF -->|Yes| BANK["CONFIRMED receipt; sync invoice"]
    BANK --> EARLY["Attempt activation; no incentive yet returns None"]
    EARLY --> FULL{"Confirmed receipts cover invoice?"}
    FULL -->|No| RECORD
    FULL -->|Yes| FINALGATE["Superadmin finalization permitted"]
    TERMS -->|No| MAT{"Materials ready for dispatch?"}
    MAT -->|No| WAIT["Wait; finalization rejected"]
    WAIT --> MAT
    MAT -->|Yes| FINALGATE
    FINALGATE --> EXIST{"Final OC already exists?"}
    EXIST -->|Yes| RETURN["Return existing OC"]
    EXIST -->|No| PREFLIGHT["Validate current incentive configuration and customer bearer"]
    PREFLIGHT -->|Invalid category / config| ERROR["Reject or error; no completed OC"]
    PREFLIGHT -->|Valid / optional missing rate| OC["Insert final immutable commercial OC"]
    OC --> INC["Create PENDING PAYMENT incentive and PENDING line allocations"]
    INC -->|Failure| COMP["Delete newly inserted OC; partial financial writes may remain"]
    INC -->|Success| LINK["Link OC, Order and quotation; archive version / PDF"]
    LINK --> BUG["Advance ordering gap: prior confirmed receipts not replayed"]
    LINK --> LATER["Non-Advance later receipt confirmation can activate existing incentive"]
~~~

Uniqueness constrains final source order and incentive order IDs. The multi-document sequence is not a financial transaction; a process lock does not provide cross-worker atomicity.

## C. Allocation between recipients

Sources: finance/service.py:build_internal_incentive_lines, build_incentive_lines, customer_incentive_snapshot, create_incentive_for_order.

~~~mermaid
flowchart TD
    O["Final OC calculation"] --> CR["Read converter via created_by_user_id; use stored creator role branch"]
    CR --> ROLE{"Creator role at working-Order creation?"}
    ROLE -->|User| U["Calculate user per-line flat percentage"]
    U --> MID{"manager_id_at_creation resolves user document?"}
    MID -->|Yes| M["Calculate manager_override separately on full same line base"]
    MID -->|No| INTERNAL["Internal recipient line snapshots"]
    M --> INTERNAL
    ROLE -->|Manager or manager_sales_admin| MC["Calculate creator percentage for manager only"]
    MC --> INTERNAL
    ROLE -->|Admin or Superadmin| NONE["No internal allocations"]
    NONE --> INTERNAL
    INTERNAL --> ROUND["Round recipient total HALF_UP; residual on last line"]
    ROUND --> GROSS["Sum internal line amounts for parent gross"]
    GROSS --> CUST{"Customer incentive enabled?"}
    CUST -->|No| SAVE["Persist parent and child allocations"]
    CUST -->|Yes| CV{"Bearer, designation and percentage valid?"}
    CV -->|No| ERR["Reject customer configuration"]
    CV -->|Yes| CB["Calculate separate customer amount using OC base resolver"]
    CB --> SEPARATE["Add CUSTOMER line and allocation; exclude from internal parent gross"]
    SEPARATE --> SAVE
    SAVE --> REPORT["Views regroup embedded snapshots by recipient"]
~~~

Manager rates are additive, not a split of a single pool. No combined cap is enforced. Current inactive managers can resolve. Negative last-line residuals are possible. Current recipient report net/paid fields do not form a reconciled settlement ledger.

## D. Activation, settlement, adjustment and cancellation

Sources: finance/service.py:activate_incentive/recompute_incentive_totals/cancel_unpaid_incentives_for_order; finance/routes.py receipt, incentive and credit-note handlers; orders/routes.py:delete_order.

~~~mermaid
flowchart TD
    P["PENDING PAYMENT snapshot"] --> RECEIPT["Superadmin bank confirmation attempts activation"]
    RECEIPT --> FOUND{"Incentive found?"}
    FOUND -->|No| GAP["No replay queue; later creation remains pending"]
    FOUND -->|Yes| ALREADY{"Already activated?"}
    ALREADY -->|Yes| NOOP["Return existing incentive"]
    ALREADY -->|No| ACTIVE["Set ACTIVE; due = confirmed_at plus 30 days"]
    ACTIVE --> READ["List/detail or financial command recomputes parent totals"]
    READ --> DUE{"Due date reached?"}
    DUE -->|Same UTC date| D["DUE"]
    DUE -->|Later date| OD["OVERDUE"]
    DUE -->|No| A["ACTIVE"]
    P --> PAY["Superadmin pay endpoint"]
    ACTIVE --> PAY
    D --> PAY
    OD --> PAY
    PAY --> AMOUNT{"Paid amount nonnegative?"}
    AMOUNT -->|No| ERR["422"]
    AMOUNT -->|Yes| REPLACE["Replace parent paid_amount; audit; recompute"]
    REPLACE --> REM{"Remaining <= 0?"}
    REM -->|Yes, activated or nonstandard prior status| PAID["PAID"]
    REM -->|No| OPEN["Remaining liability; parent status calculation"]
    ACTIVE --> VOID["Receipt void updates invoice only"]
    VOID --> UNCHANGED["Existing activation not reversed"]
    P --> CN["Authorized credit-note creation"]
    ACTIVE --> CN
    PAID --> CN
    CN --> DEDUCT["APPROVED note and adjustment rows; update parent deduction"]
    DEDUCT --> READ
    DEDUCT --> CV["Superadmin void with reason"]
    CV --> RESTORE["Exclude void notes; recompute parent deduction"]
    RESTORE --> READ
    P --> CANCEL{"Cancel incentive / delete originating OC?"}
    ACTIVE --> CANCEL
    CANCEL --> LOCK{"Any paid amount or payout link?"}
    LOCK -->|Yes| BLOCK["409; retain history"]
    LOCK -->|No| SOFT["Soft-cancel unpaid incentive and allocations; audit"]
    SOFT --> REACT["Later first activation can incorrectly reactivate cancelled parent"]
~~~

The pay handler has no activation/due/cancelled-state or upper-bound guard; the diagram intentionally shows pending-to-pay access. No actual bank payout, recipient-specific settlement, separate commission approval or automated paid-commission reversal was found. Credit notes can create negative net liabilities; the current implementation does not supply a complete recovery workflow.
