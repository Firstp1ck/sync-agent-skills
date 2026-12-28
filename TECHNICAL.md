# SyncAgentSkills reference

[README](README.md) · [Development](DEVELOPMENT.md)

SyncAgentSkills is GUI-only. The panel uses a private Python stdio helper; there is no terminal menu, management CLI, or public console entrypoint. `sync-agent-skills` opens the ordinary desktop GUI.

## Requirements and opening

The ordinary desktop app requires Python 3.11+, PyYAML 6 and optional PySide6 6.8+. On Arch, use the [desktop package recipe](packaging/arch/README.md). It opens a normal Qt window without Omarchy or layer-shell. Arch/KDE Plasma Wayland installation and app workflows passed; GNOME, native Xorg and the Omarchy runtime remain unverified. The repository acceptance report is `docs/arch-kde-acceptance.md`.

The Omarchy panel uses Omarchy Quattro, system Python 3.11+, and PyYAML 6 from Arch's `python-yaml` package. Missing dependencies require a separate user-approved package installation. The plugin does not install them or make network requests.

Open the desktop window with `sync-agent-skills`, or use `sync-agent-skills --demo` for isolated temporary sample skills. The installed wheel includes its QML resources; it does not depend on the checkout directory.

Open the enabled Omarchy panel through its host command:

```bash
omarchy-shell shell summon firstpick.skill-manager '{}'
```

The Omarchy panel needs no menu entry. A desktop entry can use the same host action with `Terminal=false`.

If PyYAML is missing, the window still opens. It names the Python interpreter that needs the package and how to install it. Install it yourself, then choose **Recheck**.

## Application menu entry

The Arch package installs its own menu entry. For a checkout, a virtual environment or another installation without one, the desktop app adds `sync-agent-skills.desktop` after its first successful scan.

| Item | Location |
| --- | --- |
| Menu entry | `$XDG_DATA_HOME/applications/sync-agent-skills.desktop`, by default under `~/.local/share` |
| Record that it was added | `$XDG_CONFIG_HOME/sync-agent-skills/menu-entry`, by default under `~/.config` |

- An entry with this name in your data directory or in `XDG_DATA_DIRS` is left unchanged. This includes an edited file and a symlink, even a broken one.
- The entry starts the same Python interpreter and checkout, or the installed `sync-agent-skills` launcher, by absolute path. If the launcher is moved or deleted, the menu hides the entry. Delete the entry and choose **Setup > Add entry** to create a new one.
- If you delete the entry, the record keeps it from coming back. **Setup > Add entry** adds it again.
- If the entry cannot be written, the app shows the cause and still works. A path that a menu entry cannot express, such as a Python path with `=` or `%`, is reported in the same way.
- `--demo` and the Omarchy panel never add an entry.

To remove it for good, delete the menu entry and keep the record.

## Setup

**Setup** is available in both hosts, also in sample mode. It opens by itself once per start when all of these are true: the first scan succeeded, no catalog exists, no recovery blocks writes, the scope is user-wide, and you have not started a search or selection. **Open Setup on start** saves your choice in `$XDG_CONFIG_HOME/sync-agent-skills/setup.json`. An unreadable or invalid file counts as no choice, and the app does not overwrite it. Other values in the file and a symlink to it are kept.

Progress comes from the current scan and is not stored. Each client shows these states:

| State | Meaning |
| --- | --- |
| Not linked | The client was found, but no catalog skill is assigned to it |
| Configured | A catalog skill is assigned and its last check passed, or a native setting is saved |
| Check first | Support depends on facts that need the explicit inspection or preview |
| Missing | The client or a prerequisite was not found |
| Needs attention | An assigned skill is missing or its check failed, or a recorded native setting changed outside the app |
| Not supported | The app has no inspected control for this client |
| Unknown | Files cannot show it, such as what a running session loaded |

