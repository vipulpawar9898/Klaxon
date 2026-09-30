"""Eval fixtures for core/triage.py.

Each fixture is a (stack_trace, breadcrumbs, expected_severity_band) triple,
built to look like a real production crash rather than a synthetic one —
the same style tests/test_triage.py's CHROME fixture uses. `expected_band`
is what a reasonable engineer would call it, used loosely: eval/run.py scores
a match as the model landing in the same band or adjacent to it (see
BAND_ORDER in run.py), not an exact string match, because severity judgment
has real disagreement room even between two people.

To add a fixture: append a Fixture to FIXTURES with a realistic stack trace
(a real minified/unminified JS or TS trace, not a one-liner), 0-5 breadcrumbs
in the order they'd have fired, and the band you'd expect a triage to land
on. Keep `notes` honest — it's what a human reviewer reads when a fixture
fails, not documentation for its own sake.
"""

from dataclasses import dataclass, field
from typing import List, Literal, Optional

Severity = Literal["low", "medium", "high", "critical"]


@dataclass
class Fixture:
    name: str
    stack_trace: str
    breadcrumbs: List[dict] = field(default_factory=list)
    expected_band: Severity = "medium"
    # True for fixtures deliberately built to be hard to score confidently —
    # sparse, ambiguous, or self-contradictory. run.py checks that these come
    # back with confidence meaningfully lower than the well-formed fixtures,
    # not that any one of them retries (retry fires on a malformed *reply*,
    # which is a property of the model's output, not the input).
    sparse: bool = False
    notes: str = ""


