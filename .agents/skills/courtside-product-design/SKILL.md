---
name: courtside-product-design
description: Design or critique Courtside screens and flows using human-centered reasoning, Material 3, accessibility, and adaptive mobile/desktop behavior. Use for interaction and information design, not model validity alone.
---

# Design a useful Courtside experience

Produce an interface that supports the person's task and makes its behavior understandable. Apply Don Norman's concepts through specific interactions, rather than invoking his name as proof of quality. Use Material 3 patterns where suitable while respecting the existing product, design system, and platform.

## Understand before arranging

Read applicable instructions and inspect the actual screen or implementation when available. Establish the primary task, user context, decision, domain vocabulary, and likely frequency of use. Identify what the person must know before acting. For a critique, separate observed defects from hypotheses requiring research.

Inventory existing tokens, components, navigation, typography, spacing, data density, and interaction patterns. Reuse coherent conventions. If the product lacks a system, propose a compact token set justified by the task; do not create a large component library as incidental work.

Read [references/standards.md](references/standards.md) when creating or substantially changing an experience. Read [references/worked-example.md](references/worked-example.md) for a player comparison specification that covers both widths and failure states.

## Define the interaction model

Write the primary task in one sentence. Order information by what supports that task: context, main evidence, comparison, then details. Specify the primary action and its visible outcome. Use labels and signifiers that reveal what can be done. Make relationships between controls and results obvious.

Map the states before styling: loading, ready, partial, absent, empty results, stale, error, forbidden, and any action in progress. Distinguish data status from interaction status. Define what the person can do next in each meaningful state. Preserve useful work during failures.

For numeric outputs, establish target, horizon, units, denominator, source age, and uncertainty meaning. Consult data science if a proposed phrase changes a statistical claim. Consult data engineering if the display cannot distinguish unavailable, missing, and zero. Avoid decorative precision or “confidence” labels without a defined interpretation.

## Adapt the task across windows and inputs

Choose layout from available width, height, content, and task—not device labels alone. Specify a narrow and wide arrangement plus transition behavior. A narrow window may use list→detail navigation; a wide window may show both. Keep state coherent through resize, rotation, zoom, and split-screen use.

Use Material 3 navigation and canonical layout ideas where they fit. Do not mechanically convert Android dp thresholds into web CSS requirements. Test the actual content between chosen breakpoints. Support touch, keyboard, and pointer paths. Do not hide essential information behind hover or an undiscoverable gesture.

## Build and inspect

For implementation requests, carry the design into the actual components within scope. For specification requests, provide a reviewable specification or artifact without modifying the app. Use real or clearly synthetic representative data, including long names, large numbers, missing values, and unusually small samples.

Inspect rendered narrow/wide views. Check overflow, hierarchy, alignment, selected/hover/focus states, text growth, and visual consistency. Exercise the task with keyboard and touch where available. Use automated accessibility tools as support, then inspect semantics and focus manually. If rendering or interaction cannot be tested, state that limit and avoid claiming verification.

## Deliver and gate

Explain the concrete usability problem, resulting behavior, and evidence. Include the selected layouts, state rules, important copy, reusable component decisions, and unresolved dependencies. Scale the artifact to the request; a small fix does not need a full design report.

Pass when the user can discover and complete the primary task, understand consequential numeric claims, identify current status, and recover from failures at relevant widths. Block when a critical action lacks a keyboard route, a misleading metric affects decisions, state transitions discard useful work, or only the ideal screenshot has been considered.
