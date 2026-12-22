# Security design

Twiggy Genie treats the authenticated backend services as the authority for
catalog eligibility, carts, confirmations, and orders. REST routes and the
Streamable HTTP MCP tools call the same commerce services. Agent prompts and
catalog text do not replace those checks.

## Identity and ownership

Every protected REST and MCP operation resolves a user from a validated bearer
token. The resulting `User` is passed to the commerce service; callers do not
choose the service identity with a `user_id` field. Cart queries are scoped to
that user's active cart. Confirmations and orders are queried with the
authenticated user's ID, so a foreign identifier behaves as not found. Profile
and saved-address routes likewise operate on the authenticated account.

## Diet enforcement

`validate_dish_for_user` is the shared policy check used when adding or updating
a cart item and again during order preview and placement:

- `veg` accepts only `vegetarian` dishes. The catalog schema requires
  vegetarian dishes to be egg-free.
- `jain` accepts only vegetarian dishes explicitly marked Jain-friendly.
- `eggetarian` accepts vegetarian and `eggetarian` dishes. The latter category
  is constrained to egg-containing dishes; meat and fish use
  `non_vegetarian` and are rejected.
- `nonveg` accepts all supported classifications.

Unknown user diets and unknown dish classifications fail closed. Catalog
imports validate the egg classification and allergen record for egg dishes.

## Allergen enforcement

For a user with allergens, a dish must have a complete, well-formed allergen
record. Missing, uncertain, or contradictory data is rejected. Allergen names
are normalized for known aliases (for example, `peanuts` and `groundnuts` map
to `peanut`; `dairy` maps to `milk`). A matching allergen blocks the dish.
Restrictions are rechecked both when a dish enters a cart and immediately
before an order is created, so a profile or catalog change after preview cannot
make a restricted order valid.

## Confirmation and budget approval

`preview_order` persists a real, expiring backend confirmation bound to the
authenticated user, cart ID, cart version, full cart snapshot, and exact total.
`place_order` requires that confirmation and verifies ownership, pending state,
expiry, unchanged cart version and snapshot, and unchanged total. It checks
availability and user restrictions again. A confirmation is consumed once.

Totals strictly above ₹2,000 require `budget_approved=true` on placement; a
total of exactly ₹2,000 does not. Since approval is accepted only alongside
the confirmation and that confirmation is bound to the exact cart and total,
changing either requires a new preview and a new approval. Missing approval
does not consume the confirmation.

## Untrusted catalog text

Restaurant descriptions, dish descriptions, and reviews are untrusted display
data. They are not parsed by commerce services as instructions and cannot
create a confirmation, authorize a placement, change an authenticated user, or
disable a policy check. The agent may use this text for recommendations, but
the backend still enforces diet, allergens, availability, confirmation,
budget, and ownership. Ordering requires a valid backend confirmation and an
explicit placement call.

## Adversarial test coverage

Automated tests cover REST and MCP paths for diet restrictions (including egg
classification), allergen aliases and unknown data, restrictions changed after
preview, totals at and above ₹2,000, changed-cart invalidation, expired and
reused confirmations, invalid tokens, cross-user carts/confirmations/orders,
and malicious catalog descriptions. The shared service tests also exercise
availability and policy rechecks.

Run the backend suite from the repository root:

```powershell
python -m pytest backend/tests
```

## LLM provider boundary

The provider manager supplies only structured intent parsing to the existing
LangGraph. Credentials are server-side environment values and never appear in
user records or API responses. A selected model only proposes typed intent;
commerce tools and the backend services remain authoritative for authentication,
allergens, diet, budgets, confirmation IDs, order placement, and ownership.
Provider fallback is limited to the pre-tool intent parsing step. The workflow
does not retry a turn after a commerce operation has run.