Setup runs no client and installs nothing. The link step counts only usable assignments to clients that were found. A failed scan keeps the last results on screen, but they do not count as current.

For Pi and OMP, saved profiles need Node, `@firstpick/pi-extension-setup-skills` 0.3.1 and `@firstpick/pi-utils` 0.3.3. Install them yourself, run `/skills` in Pi or `/firstpick-skills` in OMP once to create the saved selection, then recheck. **Inspect profile…** needs a current catalog and works only for the default user-wide terminal profile. It is not offered when Setup knows that inspection will refuse, for example because Pi WebUI, T3 Code or a named profile shares the store, or because a variable such as `OMP_PROFILE` is set. A configured setup-skills extension or a shared WebUI store can block native On/Off for the same client, so choose the control you want before you install the extension.

## Light and dark mode

The desktop window follows the `color-scheme` value of the XDG settings portal, also while it is open. Without a portal or a preference there, it follows Qt. It starts dark if neither gives a value. The Omarchy panel uses the Omarchy theme.

## Linking workflow

1. Approve catalog initialization or metadata-only v1 migration in **Setup** or from the startup banner. Inspection remains available before approval and while recovery blocks writes.
2. In **All skills**, select one or more original skills. Use **Scope & sources** for additional collection folders or project scope.
3. Choose **Link selected…**, or **Link from path…** for one original skill folder or Markdown file. **Add to catalog…** retains selected sources without deploying them.
4. Select the destination environments and choose **Review changes**.
5. Read the original source targets, physical destination paths and other potential readers.
6. Choose **Apply changes** or **Cancel**. Start fresh coding-tool sessions and verify their skill lists.

Original names are preserved. Aliases that would change a declared name are rejected rather than rewritten. Different original sources with the same name cannot occupy one destination simultaneously; choose one, use separate project scopes, or explicitly author a distinct skill yourself.

The sidebar keeps browsing separate from Scope & sources, Validate, and Recovery & legacy. **Select results** selects valid search results, and editing the search clears selection. A zero-result search is distinct from an empty catalog. **+ New skill** creates a new editable original template; this authoring action is distinct from linking existing content. Enter on a focused row opens Details; Space selects it. Escape cancels an idle preview/form or closes the main view. A close requested while work is busy waits for its response.

Preview shows the selected project and planned path changes, not a skill count. **Links to** identifies a symlink target; standalone entries can target a manager-owned adapter rather than the original directory. An ordinary preview with no changes disables Apply; a server-ready recovery finalization can require approval even when no destination needs restoring. Validation success means local checks passed, not tested runtime compatibility.

## What is linked

For a standard skill folder, each new native entry is a directory symlink directly to the original folder. Scripts, references, resources, executable bits and SKILL.md bytes remain at the source and are not copied or altered.

The source catalog stores paths, validation fingerprints, and link ownership metadata. It does not create a duplicate library tree for new folder skills.

For a standalone Markdown skill, a private adapter directory contains symlinks only: `SKILL.md` points to the original Markdown file, and resource entries point to its non-skill siblings. Other sibling skills are excluded. Native entries link to that adapter. No wrapper instructions or renamed frontmatter are generated. Pi's original root Markdown file is not duplicated when it is already in the selected Pi root.

Recheck a standalone entry after adding or removing top-level sibling resources. Edits within already-linked files or directories are visible immediately. Use a dedicated skill folder when a standalone file shares a broad or unsuitable parent directory.

## Live sources and compatibility

**Later source edits propagate through existing links without another approval.** A link is not an immutable snapshot or a read-only copy: editing through it edits the original too. Keep original paths available and review changes at the source. Moving, deleting, or replacing a package/source path can leave broken or outdated links; the app will not silently rebind to a different original.

The application preserves content; it does not translate Pi tools, Claude substitutions, Codex tools, permission semantics, or other harness-specific instructions. Warnings flag potential requirements and metadata differences, not certified compatibility. Required programs, services, credentials, extensions, and permissions remain your responsibility.

