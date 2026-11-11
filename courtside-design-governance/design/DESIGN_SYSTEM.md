# Courtside design system — proposed v1

These are initial tokens, not measured/approved final values. Verify contrast and refine centrally.

| Role | Value |
|---|---|
| Canvas | `#0B1016` |
| Surface | `#141C25` |
| Raised surface | `#1B2632` |
| Border | `#2B3946` |
| Primary text | `#E8EDF2` |
| Secondary text | `#A5B3C0` |
| Primary accent | `#36C48E` |
| Informational | `#78A9E8` |
| Warning | `#E7B66C` |
| Error | `#EF7880` |

Map to Material 3 semantic roles. Never sprinkle raw hex colours in feature CSS.

## Typography
One sans-serif family and consistent Material Symbols. Desktop body 13–14px; mobile body 14–16px; metadata 12–13px where legible. Use tabular numerals for odds, money, percentages, scores and clocks. Clear page/section/row hierarchy; no gratuitous huge headings.

## Geometry
4px spacing scale (4,8,12,16,24,32). Small/medium/large radii 6/10/14px. Desktop sidebar 200–224px; desktop slip 300–340px when space permits. Compact rows 40–48px with accessible hit areas. Prefer dividers to nested bordered cards. Reserve elevation for overlays.

## States and motion
Every control needs default, focus-visible, pressed, disabled with reason, loading, error and success where relevant. Subtle 120–220ms transitions, `prefers-reduced-motion`, no layout-thrashing animation. Never animate prices misleadingly.

## Charts
Purposeful, restrained, accessible labels and text/table equivalents. No decorative 3D, gradients or deceptive axes.
