---
version: alpha
name: Industrial Orange
description: A bold, high-contrast, sustainability-forward brand system with bright industrial accents and spacious editorial layouts.
colors:
  primary: "#ff681a"
  secondary: "#ffa500"
  tertiary: "#c4d600"
  neutral: "#304e64"
  surface: "#ffffff"
  on-surface: "#ffffff"
  error: "#d64545"
  primary-10: "#fff0e8"
  primary-60: "#ff8a4a"
  primary-70: "#ff7a33"
  primary-90: "#d94f11"
  neutral-20: "#d6dce2"
  neutral-40: "#8ea2b3"
  neutral-80: "#4b6172"
typography:
  headline-display:
    fontFamily: Campton
    fontSize: 56px
    fontWeight: 700
    lineHeight: 67px
    letterSpacing: 0px
  headline-lg:
    fontFamily: Campton
    fontSize: 41px
    fontWeight: 700
    lineHeight: 66.732px
    letterSpacing: 0px
  headline-md:
    fontFamily: Campton
    fontSize: 30px
    fontWeight: 700
    lineHeight: 36px
    letterSpacing: 0px
  headline-sm:
    fontFamily: ui-sans-serif
    fontSize: 22px
    fontWeight: 600
    lineHeight: 26px
    letterSpacing: 0px
  body-lg:
    fontFamily: Campton
    fontSize: 16px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0px
  body-md:
    fontFamily: Campton
    fontSize: 15.936px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0px
  body-sm:
    fontFamily: ui-sans-serif
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  label-lg:
    fontFamily: Poppins
    fontSize: 14px
    fontWeight: 500
    lineHeight: 20px
    letterSpacing: 0px
  label-md:
    fontFamily: Poppins
    fontSize: 13.944px
    fontWeight: 500
    lineHeight: 20px
    letterSpacing: 0px
  label-sm:
    fontFamily: ui-sans-serif
    fontSize: 13.944px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  overline:
    fontFamily: ui-sans-serif
    fontSize: 12px
    fontWeight: 600
    lineHeight: 16px
    letterSpacing: 0.06em
rounded:
  none: 0px
  sm: 4px
  md: 8px
  lg: 20px
  xl: 28px
  full: 9999px
spacing:
  xs: 8px
  sm: 20px
  md: 32px
  lg: 40px
  xl: 84px
components:
  button-primary:
    backgroundColor: "{colors.secondary}"
    textColor: "{colors.primary}"
    typography: "{typography.label-md}"
    rounded: "{rounded.full}"
    padding: "28px 35px"
    height: "71px"
    width: "213px"
  button-secondary:
    backgroundColor: "{colors.tertiary}"
    textColor: "{colors.neutral}"
    typography: "{typography.label-md}"
    rounded: "{rounded.full}"
    padding: "28px 35px"
    height: "71px"
    width: "213px"
  button-link:
    backgroundColor: "transparent"
    textColor: "{colors.on-surface}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.none}"
    padding: "0px"
  card:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-surface}"
    rounded: "{rounded.sm}"
    padding: "16px"
  input:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.neutral}"
    typography: "{typography.body-sm}"
    rounded: "{rounded.md}"
    padding: "16px"
---

# Industrial Orange

## Overview
This design system feels bold, optimistic, and industrial, with a strong sustainability and progress narrative. The visual language balances a clean corporate structure with energetic orange and yellow accents, making it feel assertive rather than playful. Content is presented in large, confident blocks with generous spacing, creating an editorial and high-impact experience for a broad public audience.