Validation checks metadata and a bounded source tree without executing skill code. Resource symlinks are recorded opaquely and retained unchanged; their external, missing or cyclic targets are not traversed or certified. A readable, valid main skill definition is still required. Special files and excessive size/depth are refused.

Limits per inspected tree: 32 MiB of regular-file data, 10,000 entries, and 32 levels. Frontmatter is limited to 64 KiB and the main Markdown file to 1 MiB. Aggregate batches can still consume substantial memory and I/O.

### Checking a client

Open **Compatibility**, choose a detected client and use **Needs review** to see the sources that need attention. Search matches skill names, paths, instructions and evidence. **Details** shows the relevant part of an instruction, the source line when available, what the app found and what to do next. A plugin manifest or a resource link can be the source of a finding without a corresponding line in the skill.

The app checks discovered sources in batches of 32. **Available** means the local checks found no blocker. The app never launches the client or runs the skill to test loading, permissions or session tools. **Missing**, **Configuration needed**, **Incompatible** and **Unverified** count toward **Needs review**. For example, a standalone link cannot provide a Codex plugin's runtime. In Codex, the same skill still needs a session with access to that plugin.

**Fallback available** identifies a documented alternative, such as local documentation and a search command. **Generated** identifies an output. Optional references and instructions specific to another operating system remain visible. A required use of the same reference takes precedence. The app recognizes explicit wording and a limited set of known layouts. Check the original instructions for requirements it may have missed.

When the T3 setup skill's default registry is missing and a legacy package registry exists, **Preview migration** shows the source and destination. This check uses file metadata only. It leaves both paths untouched. An explicit registry override takes precedence.

### Reading skill compatibility notes

Open **Details** to check references in a skill. The initial scan only identifies which skills contain references. **Validate** and the catalog and linking previews run the same checks. A reference can be optional or part of an example. The app checks up to 16 distinct references per skill and keeps successful checks visible. In the catalog preview, open **Details** for full paths and client settings. For batches, search also covers collapsed details.

For a batch, start with **Needs review**. It shows missing or unresolved references, client settings that need checking, and issues such as empty instructions or linked resources. A note can matter when you use a skill even if it doesn't prevent you from saving its path.

Use **Sources & notes** to narrow the list. **Manual use** means the author requests explicit invocation. For those skills, **Details** also checks the Codex policy in `agents/openai.yaml`. **Client fields** lists settings other clients might ignore. **Compatibility** shows what the author says the skill needs. Other categories appear when relevant, including **Execution rules**, **Codex plugin** and **Resource links**. A skill can match several categories. Successful reference checks alone don't count as notes.

**All references** filters by status or by a specific path, command, variable or client tool. The app shortens long labels and adds an identifier so similar entries stay distinct. It checks the original path up to 4,096 characters. **Check limit** means the skill contains more than 16 references.

**Update catalog** saves only checked sources. Sources marked **Needs review** start unchecked. Press Space on a row to include or exclude it, or Enter to toggle details. **Check shown** and **Uncheck shown** affect only the filtered results. Searching, filtering and **Reset** leave your choices intact. The footer counts checked sources across the whole batch and shows how many the filters hide. Unchecking a source already in the Library leaves its saved entry alone.

Changing which sources are checked updates the approval for that selection. The original five-minute deadline and file checks still apply. The app writes nothing until you choose **Update catalog**.

Path filters keep the spelling from the skill. For example, `${XDG_CONFIG_HOME:-$HOME/.config}/hypr` and `~/.config/hypr` stay separate even when they point to the same folder. In **Details**, **Back** or Escape returns to the list while a reference check finishes.

