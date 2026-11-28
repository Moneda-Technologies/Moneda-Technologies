# Moneda UI/UX assessment and unified design proposal

28 November 2026. Read [evidence definitions](moneda-system-overview.md#reading-guide-and-evidence-limits) first. Findings below are **C** unless explicitly marked. No authenticated visual walkthrough or screenshot comparison was performed. The ten-page ranking is a source-based redesign priority, not an observed pixel-quality score. All static routes and dynamic page families are inventoried in the overview appendix.

## Existing strengths and product-level problems

There is already a coherent foundation: Inter/system fonts, black/red/yellow branding, spacing/type tokens, shared scaffold, status badges, skeleton/empty states, native dialogs, visible focus, a skip link and responsive shell. Reuse it. `components/modal.ts` supplies labelled dialogs, keyboard wrapping and opener focus restoration; `toast.ts` supplies a polite live region. These are assets to extend, not missing features.

The consistency problem lies in adoption and composition. `styles/pages.css` contains many later overrides, literal sizes/colors and independently chosen breakpoints. Administrative/financial pages build long HTML templates and nested table/modal structures. Native confirm/prompt is mixed with app dialogs. Route aliases and repeated customer/issuer terminology increase cognitive load. Some factories remain exported but are not directly routed; confirm callers/telemetry before removal.

Specific source findings:

- `styles/base.css`: primary button white text on `#e13732` has approximately **4.38:1** contrast by WCAG luminance math, below 4.5:1 for normal text. Verify rendered weights/states; use darker action red. Brand red may remain decorative.
- `styles/layout.css`: full-width pages (`max-width:none`), 148px minimum headers and 40px-scale titles can consume working space. Side navigation supports 248px and collapsed 84px modes; test flyouts and focus at zoom/mobile.
- `styles/pages.css`: MPack matrix explicitly needs 1120px minimum table width; no credible mobile acceptance can be claimed from media queries alone.
- `pages/management.ts`, `customers.ts`, `orders.ts`, `access-management.ts`, `finance.ts`: destructive reasons and confirmations often use browser prompts. Preserve typed `DELETE`, scope summaries and server-side controls while standardizing presentation.
- `pages/crm.ts`: eight filters and four visible Kanban columns need a smaller-screen list alternative; filters reload on change. Verify stage visibility: rendering `stages.slice(0,4)` must not strand later-stage results.
- `pages/dashboard.ts`: metrics and FX share `Promise.all`; a missing FX result can replace useful dashboard content with one error panel.
- `components/toast.ts`: all toasts disappear after 4.5s, including errors. Persistent inline field/operation errors are needed for failed saves.
- No `prefers-reduced-motion` rule found in the stylesheet search; spinner/skeleton/hover transitions need a reduced-motion policy.

## Ten priority pages

| Rank | Screen / exact source | What should change and why | Acceptance |
|---|---|---|---|
| 1 | Price Lists / MPack matrix, `pages/pricing-management.ts`, `styles/pages.css` | Preserve account→category→manufacturer hierarchy; use sticky machine/size headers, grouped thickness columns, pending-price badges, dirty-cell count and scoped save summary. On mobile show one selected machine/thickness editor | No body overflow at 390px; keyboard can edit/save a cell; changed and unavailable values are distinct; current sheet/box precision unchanged |
| 2 | Incentive rules/configurator, `incentive-configurator.ts`, `pages/finance.ts` | Separate rule scope, default/max rate, override and recipient allocation. Add readable precedence explanation and preview before save | User can explain effective creator/manager/customer rate from screen; historical payouts never recomputed |
| 3 | User administration, `pages/management.ts` | Replace long mixed-purpose editor with Account, Relationships, Access and Incentives sections; keep permanent deletion in a separate danger zone with typed confirmation | One clear primary save action; names/roles/assignments readable at 768px; prohibited role updates fail via API |
| 4 | Payments/Banking, `pages/finance.ts` | Separate receipt status from invoice status, combine repeated filters, align currency totals, put proof/review into a consistent side panel | Pending receipt cannot look paid; outstanding/credit reconcile to confirmed records; accessible proof control |
| 5 | Product calculator, `pages/catalog.ts` | Progressive disclosure by product family; persist machine/dimension context; separate required inputs, pricing availability and computed totals; sticky summary at desktop | Labels include units; pending/on-request states explain next action; no hidden required field on mobile |
| 6 | Customer editor/detail, `pages/customers.ts` | Organize Identity, Addresses, Commercial, Assignment and Assets; distinguish current original, thumbnail and WorkDrive status | Logo/card missing bytes show recovery state; billing/shipping defaults explicit; asset controls labelled and keyboard usable |
| 7 | Working order/final confirmation detail, `pages/orders.ts` | Persistent lifecycle strip, one next eligible action, separate payment/material/document states; show locked history clearly | Advance vs non-Advance gate explained; final records visibly immutable; retry-email not mistaken for re-finalization |
| 8 | Quotation preparation/detail/preview, `pages/quotations.ts` | Unified stepper for cart→terms→preview→save/send; clearly distinguish display FX and final converted quotation; recover from blocked popup | EUR source and saved FX/date visible; exact PDF matches saved version; closing preview does not lose form state |
| 9 | Login Devices, `pages/access-management.ts`, management device modal | Consolidate duplicated device presentations; separate approval/trust, online presence and reported location; use consistent reason dialogs | Revoked does not appear merely offline; GPS/IP unavailable is explicit; role exceptions explained without weakening backend |
| 10 | CRM pipeline, `pages/crm.ts` | Collapsible advanced filters, owner/customer scope label, list/board toggle, readable next follow-up; include all applicable stages | Filter state survives navigation; list works on phone; totals cover full authorized filtered dataset |

## Page-by-page and workflow coverage

All rows include loading, empty, error and permission-denied states as future browser checks; an existing skeleton/error implementation is not assumed absent.

| Page family / aliases | Source | Assessment and proposed improvement |
|---|---|---|
| Login; `/`, `/home` authentication entry | `login.ts`, `components/auth-layout.ts`, main | Keep password/OTP distinction and explicit GPS consent. Explain why location is required, denied/unavailable/inaccurate outcomes, and next action without falsely claiming browser permission is permanently denied |
| Signup, forgot/reset password | `auth.ts` | Standardize step indicator and resend countdown; show domain/password rules before submit; preserve existing Superadmin-only reset policy, document staff recovery escalation |
| Device pending/denied/revoked | `device-pending.ts` | Current automatic polling and contextual messages are useful. Add last checked/retry feedback and robust disposal; do not imply location attests physical presence |
| Dashboard | `dashboard.ts` | Prioritize awaiting confirmations/follow-ups over decorative charts; show partial-data states per panel, currency basis and scope; give chart a text summary |
| Select customer; company-selection; calculator entry | `company-selection.ts` | Use customer terminology consistently; searchable list and selected-customer summary; preserve current separate-cart warning; measure time to find a customer |
| Products, catalog, blankets, MPacks, chemicals | `catalog.ts` | Family-specific forms within one shared layout; explicit unit/precision/help conventions; retain current empty catalogue/retry states; distinguish working-order edit context from new quote |
| Cart | `quotations.ts` | Dense but readable financial line table; per-line edit/remove and totals; clear empty cart vs wrong customer; mobile summary before line cards |
| Quotation creation aliases | `quotations.ts` | Keep terms, shipping, validity, transport and conversion in ordered sections; inline validation and one continue action |
| Quotation preview | `quotations.ts`, `components/pdf-viewer.ts` | Clear preview/saved version label; accessible download/print controls and popup-block recovery; same render authority as email |
| Quotations list | `quotations.ts` | Share table toolbar/pagination/status semantics; preserve filters in URL and context in back links; show archived status explicitly |
| Quotation detail/history/edit | `quotations.ts`, `document-editor.ts` | Current document owner/customer must override unrelated active workspace context; readable revision diff with reason/time/actor; distinguish restore from edit |
| Working orders list/detail/edit | `orders.ts`, `document-editor.ts`, catalog | One workflow action per eligible state; avoid quantity editing via prompt; show conflicts/stale changes without overwriting someone else's work |
| Final confirmations list/detail/edit URL | `orders.ts`, editor | Same table vocabulary; lock banner and source-order link; direct edit URL must explain immutable restriction |
| Banking, payments | `finance.ts` | Shared receipt/review workspace; separate business concepts and simplify duplicated navigation labels without deleting legacy URL support |
| Incentive overview/rules/user/payout aliases | `finance.ts`, configurator | Actual URL state controls content; overview, rule editing and payouts should have clear titles and scopes rather than ambiguous identical destinations |
| Customer incentive | `finance.ts` | Distinguish customer benefit from internal commission; visibility setting must be enforced in data projection; show historical basis |
| Credit notes | `finance.ts` | Explain immutable adjustment and remaining eligible amount before confirmation; show affected incentive adjustment separately |
| Customer credits | `finance.ts` | Define balance provenance and reversal eligibility; do not imply a payout facility unless implemented; check source factory mapping |
| CRM | `crm.ts` | Priority item above; global copy must reflect actual actor scope |
| Reminders | `crm.ts` | Human-readable related customer/lead instead of raw ID; readable due date/timezone and recurrence; action pending/complete feedback |
| Reports home and six details | `reports.ts` | Consistent date/scope controls and source currency; reconcile on-screen totals/export; text alternative for chart and honest completeness indicator |
| Customer directory `/companies` | `management.ts` | Treat as alias/redirect candidate after compatibility review; avoid a second confusing customer management concept |
| Users | `management.ts` | Priority item above; invitation, password management and account deletion are different intents |
| Roles/permissions | `access-management.ts` | Existing permission search/bulk controls useful; summarize sensitive capabilities and affected users before saving; protected system roles labelled |
| Customer assignments | `access-management.ts` | Make Manager→User and User→Customer relationships explicit; creator-required assignments cannot silently disappear |
| Activity | `access-management.ts` | Structured filterable chronology with actor, entity, action and reason; no arbitrary JSON/PII by default; timezone/retention visible |
| Login devices | `access-management.ts` | Priority item above; retain access to denial/reinstatement history |
| Admin, price lists | `management.ts` delegates pricing page | Distinguish official document sharing from commercial matrix editing; validate before commit and present import summary/errors |
| Settings root/currencies | `management.ts` | One real save owner per section; clarify EUR source versus reference currencies, brand settings and persisted server policy |
| Settings communication | `management.ts` | Keep Connection/Test separate from explicitly requested Send Test Email; show authenticated account, permitted sender aliases and CC/BCC policy without token values |
| Settings WorkDrive | `management.ts` | Display local availability and remote verification separately; retry individual failed objects before bulk resync |
| Settings security | `management.ts` | Explain device policy, consent and watermark limitations; watermark is deterrence, not screenshot prevention |
| Profile | `management.ts` | Consistent personal/photo/signature/email-change sections; clear pending verification and locally missing asset recovery |
| My bank details | `management.ts` | Mask sensitive values when possible, labelled edit, review summary and minimal authorized visibility |
| Account price lists | `account-price-lists.ts` | Unified document cards/list, version/date/download/send status, empty/missing-document feedback |
| Unknown route / workspace failure | `router.ts`, `main.ts` | Existing 404/bootstrap retry are useful; route failure should retain breadcrumbs/retry and avoid ambiguous customer-context redirects |
| Shared shell/notification/search | `layouts/shell.ts`, viewport menus | Keep consistent active nav, keyboard shortcuts, mobile scrim and flyouts; dispose timers/listeners; announce unread and search result state |

## Unified design system proposal

Incrementally formalize `tokens.css`, `base.css`, `layout.css` and shared components. Do not independently reskin each page. Recommendation IDs **C1–C4** in the roadmap cover this entire proposal.

| Standard | Proposed contract |
|---|---|
| Colors | Preserve charcoal `#151515`, brand red `#e13732`, yellow `#f2c500`. Use action red `#c4312d` for normal-size white button text; surfaces `#ffffff`, canvas `#f3f4f2`, text `#171817`, muted `#62665f`, border `#cccec8`. Success `#157a52`, warning `#9a6700`, info `#335f8b`; pair with text/icon, never color alone |
| Typography | Existing Inter/system stack; avoid adding a mandatory remote font. 13px metadata, 14px compact labels/table, 16px body/input, 18/20px section, 24/32px page title. Body line-height 1.5; headings 1.2; tabular numerals for currency |
| Spacing | 4px base: 4, 8, 12, 16, 20, 24, 32, 40, 48. Default panel 24px desktop/16px mobile; page gutter 32/24/16 by breakpoint |
| Radius | 6px small controls, 8px inputs/buttons, 12px panels/dialogs, pill only for badges; migrate current 7/11px tokens gradually |
| Shadows | Existing small panel shadow; medium for floating surfaces only; no stacked shadows on every nested card |
| Buttons | Primary (one per task area), secondary, quiet, danger; default 44–46px height, compact 36px desktop where appropriate, touch actions at least 44px. Explicit pending/disabled state; no action text hidden without accessible name |
| Forms | Visible labels; units in label/suffix; required/optional convention; hint and error linked via `aria-describedby`; invalid field via `aria-invalid`; error summary after submit. Two columns on desktop, one below 768px. Group by business meaning; preserve values on failure |
| Tables | Shared toolbar + filter summary + pagination; right-aligned tabular amounts, explicit currency, 44–48px comfortable rows; accessible header scope/caption/sort state; overflow inside labelled region. Sticky headers only with tested scroll container; mobile cards or field-focused editor for complex matrices |
| Modals | Reuse native dialog; normal 560px/wide 960px max, viewport padding 16px, max height 90dvh. Label/description, initial focus, Escape/backdrop policy, opener return, sticky action footer for long forms; dirty forms require discard confirmation |
| Navigation | One manifest for routes, title, permissions, customer-context requirement and nav group. Sales, Finance, Management and Account groups; show active customer in workspace header. Preserve legacy aliases until proven safe to retire |
| Responsive | Small <640px, medium 640–767px, tablet 768–1023px, desktop ≥1024px, wide ≥1440px. Overlay sidebar below 1024px, content max 1440px for ordinary pages; deliberate full-width matrix exception. Validate 390/768/1024/1440 and 200% zoom |
| Feedback | Skeleton for initial load; nonblocking refresh indicator; actionable empty and filtered-empty states; persistent operation errors with retry; toast for secondary success. Destructive actions name entity/scope/consequences and require reason where policy demands |
| Accessibility | AA contrast targets, visible keyboard focus, landmark/heading structure, text chart summaries, reduced motion, labelled icon controls, no color-only status, announce results/errors; screen-reader and keyboard workflow checks |

Contrast computation is static: `(Llighter+0.05)/(Ldarker+0.05)` using sRGB linearization. Browser rendering, actual backgrounds, hover/focus colors and disabled-state readability still need verification.

## Workflow effort and validation plan

Source-derived navigation path for a new quote: customer selection → product family → configure/add → cart → preparation → preview → save/send. This is a path map, not measured click counts: line count and family options change the number of actions. Measure with three representative scenarios (single blanket, multi-family quote, repeat-customer working-order edit). Record clicks, elapsed time, field errors and backtracking before changing flows; proposed target is a 25% reduction in median repeated-task time without skipping approval or calculation checks.

Browser acceptance must cover all page families above with Superadmin/Admin/manager/user synthetic accounts, empty and populated datasets, pending/revoked devices, permission-denied URLs, narrow/large viewports, keyboard and 200% zoom. Do this against an isolated test database with real provider sends disabled. Attach screenshots/issues to each page row before declaring the visual audit validated.
