# Desktop design and first launch

A fresh standalone launch currently shows a catalog banner and leaves client readiness and app-menu discovery to the user. It should open guided setup, register an absent launcher and show which features can be configured for each client.

All items target `feat/desktop-setup` from `f2ec57c`. The original desktop and panel share SkillContent. Keep the host theme and plugin identity on Omarchy and use portable assets in the standalone window.

## Delivery checklist

1. [x] Parent and planning council. Inspect both hosts, catalog state, discovery, activation and saved profiles. The banner only previews initialization or migration. The baseline desktop loads five sample skills at 1120×760 and 760×640 in light and dark.
2. [x] Astra. Replace the packaged SVG with an original skill-sharing glyph matching the Music, Calendar and Keybinds icon family. Check Qt renders it at launcher sizes.
3. [x] Opus. On successful first standalone startup ensure an application entry in the user XDG applications directory when absent. Reuse the packaged desktop identity, honor installed entries and existing user choices, support checkout and installed paths including spaces, show the right icon and group the window. Publish atomically, handle concurrent starts, absent or unwritable destinations and malformed paths. Report actionable failures without blocking startup. Demo and panel skip registration. Verify in temporary XDG roots including a real menu launch offscreen.
4. [x] Opus. Match Waybar, Music, Calendar and Keybinds across the window, views and dialogs. Use their dark surface, blue accent, muted text, thin frame, 10px outer and 6px control radii, 16px insets, 32/34px controls, selection stripe and JetBrainsMono Nerd Font with monospace fallback. Preserve light mode, live portal and toolkit preference, responsive keyboard and pointer states, and injected panel styling. Keep skill results prominent and reduce repetitive instructions.
5. [x] Opus. Offer Setup on the first successful fresh inventory, also accessible later. Derive progress from inventory. Allow browsing, deferring, returning, rechecking and finishing. Avoid forced re-entry on refresh. Preserve existing v2, legacy migration, recovery priority, old backend, failed scans, demo isolation, scope and selection guards. Never silently create a catalog or change settings.
6. [ ] Opus. Guide scope and optional sources, exact setup preview and approval, discovered clients and missing tools, skill creation or linking, Library activation and version inspection, saved profile inspection and fresh-session verification. Show actionable per-feature limits and next steps including shared roots, manual/account clients, Node, setup-skills, pi-utils and shared policy conflicts. Use existing inventory and qualification owners. Keep expensive checks explicit, give manual install guidance and recheck. Preserve existing preview tokens, cancellation, refresh, interrupted operation recovery and refusal of unsupported combinations. Keep version qualification intact. Detection alone cannot establish active loading.
7. [x] Opus. Add regression tests for the above launch modes, paths and permissions, live themes and real setup journeys. Update usage and side-effect documentation.
8. [ ] Parent. Verify focused checks, isolated GUI journeys, renders at both sizes and themes, fractional scale, independent visual and edge-case review, full suite, compilation, QML lint, source and wheel packaging. Record unavailable host checks and review dispositions.
9. [ ] Parent. Review integrated changes with Sol and Neon, verify accepted fixes, archive on verification, push and open a PR to main. Have Astra review the final PR with a second provider, track required checks and report readiness. Leave the branch open.

## Decisions

The user chose guided manual installs, rechecks and explicit configuration previews. No package management, trust changes, automatic version probes, widening client support or live configuration edits during tests. The user requested automatic first-start desktop registration and approved Check source release on this branch and PR including retries.

## Problems

The first review candidate is `beb7a32`. Qt rendered the SVG at 16, 32, 64 and 128 px. In an isolated home, both the checkout and a GIO launch via the generated menu entry opened Setup with the correct icon and desktop ID. The menu entry passed desktop-file-validate. The pinned Omarchy validator and shared and wrapper QML lint passed. The GUI sample journey exercised catalog review, target selection, registration and Library readback. The 24 paired screenshots cover six states, two themes and two window sizes.

- The installed client versions exceed several verified release contracts. Tests use isolated Pi 1.8.0, setup-skills 0.3.1 and pi-utils 0.3.3. Setup must distinguish version inspection from confirmed support.
- A missing managed link still produced five completed steps. Reproduced with an isolated Claude Code destination and a recheck. Correct the client status and count only usable assignments.
- Keyboard focus stayed on invisible controls after cancelling an import and after opening New skill. Restore visible focus in the destination.
- Scanning the catalog twice on older installations predates this feature. Keep existing inventory semantics and avoid adding another scan.

## Verification after the first fixes

At `aec13cb`, removing the only managed Claude Code link dropped Setup to 4 of 5 and showed Needs attention. The approved repair restored 5 of 5. The two clients sharing one physical folder now identify each other. Escape returns to Link from path, New skill focuses the name field and Unlink opens the detach dialog. The launcher and GIO relaunch passed in a temporary home. The final README journey checked 20 symlinks to five originals across four destinations.

The full run discovered 709 tests. Two portal cases run inside the passing private bus test. The two failures pinned a superseded QML handler. At `9d8a143` all 22 layout and 10 release tests passed on rerun. Compilation, wheel assets, shared and wrapper QML lint, Omarchy validation, desktop file validation, source packaging and archive checksum passed. Six known Quickshell metadata warnings remain. Compared 24 pairs of light and dark renders, and checked 125% scaling. No live compositor was used.

### Second review

- Reproduced a false completion after redirecting the Claude Code skill root away from an original, and after replacing the contents of a borrowed entry. Catalog recheck proposes a new link in the first case and refuses a collision in the second. Setup still counts each as usable.
- Reproduced a successful preference save that grew a 65,536-byte file to 65,556 bytes. The reader rejects that size, so Setup opens again.
- Push and PR paused at the two-round review limit. The host and client settings remain unchanged.