- **Available here** means the app can read the file or read and enter the folder. Checks cover literal home paths and simple defaults such as `${CODEX_HOME:-$HOME/.codex}/skills`. The app checks the configured location when set and keeps its value private.
- **Base found** means the fixed part of a template is accessible. For `~/jobs/<id>/report.md`, the app checks `~/jobs/`. It doesn't guess an ID or list the directory.
- **Outside home** marks a path beyond the check's scope. For paths beneath an external link, the check stops at the link. If the skill names the linked folder itself, the app can look up the destination, including drive aliases, and check access when you own both the link and the folder. It rejects redirects back into your home. These checks do not change where the app can write.
- **Available on PATH** means the app found the command without running it. It recognizes `pi install` and common inline commands such as `git diff`.
- **Pi source match** means the app found text matching a tool registration in a local Pi extension. Open **Details** to see the file. Check the active Pi session before relying on the tool. **Unverified** means the app couldn't confirm a match.

For a recognized tool such as `archwiki_search`, the app checks JavaScript and TypeScript files at the top of the Pi agent's `extensions` folder and `index.js` or `index.ts` one level down. It stays within your home folder and reads up to 256 directory entries, 256 KiB per file and 4 MiB in total. This text check can find inactive code or miss dynamic registrations. It never loads extensions or launches clients.

For Pi, Claude and Codex environment variables, the app checks its own environment. A client may see different settings. Variable values stay private.

| Status | Meaning |
| --- | --- |
| Configured | The variable is set in the app's environment. |
| Using default | The skill or the selected client supplies a fallback. **Details** shows the path or type of fallback. |
| Unknown | The app can't tell whether you need to set the variable. |
| Missing | The skill explicitly requires the variable and the app found no fallback. |

The app recognizes simple shell expressions such as `${PI_MODE:-quiet}` and `${PI_MODE:?required}`, explicit requirements, and some documented defaults. For example, when a skill offers `~/.pi/agent/` as an alternative to `$PI_CODING_AGENT_DIR`, the app checks that it can read the folder. This check reads the instructions without running the skill.

