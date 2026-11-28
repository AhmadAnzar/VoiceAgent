# 4. The dashboard is a static page of ES modules, with no build step

Status: accepted

## Context
The dashboard is one screen for one owner. A framework and bundler would add a toolchain, a
`node_modules`, and a deployment step to a product whose buyer wants to open a link.

## Decision
`dashboard/` is `index.html`, one stylesheet and plain ES modules in `js/`. It runs from any static
host (or `python -m http.server`). Modules are small and take their dependencies by import or
injection, so the pure ones are unit tested with Node's built-in test runner and no packages.

## Consequences
- Nothing to install or build; nothing to patch for supply-chain advisories.
- The page ships a strict Content Security Policy (no inline script or style) and renders server
  text only through `textContent`. A structure test fails the build if either is weakened.
- No components, state library or virtual DOM. Rendering is explicit and each card isolates its own
  errors. If the page grows past a few screens, this decision should be revisited.
- ES modules need http, so opening `index.html` from disk does not work. The README says so.

## Alternatives rejected
React or Svelte with a bundler: more tooling than the product has screens.