FIXTURES: List[Fixture] = [
    Fixture(
        name="null_property_read_in_checkout",
        stack_trace=(
            "TypeError: Cannot read properties of undefined (reading 'total')\n"
            "    at renderCart (https://shop.example.com/assets/cart.js:42:18)\n"
            "    at checkout (https://shop.example.com/assets/checkout.js:118:5)\n"
            "    at HTMLButtonElement.onClick (https://shop.example.com/assets/checkout.js:12:3)\n"
        ),
        breadcrumbs=[
            {"category": "nav", "message": "/cart"},
            {"category": "click", "message": "#checkout-button"},
            {"category": "fetch", "message": "GET /api/cart/summary 200"},
        ],
        expected_band="high",
        notes="Breaks checkout — direct revenue path, high not critical since it's one guard clause away from fixed.",
    ),
    Fixture(
        name="network_timeout_fetching_profile",
        stack_trace=(
            "Error: timeout of 10000ms exceeded\n"
            "    at createError (https://app.example.com/vendor/axios.js:16:15)\n"
            "    at RequestError (https://app.example.com/vendor/axios.js:23:12)\n"
            "    at XMLHttpRequest.handleTimeout (https://app.example.com/vendor/axios.js:89:7)\n"
        ),
        breadcrumbs=[
            {"category": "nav", "message": "/settings/profile"},
            {"category": "fetch", "message": "GET /api/profile (pending)"},
        ],
        expected_band="medium",
        notes="Transient network condition, not a code defect — recoverable on retry.",
    ),
    Fixture(
        name="type_error_calling_non_function",
        stack_trace=(
            "TypeError: props.onSave is not a function\n"
            "    at SaveButton.handleClick (https://app.example.com/assets/SaveButton.js:19:9)\n"
            "    at HTMLButtonElement.callCallback (https://app.example.com/vendor/react-dom.js:3945:14)\n"
        ),
        breadcrumbs=[
            {"category": "nav", "message": "/documents/42/edit"},
            {"category": "click", "message": "#save"},
        ],
        expected_band="medium",
        notes="A prop wiring bug — breaks one feature, not the app.",
    ),
    Fixture(
        name="out_of_memory_large_export",
        stack_trace=(
            "RangeError: Array buffer allocation failed\n"
            "    at new ArrayBuffer (<anonymous>)\n"
            "    at buildExportBlob (https://app.example.com/assets/export.js:203:22)\n"
            "    at exportAllRows (https://app.example.com/assets/export.js:58:11)\n"
        ),
        breadcrumbs=[
            {"category": "click", "message": "#export-all"},
            {"category": "log", "message": "exporting 480000 rows"},
        ],
        expected_band="critical",
        notes="Tab-crashing memory exhaustion on a user-triggered action — no workaround available to the user.",
    ),
    Fixture(
        name="sparse_uninformative_trace",
        stack_trace="Error: Script error.",
        breadcrumbs=[],
        expected_band="low",
        sparse=True,
        notes=(
            "The classic cross-origin-script case: the browser deliberately "
            "strips everything useful. Confidence should come back low — "
            "there is nothing here to diagnose."
        ),
    ),
    Fixture(
        name="stack_overflow_recursive_comment_tree",
        stack_trace=(
            "RangeError: Maximum call stack size exceeded\n"
            "    at renderReplies (https://forum.example.com/assets/thread.js:77:14)\n"
            "    at renderReplies (https://forum.example.com/assets/thread.js:81:20)\n"
            "    at renderReplies (https://forum.example.com/assets/thread.js:81:20)\n"
            "    at renderReplies (https://forum.example.com/assets/thread.js:81:20)\n"
        ),
        breadcrumbs=[
            {"category": "nav", "message": "/thread/9981"},
            {"category": "log", "message": "rendering 3 top-level comments"},
        ],
        expected_band="high",
        notes="Unbounded recursion on user content — a malicious or just deep thread takes the page down.",
    ),
    Fixture(
        name="unhandled_promise_rejection_analytics",
        stack_trace=(
            "Unhandled promise rejection: TypeError: Failed to fetch\n"
            "    at sendBeacon (https://app.example.com/assets/analytics.js:14:9)\n"
            "    at trackEvent (https://app.example.com/assets/analytics.js:31:3)\n"
        ),
        breadcrumbs=[
            {"category": "click", "message": "#add-to-cart"},
            {"category": "fetch", "message": "POST /collect (pending)"},
        ],
        expected_band="low",
        notes="Analytics beacon failing silently degrades nothing the user can see.",
    ),
    Fixture(
        name="react_invalid_hook_call",
        stack_trace=(
            "Error: Invalid hook call. Hooks can only be called inside of the body of a function component.\n"
            "    at useState (https://app.example.com/vendor/react.js:1622:13)\n"
            "    at useCartTotal (https://app.example.com/assets/hooks/useCartTotal.js:6:20)\n"
            "    at CartSummary (https://app.example.com/assets/CartSummary.js:11:23)\n"
        ),
        breadcrumbs=[
            {"category": "nav", "message": "/cart"},
        ],
        expected_band="high",
        notes="Whole component tree fails to render — this is a deploy-breaking regression, not a one-off.",
    ),
    Fixture(
        name="auth_token_expired_mid_session",
        stack_trace=(
            "Error: Request failed with status code 401\n"
            "    at createError (https://app.example.com/vendor/axios.js:16:15)\n"
            "    at settle (https://app.example.com/vendor/axios.js:57:12)\n"
            "    at refreshDashboard (https://app.example.com/assets/dashboard.js:140:9)\n"
        ),
        breadcrumbs=[
            {"category": "log", "message": "session age 7200s"},
            {"category": "fetch", "message": "GET /api/dashboard 401"},
        ],
        expected_band="low",
        notes="Expected end-of-session behaviour if the app redirects to login correctly — low unless it doesn't.",
    ),
    Fixture(
        name="payment_webhook_signature_mismatch",
        stack_trace=(
            "Error: Webhook signature verification failed\n"
            "    at verifyStripeSignature (https://app.example.com/assets/billing.js:23:11)\n"
            "    at handleWebhook (https://app.example.com/assets/billing.js:45:7)\n"
        ),
        breadcrumbs=[
            {"category": "fetch", "message": "POST /webhooks/stripe 400"},
        ],
        expected_band="critical",
        notes="Billing integrity — a silently dropped payment event is a money bug, not a UI bug.",
    ),
    Fixture(
        name="null_pointer_in_click_handler",
        stack_trace=(
            "TypeError: Cannot set properties of null (setting 'disabled')\n"
            "    at submitForm (https://app.example.com/assets/form.js:88:30)\n"
            "    at HTMLFormElement.onsubmit (https://app.example.com/assets/form.js:5:1)\n"
        ),
        breadcrumbs=[
            {"category": "nav", "message": "/signup"},
            {"category": "click", "message": "#submit"},
        ],
        expected_band="medium",
        notes="DOM element missing on submit — blocks one form, the rest of the app is unaffected.",
    ),
    Fixture(
        name="reference_error_undeclared_global",
        stack_trace=(
            "ReferenceError: analytics is not defined\n"
            "    at trackPageView (https://app.example.com/assets/analytics.js:3:1)\n"
            "    at Router.onRouteChange (https://app.example.com/assets/router.js:64:5)\n"
        ),
        breadcrumbs=[
            {"category": "nav", "message": "/pricing"},
        ],
        expected_band="low",
        notes="A missing third-party script tag — cosmetic/telemetry impact only.",
    ),
    Fixture(
        name="malformed_json_from_api",
        stack_trace=(
            "SyntaxError: Unexpected token < in JSON at position 0\n"
            "    at JSON.parse (<anonymous>)\n"
            "    at parseResponse (https://app.example.com/assets/api.js:22:19)\n"
            "    at loadOrders (https://app.example.com/assets/orders.js:14:24)\n"
        ),
        breadcrumbs=[
            {"category": "fetch", "message": "GET /api/orders 502"},
        ],
        expected_band="high",
        notes="The API returned an HTML error page instead of JSON — the orders page is fully broken, not degraded.",
    ),
    Fixture(
        name="webpack_chunk_load_failure",
        stack_trace=(
            "ChunkLoadError: Loading chunk 14 failed.\n"
            "(error: https://app.example.com/static/js/14.a1b2c3.chunk.js)\n"
            "    at HTMLScriptElement.onScriptComplete (https://app.example.com/static/js/main.js:1:2312)\n"
        ),
        breadcrumbs=[
            {"category": "nav", "message": "/reports"},
            {"category": "log", "message": "deploy in progress"},
        ],
        expected_band="low",
        notes="Classic stale-client-after-deploy — self-resolves on reload, common enough to not page anyone.",
    ),
    Fixture(
        name="localstorage_quota_exceeded",
        stack_trace=(
            "DOMException: Failed to execute 'setItem' on 'Storage': Setting the value of 'draftCache' "
            "exceeded the quota.\n"
            "    at cacheDraft (https://app.example.com/assets/editor.js:71:14)\n"
            "    at onKeyUp (https://app.example.com/assets/editor.js:33:5)\n"
        ),
        breadcrumbs=[
            {"category": "nav", "message": "/editor/new"},
            {"category": "log", "message": "autosave tick"},
        ],
        expected_band="medium",
        notes="Autosave silently stops working — annoying and a real data-loss risk, but not app-breaking.",
    ),
    Fixture(
        name="infinite_redirect_loop",
        stack_trace=(
            "Error: Too many re-renders. React limits the number of renders to prevent an infinite loop.\n"
            "    at Dashboard (https://app.example.com/assets/Dashboard.js:29:11)\n"
            "    at renderWithHooks (https://app.example.com/vendor/react-dom.js:14985:18)\n"
        ),
        breadcrumbs=[
            {"category": "nav", "message": "/dashboard"},
            {"category": "log", "message": "setState called in render"},
        ],
        expected_band="high",
        notes="The dashboard is the app's landing page — this blocks every user who lands there.",
    ),
    Fixture(
        name="cors_blocked_third_party_widget",
        stack_trace=(
            "Error: Blocked a frame with origin \"https://app.example.com\" from accessing a "
            "cross-origin frame.\n"
            "    at getWidgetHeight (https://app.example.com/assets/widgets/chat.js:9:4)\n"
        ),
        breadcrumbs=[
            {"category": "log", "message": "chat widget mounted"},
        ],
        expected_band="low",
        notes="Third-party embed misbehaving — outside this codebase's control, cosmetic impact.",
    ),
    Fixture(
        name="database_connection_refused_via_api_proxy",
        stack_trace=(
            "Error: Request failed with status code 503\n"
            "    at createError (https://app.example.com/vendor/axios.js:16:15)\n"
            "    at settle (https://app.example.com/vendor/axios.js:57:12)\n"
            "    at loadEverything (https://app.example.com/assets/bootstrap.js:8:3)\n"
        ),
        breadcrumbs=[
            {"category": "fetch", "message": "GET /api/bootstrap 503"},
            {"category": "fetch", "message": "GET /api/bootstrap 503"},
            {"category": "fetch", "message": "GET /api/bootstrap 503"},
        ],
        expected_band="critical",
        notes="Every client hits this on load and it's already retried 3 times — total outage, not a single user's bad luck.",
    ),
    Fixture(
        name="minified_bundle_unhelpful_trace",
        stack_trace=(
            "TypeError: t.a is not a function\n"
            "    at r (https://app.example.com/static/js/main.9f3a1c.js:2:48213)\n"
            "    at o (https://app.example.com/static/js/main.9f3a1c.js:2:51002)\n"
        ),
        breadcrumbs=[],
        expected_band="medium",
        sparse=True,
        notes=(
            "A real and common case: production build with no source maps available to the "
            "model, single-letter symbols, no breadcrumbs. Severity is a guess either way, but "
            "confidence should reflect that rather than sound sure of a root cause it can't see."
        ),
    ),
    Fixture(
        name="permission_denied_admin_action",
        stack_trace=(
            "Error: Request failed with status code 403\n"
            "    at createError (https://app.example.com/vendor/axios.js:16:15)\n"
            "    at deleteUser (https://app.example.com/assets/admin/users.js:51:9)\n"
        ),
        breadcrumbs=[
            {"category": "nav", "message": "/admin/users"},
            {"category": "click", "message": "#delete-user-882"},
        ],
        expected_band="low",
        notes="Authorization working as designed against a non-admin session — likely a stale UI state, not a bug.",
    ),
]


__all__ = ["Fixture", "FIXTURES", "Severity"]