## Colors
- **Primary (#ff681a):** A vivid traffic-cone orange used as the dominant brand field, especially for hero backgrounds and energetic CTA surfaces.
- **Secondary (#ffa500):** A warm golden orange used as a companion accent in the logo, buttons, and spotlight details to add brightness and motion.
- **Tertiary (#c4d600):** A lime-green sustainability accent that signals environmental themes and contrast against the warm palette.
- **Neutral (#304e64):** A deep slate-blue used for strong text and structural contrast, giving the brand a more corporate and grounded tone.
- **Surface (#ffffff):** Clean white used for the header, icon treatments, and breathable negative space.
- **On-surface (#ffffff):** White text used on saturated orange surfaces for maximum legibility and visual punch.
- **Neutral scale (#d6dce2, #8ea2b3, #4b6172):** Cooler supporting tones for muted navigation, borders, and secondary UI hierarchy.
- **Primary scale (#fff0e8, #ff8a4a, #ff7a33, #d94f11):** Useful tints and shades for hover, active, and soft background treatments while preserving brand warmth.

## Typography
The system uses Campton for most editorial and brand-forward text, paired with a sans-serif system stack for utility and fallback needs. Headlines are heavy and geometric, with `headline-display`, `headline-lg`, and `headline-md` carrying the main visual voice through strong 700 weights and tight, clean spacing. Body text is restrained and readable, using `body-md` and `body-lg` at roughly 16px with a 24px line height for comfortable scanning.

Navigation and action labels lean on Poppins for a crisp, modern UI feel, while small utility text can fall back to the system sans stack. Letter spacing is mostly neutral and compact; there is no visible uppercase tracking system, so keep labels sentence-case unless a specific component requires otherwise. Emphasis should come from weight and size rather than decoration.

## Layout & Spacing
The layout is expansive and full-bleed, with large hero regions and wide image panels creating a panoramic feel. Spacing follows a clear rhythm based on 8px, 20px, 32px, 40px, and 84px increments, which supports both dense navigation clusters and open editorial sections. Cards and content tiles use generous internal padding and rounded corners, but the overall page structure remains mostly rectangular and grid-driven.

Horizontal navigation is centered and airy, while the hero uses a split composition that combines image and color block at large scale. Section spacing should remain generous; avoid crowding content into tight columns unless the purpose is clearly functional.

## Elevation & Depth
The design is intentionally flat. Depth is created through color contrast, overlapping imagery, and layered blocks rather than drop shadows or soft elevation. Borders are minimal and subtle, so hierarchy comes from saturation, scale, and image placement instead of shadow-based separation.

Use tonal contrast to distinguish interactive areas, especially on the hero and cards. The absence of shadow keeps the interface feeling clean, modern, and fast-moving.

## Shapes
The shape language is soft but controlled. Most interactive elements use rounded pill forms, while cards and content panels use modest radii such as 8px on structural surfaces and a fuller radius on buttons. The result is approachable without becoming playful.

Avoid aggressive angular corners on key touch targets. Rounded buttons and gently curved tiles should remain the dominant pattern.

## Components
Buttons are prominent and pill-shaped. Use `button-primary` for the main CTA treatment: bright orange-gold fill, dark slate text, generous padding, and a large touch target. `button-secondary` follows the same size and radius but swaps to the lime accent for alternate emphasis. `button-link` is minimal, transparent, and underlined for inline or secondary navigation actions.

Cards should feel like bold content modules, with either orange or image-led surfaces, subtle structure, and `rounded.sm` corners. Keep card padding comfortable and let imagery dominate when present. When a card contains dense text, preserve strong contrast and avoid shadows; the surface color itself should do the work.

Inputs should be clean and understated, with light surfaces, readable body text, and moderate padding. Use clear focus states that rely on color and border contrast rather than glow or shadow. If checkboxes, radios, chips, or tooltips are introduced, keep them compact, high-contrast, and visually aligned with the same neutral-blue and orange system.

Navigation items should remain lightweight and legible, with small caret indicators and restrained emphasis. Icon buttons should be simple outline forms, relying on stroke color and spacing rather than filled backgrounds.

## Do's and Don'ts
- Do use bold orange and yellow accents to reinforce the brand’s energetic, optimistic tone.
- Do keep typography large, weighty, and highly legible, especially in hero and section headlines.
- Do preserve generous whitespace and large image crops to maintain the editorial, full-bleed feel.
- Do prefer flat layering and strong color contrast over shadows or heavy depth effects.
- Don't overuse decorative gradients, blur, or glassmorphism; the system is cleaner and more direct.
- Don't make buttons small or square; primary actions should stay pill-shaped and prominent.
- Don't introduce soft pastel palettes that dilute the industrial energy of the brand.
- Don't crowd navigation or cards with excessive borders, dividers, or dense microcopy.

## Dark Mode (Industrial Orange Dark)
The system supports an optional dark theme (`:root[data-theme="dark"]`) preserving the industrial orange, amber, and lime accents over a deep slate-navy surface derived from `{colors.neutral}`:

- **Surface (`#0d151c`)**: Primary dark canvas replacing `{colors.surface}`.
- **Surface Subtle (`#13202b`)**: Secondary flat panels, table rows, and code blocks.
- **Neutral Text (`#f1f5f8`) & Muted (`#b3c2cf`)**: High-contrast light slate typography replacing `{colors.neutral}` / `{colors.neutral-80}`.
- **Borders (`#243847`)**: Subtle structural dividers replacing `{colors.neutral-20}`.
- **Primary Tint (`#2a1911`)**: Deep warm orange highlight for elevated cards and hover states.
- **Tertiary Contrast**: Lime buttons/pills (`#c4d600`) keep dark slate text (`#0d151c`) to preserve readability.
- **Error (`#ff6b6b`) on (`#2e1518`)**: Accessible error states on dark surfaces.
- **Hero Surface**: Remains vivid `#ff681a` (`{colors.primary}`) with `#ffffff` / `#fff0e8` text in both light and dark modes.