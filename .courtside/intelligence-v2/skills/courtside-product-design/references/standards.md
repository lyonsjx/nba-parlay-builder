# Product design standard

## Human-centered interaction checks

Use Norman's interaction concepts to ask concrete questions: What makes an action discoverable? Does its visible cue match the effect? Does feedback explain what happened? Can the person form a useful mental model, especially when learning or recovering from failure? For example, an explicit “Compare” control reveals an action that a clickable-looking statistic may fail to communicate. See [Norman and Wadia on touch interaction](https://jnd.org/opportunities-and-challenges-for-touch-and-gesture-based-systems/).

Use constraints to prevent invalid choices while explaining why. Put a salary limit beside the selected roster total. When no feasible solution exists, explain the conflicting rules and offer a specific edit. Avoid making a disabled action the only indication that something is wrong.

## Hierarchy and density

Start with the decision and its supporting evidence. Choose one dominant action within a local task. Use secondary actions consistently. Avoid card grids that make every number equally important. A well-labeled table may support scanning better than many isolated cards. Use charts when patterns, uncertainty, or change matter; use explicit values when exact comparison matters.

Use semantic tokens for roles such as surface, text, outline, action, and status. Define typography by hierarchy and reading needs. Reuse spacing increments and content widths. Check dark and light themes when both are supported. Never use color as the only indication of status or comparative advantage.

## Adaptive composition

Material guidance bases major layout decisions on available window space and uses canonical arrangements such as list-detail and supporting panes. Android's size classes currently include compact, medium, expanded, large, and extra large; they classify the app window, and height can constrain a wide but short view. Treat these as platform guidance, then choose breakpoints appropriate to the actual web or native implementation. See [adaptive layout guidance](https://developer.android.com/codelabs/adaptive-material-guidance) and [window size classes](https://developer.android.com/develop/adaptive-apps/guides/use-window-size-classes).

For a web implementation, document actual CSS breakpoints and why content needs them. A native Android implementation should use the project's supported adaptive APIs. Desktop should make purposeful use of space for comparison and context. Mobile should prioritize the task, preserve context during navigation, and place frequent actions within practical reach.

## Component behavior contract

For each changed interactive component, define purpose; label; value and units; input method; available/disabled conditions; focus behavior; loading and error behavior; result; and persistence. A filter must state whether it applies immediately or requires submission. A sort control must reveal current direction. A comparison selection must expose removal and capacity limits.

For charts, supply a readable summary and accessible data alternative where appropriate. Label axes, units, time horizon, and sample. Do not imply a smooth measured trajectory from disconnected forecasts. For tables, use headers, sensible alignment, and clear sorting semantics. Restrict horizontal scrolling to content that needs it, with context preserved.

## Accessibility and verification

Target WCAG 2.2 AA for applicable web work. Consult the package quality gates for numerical contrast, reflow, and target-size checks; inspect the [normative WCAG criteria](https://www.w3.org/TR/WCAG22/) for exceptions and full requirements. Native apps need equivalent platform accessibility semantics and input support. A spot check or automated scan cannot establish full conformance.

Test long content, 200% text growth, narrow windows, reduced motion when animation is present, visible focus, error announcements, and focus restoration. A dialog should have a clear name, managed focus, a supported dismissal path, and a return destination. A data refresh should not unexpectedly move focus or erase selection.

Use task observations to validate risky choices. Record who was observed, what task they attempted, where they hesitated, and what changed. Do not invent usability research or treat a personal aesthetic preference as a user finding.