For a [Codex location](https://developers.openai.com/codex/config-advanced/), the app recognizes the internal `~/.codex` default when the folder is accessible. Shell commands that expand `$CODEX_HOME` still need the variable or a shell fallback.

For `disable-model-invocation: true`, the notes describe documented behavior. They do not test the installed client or change its settings.

| Client | What to expect |
| --- | --- |
| [Claude Code](https://code.claude.com/docs/en/skills), [Cursor](https://cursor.com/docs/context/skills), [Pi](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/skills.md) | The client skips automatic selection. |
| [OMP](https://github.com/can1357/oh-my-pi/blob/main/packages/coding-agent/src/capability/skill.ts), [OpenCode V2](https://opencode.ai/docs/skills/) | The skill is hidden from the model’s list. OpenCode gives `metadata.opencode/autoinvoke` precedence. |
| [Codex](https://developers.openai.com/codex/skills/) | The app checks the skill’s `agents/openai.yaml` for `policy.allow_implicit_invocation: false`. Linked, oversized or ambiguous policy files stay unverified. |
| [Antigravity plugins](https://antigravity.google/docs/build-plugins/) | The flag disables automatic selection for plugin skills. |
| [Standalone Antigravity skills](https://antigravity.google/docs/skills), [Gemini CLI](https://geminicli.com/docs/cli/skills/) | The skill guides do not confirm support for this flag. |

## Codex plugin discovery

The app reads `config.toml` under the effective CODEX_HOME and `.codex/config.toml` in the selected project's ancestor scope. It resolves explicitly enabled plugins from configured local marketplaces using `.agents/plugins/marketplace.json`, with `.claude-plugin/marketplace.json` as a legacy fallback, then reads each plugin's `.codex-plugin/plugin.json` or compatible legacy manifest and declared skill paths.

No plugin code, app integration, install hook, authentication flow or network fetch is run. Paths must stay within their declared marketplace/plugin roots. Unsupported, missing, malformed or out-of-root sources produce discovery warnings. Disabled and unconfigured plugins are not automatically included, but their local skill folders can be scanned explicitly through Scope & sources. Remote marketplace caches, CLI profiles and command-line overrides are not resolved automatically.

Search includes tool labels and source provenance, so searching `codex` can find Codex-provided entries even when the description does not mention Codex. These remain discovery candidates, not proof of runtime enablement.

Safe imported names with capitals, spaces, underscores or other supported filename differences are preserved and warned about rather than rewritten. New-skill authoring still requires the portable lowercase naming convention. Path separators, control characters and unsafe names remain rejected. Some native restriction helpers retain stricter naming rules.

## Native locations

User-wide scope is the default. In **Scope & sources**, choose a project directory and **Use scope and scan** for project scope. It commits only after a successful inventory response. Project trust is never changed.

**All skills** skips trash, staging and recovery copies during a scan. It also skips nested folders such as `.git`, `.cache`, `.venv` and `node_modules`. You can select a folder inside one of them directly in **Scope & sources**. The scan still includes Codex’s `.system` skills, installed Pi packages and distinct sources with the same skill name. Rescanning leaves files and existing **Library** entries in place.

| Tool | User-wide native root | Project native root |
| --- | --- | --- |
| Pi | `~/.pi/agent/skills/` | `.pi/skills/` |
| OMP | `~/.omp/agent/skills/` | `.omp/skills/` |
| OpenCode | `~/.config/opencode/skills/` | `.opencode/skills/` |
| Claude Code | `~/.claude/skills/` | `.claude/skills/` |
| Cursor | `~/.cursor/skills/` | `.cursor/skills/` |
| Codex CLI | `~/.agents/skills/` | `.agents/skills/` |
| Gemini CLI | `~/.gemini/skills/` | `.gemini/skills/` |
| Antigravity App / CLI / IDE | `~/.gemini/config/skills/` | `.agents/skills/` |

The app uses these standard locations, not a hardcoded `.dotfiles` directory. It respects `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `PI_CODING_AGENT_DIR`, and `CODEX_HOME` where applicable. Codex's current user skill root remains `~/.agents/skills`; CODEX_HOME affects its configuration and legacy/system source locations.

Existing configuration-directory links are preserved. Their routes must remain inside your home for user scope, or inside the selected project for project scope, and use user-owned directories without group/other write access. Broken, unowned, cyclic or out-of-scope root routes are refused. The preview displays the captured physical destination as well as the link's source target. Root identities are rechecked before and during apply; a retargeted root cannot redirect the planned write.

These are default destinations, not a complete precedence table. The environment registry also observes compatibility, ancestor, package and provider roots. Antigravity products retain separate identities despite their shared destination. T3 uses its provider's public roots; there is no invented `.t3/skills` directory. ChatGPT, Claude account/Cowork and Gemini consumer surfaces have separate capability entries; local links do not install account skills.

`.agents/skills` and Claude compatibility roots can have several readers. Selecting a destination is not a guarantee of isolation from other environments.

## Ownership and conflicts

A new link is managed only when the app creates and records it. Existing equivalent links are borrowed read-only, not adopted. An existing independent folder with matching content may be left unowned with a warning; it is not a live managed link and will not receive edits from the selected source.

Conflicting files, directories or links are never silently replaced. An owned link with a different target is treated as an external edit and blocks replacement/removal. Missing managed links can be recreated through a preview. Owned physical destination paths stay pinned across operations; moving a root requires explicit migration rather than adopting a new equal-content entry.

Unlinking inspects link text and metadata without following the source. It can remove broken managed links even when the source is gone. It never deletes the original source folder. Standalone adapters are removed only when their tracked symlink structure is unchanged; added or changed user files block cleanup.

## Library actions

The **Library** is a source catalog, not a collection of content copies.

In both **All skills** and **Library**, a **LINKED** marker identifies skills with intact manager-owned links. The **Linked to** badges highlight each verified harness. These markers remain visible without selecting the row; the selection checkbox, side stripe and fill are separate.

Warning badges identify targets that need attention. A failed target does not hide other healthy links. Source edits can show **SOURCE CHANGED** alongside intact link badges because linked content is live. Invalid or missing sources and damaged standalone adapters do not receive healthy-link badges.

**Found for** stays neutral and lists discovery locations that are not verified managed links. Original native locations, borrowed links, unowned copies and legacy copies are not claimed as manager-owned links. Status reflects the current scope and last scan, not tested loading or execution in a coding client.

| Action | Meaning |
| --- | --- |
| Link to environments… | Add links to selected local environments, or repair eligible missing managed links |
| Recheck links… | Revalidate current source content, refresh status, and review repairs or standalone adapter changes |
| Unlink… | Detach selected bindings; remove a physical link only after its last binding detaches, retaining the source catalog record |
| Forget… | Retire a record after owned deployments and native restrictions have been released; never delete its original |
| Native activation… | Preview supported On, Off or Inherit intent for selected source/environment cells |
| Details… | Read source path, status and compatibility warnings |

`Linked` means tracked links are intact at the last check, not that execution in every client was verified. An otherwise intact catalog entry with no tracked targets shows `No managed links`; existing equivalent links may have been borrowed read-only. Source changes and attention states still take priority. `Found for` on discovery rows identifies tool locations, not enablement. **Rescan** refreshes inventory without applying repairs. `Source changed` means the live source differs from its last validation fingerprint. `Needs attention` can indicate a missing/invalid source or modified/missing link.

## Legacy copies

Old copied records are labeled **legacy copies**. They are not converted automatically. Link and recheck actions are unavailable for such selections; **Review removal…** previews deletion with the older content-hash and physical-location safeguards. Clean up legacy copies separately from detaching ordinary links. Originals remain untouched, and modified copied data is not deleted.

To replace a legacy copy, review and remove the unchanged managed copy explicitly, then select its original source and link it. Restore associated native restrictions first. Metadata migration alone does not perform this conversion. Never delete the old state directory to bypass ownership checks. Use the guarded downgrade flow before installing an older app; restoring old metadata alone can orphan newer resources.

## Native activation and legacy restrictions

Select catalog sources and choose **Native activation…**. On can attach selected sources and release manager-owned exclusions. Off configures supported native exclusions while preserving original sources and existing links. Inherit releases this scope's owned activation settings and bindings. It preserves external restrictions and inherited exposure. An ordinary link-maintenance request does not establish native On.

The default subset operation changes only selected cells. **All configured local** captures the detected and retained local instances shown in the preview. **Only selected · others off** requests On for selected environments and Off for the other configured local environments. Unsupported cells, unresolved policy, shared configuration conflicts and name-wide collateral effects refuse the entire preview without a token or writes. Adding an environment later does not extend a previous snapshot automatically.

Qualification checks the installed client, effective scope, configuration and known policy layers. Where package evidence is insufficient, **Inspect native versions…** explicitly runs a supported installed binary with `--version` in an isolated temporary home. This inspection is separate from scanning and previewing, and is not a sandbox for arbitrary client code. Custom launchers, unsupported versions, unresolved extension policies and account-only controls remain blocked. Project operations never edit user settings; Pi project exclusions cannot disable inherited user resources.

New exclusions have per-entry ownership, so enabling A after disabling A and B preserves B, unrelated settings and pre-existing external denies. Intervening edits refuse restoration. Saved intent, read-back configuration, link exposure and runtime verification are distinct states. A configuration change cannot retract instructions already loaded; verify advertisement and explicit invocation in a fresh session or through a documented native reload.

**Recovery & legacy** retains restoration of older whole-file restriction operations. Restore those operations newest-first without overwriting intervening edits. Their restoration semantics are separate from new per-skill native activation.

## Whole saved runtime profiles

**Edit saved runtime profile…** is a separate whole-whitelist operation for qualified default local Pi/OMP terminal launches. It uses the existing setup-skills 0.3.1 and pi-utils 0.3.3 installation. A global or exact provider/model field can inherit as a whole, select no names, or contain a complete explicit list. Per-name inheritance is not represented by this format. Unavailable saved names survive by default; removal requires a separate exact confirmation.

Explicit inspection checks the installed client, configured extension, utility, native policy, source identities and shared consumers before using the utility's read API. Ordinary scans run no helper. Missing canonical fields require the upstream selector; the manager never provisions the store or writes its JSON directly. Pi ignore files, ambiguous names, unresolved native layers, unqualified WebUI/T3 consumers and new OMP names without admitted-catalog readback block saves.

Profile saves retain the same one-use approval token and can require approval with zero filesystem changes. The shared utility owns its locked field writer. The manager journals uncertain outcomes for explicit recovery and preserves unrelated supported field saves. Saved defaults, model overrides, current-session pins and live adoption remain separate; effective state and adoption are reported unknown, with refresh pending.

**Review runtime recovery…** independently qualifies an installed helper, requires an explicit whole-field restore or preservation choice, and retains exact previously approved preservation paths across relaunch. Those read-only choices do not authorize writes. Every resume requires a new guarded preview and approval. Filesystem-only recovery cannot finalize an external runtime transaction.

## Recovery and retained data

Private state lives at `$XDG_DATA_HOME/omarchy-skill-manager`, normally `~/.local/share/omarchy-skill-manager`, or `<project>/.omarchy-skills`. It includes catalog metadata, standalone adapters, native ownership records, legacy policy backups, the current transaction journal and retained recovery evidence. Keep it owner-only and exclude project state from version control.

These are compatibility paths retained after the SyncAgentSkills rename. The
rename does not create a second catalog, move sources, change journal paths or
alter the permanent Omarchy ID `firstpick.skill-manager`. Internal Python imports
also remain `omarchy_skills`. Use `sync-agent-skills` for the desktop launcher.

After an interruption, startup reports pending recovery and keeps inspection available while blocking normal writes. Open **Recovery & legacy**. Strict recovery restores unchanged recorded paths. **Review recovery conflicts…** lists intervening edits and requires explicit preservation choices before issuing a new ready preview. Conflicted paths remain untouched; their ownership is released or reconciled only where a consistent catalog can be proved. There is no force-clear action.

Link snapshots record link text, not the source's contents. Recovery uses recorded physical paths and entry identities. Immutable reconciliation evidence survives later ordinary transactions. Directory replacement uses a recorded sibling backup and resumable progress; an unproved missing directory is not accepted as a successful restore. Legacy copy cleanup can retain old copied content in recovery data.

**Prepare downgrade to 0.5.3…** previews reversal of representable v2-owned changes and restoration of the retained exact v1 metadata. Drift, unsupported ownership or resources that still depend on newer adapters block it. This maintenance action does not install an older program, and a fresh catalog without retained v1 state has no downgrade target.

Do not restart, disable or remove the plugin during apply. Its own close button waits, but an external process kill or host unload can interrupt work. File/link replacement is guarded; directory-adapter replacement remains recoverable rather than globally atomic. Advisory locking does not defeat every malicious same-user filesystem race.

## Removal and retained data

Omarchy's plugin removal removes code and enablement, not original skills, native links, state or separately added menu entries. Use **Library > Unlink…** before removing the app if you want its managed links gone. Removing links is not guaranteed to hide an inherited skill from every client.

Do not remove catalog storage while native links depend on standalone adapters. Restore native restriction changes before deleting their records. Review retained data before any manual deletion. Remove the [application menu entry](#application-menu-entry) or a shortcut you added yourself separately, preserving other entries and symlinks.

Some Quickshell versions retain old component metadata after updates. A versioned runtime directory avoids that issue for manual local installs; otherwise save work and restart the shell/session if the old UI persists.
