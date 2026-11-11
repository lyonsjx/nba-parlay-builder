# Courtside responsive rules

Test 375×812 (iPhone 12 mini), 390×844, 430×932, 768×1024, 1280×800, 1440×900 and 1920×1080.

## Mobile
Design one-task-at-a-time, not stacked desktop columns. Show markets early. Respect safe-area insets and keyboard. Scroll horizontally only inside chips/tables, never the entire page. Avoid nested vertical scroll regions. Aim for 44×44px touch targets without bloating every row. Preserve scroll on live updates. Sheets must restore focus and navigation context.

## Desktop
Main workspace dominant; don't leave huge blank regions while tables are cramped. Collapse right slip at narrower widths. Use aligned columns and restrained panel sizing.

## Performance
Lazy-load charts, research and images; deduplicate requests; avoid global rerenders and expensive animation. Measure cold/warm load, navigation, market scrolling and slip open. Physical iPhone Safari is a separate verification step, never inferred from emulation.

## Accessibility
WCAG AA contrast where applicable, focus visibility, semantics, screen-reader labels, keyboard navigation, reduced motion and text zoom. Compact density must not compromise usability.
