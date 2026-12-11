# Milestone 8.1 — Personality Configuration and Validation Plan

**Type:** implementation plan for review; no implementation performed.
**Repository:** KawaiiKombatant, branch expected: `kuro/test-readiness`.
**Scope fence:** schema and configuration validation only. Do not inspect or access `configs/bot_config.yaml`; exclude it from all Git status/diff commands. Do not access the personal vault, database, Ollama, GPU, audio devices, or external services.

## Goal

Make character profiles safe, versioned YAML inputs that can be selected and validated without hardcoded character traits. Deliver a neutral example and service-free tests. Runtime prompt integration and emotion behavior remain later milestones.

## Proposed files

- Update `configs/character_config.yaml` to the versioned global selector/policy schema only after a reviewed migration diff.
- Add a neutral structural profile, e.g. `configs/presets/neutral_example.yaml`; all authored personality fields empty or explicit neutral placeholders.
- Add a small configuration/profile schema loader module in the existing config package (confirm package conventions before choosing the exact path).
- Add focused unit tests for parsing, validation, path resolution, and compatibility selection, using temporary directories and no service fixtures.
- Update developer/architecture docs with schema version, editing instructions, limits, and rollback procedure.
- Do not rewrite existing preset content or touch the protected main config.

Exact runtime module/test paths should be selected from repository conventions during implementation, then listed in the implementation report.

## Schema proposal (version 1)

Global `character_config.yaml`:
- `schema_version: 1`
- `active_profile: <safe-id>`
- `profile_directory: presets` (relative to the character config directory)
- `validation: {unknown_fields: error, invalid_active_profile: error}`
- `emotion: {persistence: none|session|user_global}` as policy declaration only; Milestone 8.1 must not load, calculate, or persist emotion.
- Optional global presentation capability flags only if needed by existing configuration conventions; no backend connection or resource discovery in this milestone.

Profile:
- `schema_version: 1`, `id`, positive `profile_version`, bounded `display_name`.
- `identity`: optional authored name/role/background/facts/boundaries with no trait defaults. `background` is a bounded narrative field; `facts` remains a list of discrete facts, matching the Milestone 8.0 identity/background contract.
- `personality`: authored summary, traits, values, behavioral tendencies, affection/assertiveness, humor/teasing/sarcasm, communication style, preferences, likes/dislikes, boundaries, and custom instructions. Empty lists/strings are valid; no runtime-injected defaults.
- `prompt.instructions`: optional profile instruction text, bounded and inert until Milestone 8.3.
- Optional presentation defaults only if schema requires structural consistency; no adapters in this milestone.
- Reject unknown keys. Define explicit maximum lengths, list counts, and file size in schema/constants and document them. Reject non-finite numeric values and booleans masquerading as numbers.

## Work sequence

1. Inspect only safe config package conventions, current character config, existing presets, docs, and tests. Do not print or enumerate the protected file.
2. Define exact schema types, required/optional fields, size bounds, supported versions, and error messages. Ensure no character-trait constants or fabricated example content enter code.
3. Implement YAML parsing with duplicate-key rejection and strict schema validation. Use the repository's existing YAML dependency if available; avoid adding a dependency unless necessary and separately explain it.
4. Resolve `active_profile` to exactly `<canonical profile root>/<validated-id>.yaml`. Verify resolved path remains under root; reject separators, dot segments, absolute paths, symlink escape, non-file targets, and unsupported extensions. Never accept user-supplied arbitrary filesystem paths.
5. Add neutral example profile with empty personality lists and placeholder identity text; do not create a Kuro persona.
6. Implement only a compatibility decision helper: absent/disabled profile selection leaves current legacy prompt code path untouched. It must not read, parse, copy, or test the protected main-config file. Avoid changing runtime prompt assembly in 8.1.
7. Add service-free tests for valid documents, duplicate YAML keys, malformed YAML, missing/extra keys, types, bounds, unsupported versions, missing profile, ID mismatch, traversal, absolute paths, symlink escape where supported, and no-profile legacy compatibility branch.
8. Update safe documentation. Review only path-scoped diffs excluding `configs/bot_config.yaml`. Do not run tests unless explicitly requested by the user; this planning task runs none.

## Migration and rollback boundaries

- Milestone 8.1 does not migrate prompt text, stored moods, database rows, preset trait fields, or TTS/avatar mappings.
- Do not rewrite the two existing preset documents; treat their current schema as legacy/inert until a later reviewed mapping.
- Do not alter `configs/bot_config.yaml` or use it as migration input.
- Preserve the existing character prompt execution path byte-for-byte when profile mode is absent/disabled.
- Back up any config file before a future migration. For 8.1, prefer adding versioned files and loader/tests, then opt-in selector activation only after review; rollback consists of reverting only the new selector/profile/schema code and restoring the prior character_config file from the reviewed backup. No data migration means no database rollback.
- Do not stage, commit, push, reset, discard, clean, or alter unrelated user changes.

## Acceptance criteria

1. Global and profile files have explicit supported schema versions.
2. Multiple profile documents validate; the selected profile is chosen by safe ID and no Python edits.
3. Strict YAML parsing rejects duplicate keys, malformed YAML, unknown keys, unsupported versions, invalid types and out-of-bounds content with safe diagnostics.
4. Canonical path checks prevent traversal and symlink escape from profile root.
5. A neutral example validates and contains no invented persona content.
6. Runtime code contains no hardcoded character identity/personality defaults.
7. Missing/disabled profile selection preserves the legacy system-prompt path without accessing the protected file.
8. Tests are service-free and do not import modules that initialize database, model, GPU, audio, or external services.
9. No emotion runtime/persistence, prompt integration, TTS/avatar changes, or protected-config edits are included.
10. Implementation review reports exact files changed and any deviations before requesting approval for Milestone 8.2/8.3.
