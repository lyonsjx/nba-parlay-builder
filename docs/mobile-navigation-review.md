# Mobile navigation repair

The three primary destinations now divide the phone navigation bar equally.
The old five-column rule had greater specificity than the later three-column
override, leaving two blank columns. The repair changes the owning mobile rule
and removes the ineffective override.

The bar uses the shell's existing visible-viewport height and offset for its
position. This keeps it at the visible bottom when browser chrome or the keyboard
changes the viewport. Its height and reserved content padding include the bottom
safe area and border once. Resize and page-restoration events refresh the existing
viewport measurements. There is no second viewport controller or polling loop.
The underlying browser distinction is documented by
[MDN's VisualViewport reference](https://developer.mozilla.org/en-US/docs/Web/API/VisualViewport).

The user's task is to browse the odds and switch between Odds, My Slip and Results
without navigation obscuring the grid. Destinations, semantics, active indicator,
slip focus management and all betting selections remain unchanged. At 768px and
wider, the existing side rail still owns navigation. The bottom bar remains hidden
while the mobile slip is open. Content can scroll fully above the bar.

## Verification

The synthetic full-page browser fixture reproduces the five-column failure and
the failure to follow a reduced/offset visible viewport before the repair.
Run the focused navigation scenarios or the complete existing research journeys:

```sh
COURTSIDE_NAV_ONLY=1 node tests/connected-research.browser.cjs
node tests/connected-research.browser.cjs
node tools/frontend/build.cjs --check
PYTHONPATH=.:tests .venv/bin/python -B -m unittest test_connected_research_audit
```

Checks cover Chromium and WebKit, 320/375/390/430px widths, vertical scrolling,
viewport resize and scroll signals, restoration, touch hit targets, slip
open/focus/close and transition to the landscape side rail. Keyboard geometry is
injected through VisualViewport API signals; it is not a physical iPhone keyboard
test. Native iPhone browser-chrome animation and home-indicator inset behavior
still need a device smoke check. The ordinary headless viewport did not reproduce
the screenshot's exact floating position; the injected reduced viewport reproduced
the missing docking behavior. No claim is made about the precise iOS trigger.

The new narrow audit projects this repair back to the prior source identities.
Historical manifests remain byte-for-byte unchanged. Models, frozen cohorts,
providers, optimizer, accounting and settlement authorities remain unchanged.

## Operating boundary

Development and tests run on Black-Box with synthetic browser API responses and
isolated test directories; no model research is needed. Production was inspected
read-only and matched the PR29 release and PR27 backend. Scheduler owns its lease,
with no active work/error at the initial check. No deployment, database migration,
service restart or provider refresh is part of this implementation. Application
files changed: `web/md-layout.css`, `web/md-shell.js` and rebuilt
`web/startup-assets.json`; other changes are focused browser verification and
source-audit records. No policy deviation is required.
