# Milestone 8.0 — Character & Personality Design Contract

**Status:** Finalized design contract; design only, with no runtime implementation.
**Scope:** configurable character profiles, stable personality, dynamic emotion, and presentation boundaries.
**Protected-file boundary:** `configs/bot_config.yaml` was not accessed. Its existing character system prompt must remain compatible without inspecting it. No personal vault, database, local model, GPU, audio device, or external service was accessed.

## 1. Contract goal

Kuro will support multiple selectable character profiles that can be authored in YAML without Python changes. Profile configuration is the source of truth for character identity, personality, and character-authored prompt guidance. Emotion, inferred user emotion, and presentation are distinct data domains.

No character identity, lore, preference, trait, or boundary is selected by this contract. Examples must use neutral placeholders and empty authored fields.

## 2. Approved decisions

1. **Multiple selectable profiles:** supported by stable profile IDs. Switching takes effect at the next turn boundary. Each session/turn records the profile ID and schema/profile version used. A turn uses one immutable profile snapshot. A session pins its selected profile/version until an explicit switch; profile file edits do not silently alter an in-progress session.
2. **Fully YAML-configurable personality:** identity/background, traits, behavioral tendencies, affection/assertiveness, humor/teasing/sarcasm, communication style, preferences, likes/dislikes, values, boundaries, and custom instructions are data. Runtime code defines validation and rendering only; it must not supply character traits or lore as hidden defaults.
3. **Emotion persistence is configurable:** `none`, `session`, or `user_global`. Ownership, reset triggers, and migration behavior must be explicit (see §5).
4. **Hybrid emotional assessment:** an LLM assessment may propose a state; strict validation bounds it. Deterministic rules/fallbacks provide safe behavior on malformed output, timeout, or model failure. Emotion assessment cannot block ordinary conversation.
5. **YAML-first editing:** profile and global selection/policy files are initially edited as YAML. A GUI is out of scope.
6. **Strict separation:** character emotion, inferred user emotion, stable personality, and presentation are separate structures and flows. Inferred user emotion never mutates character emotion automatically. Temporary emotion never overwrites personality. TTS/avatar presentation consumes canonical state/events and cannot mutate personality or emotion.

## 3. Configuration ownership and compatibility

- `configs/character_config.yaml` owns global schema version, selected profile ID, profile directory, global validation behavior, and global emotion/presentation policy.
- `configs/presets/<profile_id>.yaml` owns one profile's identity, personality, authored instructions, profile version, and optional presentation defaults.
- Profile selection is data-only. No Python change is needed to add or select a profile.
- Legacy compatibility must preserve the existing system-prompt path when profile mode is not enabled or the profile setting is absent. This behavior must not require opening or reading `configs/bot_config.yaml`. No prompt is copied, concatenated, rewritten, or retired as part of Milestone 8.1.
- Do not make `configs/bot_config.yaml` a migration prerequisite or edit target. Any future prompt migration requiring its value needs a separately authorized task.
- Existing preset files may contain legacy fields. Milestone 8.1 must not infer their runtime meaning or invent mappings. It may leave them unchanged and introduce a neutral example profile under a new profile ID.

## 4. Domain and schema boundaries

The versioned YAML schema must distinguish these domains:

- **Profile:** stable identity/personality/instructions; immutable snapshot by ID and version during a turn.
- **Character emotion:** canonical label and bounded intensity, with source, timestamp/turn attribution, and configured persistence owner.
- **Inferred user emotion:** optional bounded assessment, separately attributed and never treated as Kuro's state.
- **Presentation:** optional text/voice/avatar mapping from canonical character emotion; cannot write profile or emotion state.

The schema should be strict: reject malformed YAML, duplicate keys, unknown fields, wrong types (including booleans where numbers are required), unsupported schema versions, invalid bounds, and invalid profile IDs. Limit string/list sizes and rendered prompt size. Treat profile text as configuration content, not executable code.

Profile paths must be resolved beneath the configured profile root after canonicalization. Reject traversal, absolute paths, symlink escapes, and unexpected file types. Do not support URLs, imports, or arbitrary paths.

## 5. Emotion ownership, persistence, and reset contract

Supported persistence values:

| Policy | Owner/storage scope | Reset and lookup behavior |
|---|---|---|
| `none` | Interaction/turn only; not written to durable or session state | Start each turn at configured neutral state; discard assessed state after response. |
| `session` | One conversation session | Restore only that session's last valid character emotion; new session starts neutral. Clear/reset of a session clears its emotion state. |
| `user_global` | One effective user identity, across that user's sessions | Restore the user's last valid character emotion at session/turn start; explicit user reset returns it to neutral. New session does not reset it. |

The persistence policy determines ownership; there is no independent ambiguous owner selector. User emotion assessments are not persisted by this contract. Switching profile does not transfer emotion state across profiles unless a later, explicit schema rule defines compatible state migration; Milestone 8.1 stores no emotion and Milestone 9 must settle this before implementation. Old mood fields must not be silently reinterpreted as character emotion. Reset APIs/commands and storage migration must be specified by the milestone that implements persistence.

## 6. Prompt and turn boundaries

- Preserve the current legacy prompt behavior when no profile is explicitly selected/enabled. This is a compatibility contract, not permission to inspect the protected config.
- For profile mode, a pure deterministic builder renders only validated profile data and explicit trusted runtime state. The active profile ID/version is pinned once at turn start.
- Keep system instructions separate from retrieved user memories/summaries. Preserve current untrusted-reference role, escaping, wrapper, and budget behavior.
- User emotion inference is separate from character emotion and is not automatically added as a personality instruction.
- Emotion is a bounded transient/state input; it cannot rewrite stable profile instructions.
- TTS and avatar adapters consume canonical presentation events and have no write path to profile/personality.

## 7. Milestone boundaries

- **8.0 (this contract):** approved design decisions and invariants.
- **8.1:** versioned YAML schema, global profile selection, multiple profile documents, strict validation, safe path resolution, neutral structural example, service-free tests, and planning/documentation. No runtime personality integration, emotion assessment/persistence, prompt migration, TTS/avatar rewiring, or protected config access.
- **8.2:** runtime profile loading/switching and session/turn version pinning, after separate review.
- **8.3:** personality prompt integration with legacy compatibility and reference-context invariants, after separate review.
- **8.4:** personality/profile evaluation.
- **9:** separate character/user emotion architecture, hybrid assessment and configured persistence, with explicit storage/reset/migration design.
- **10:** canonical emotion mapping to voice/avatar.
- **11:** end-to-end evaluation.

## 8. Acceptance invariants

- Adding/editing/selecting a profile requires YAML edits only.
- There are no hardcoded identity, lore, trait, preference, or behavioral defaults in runtime code.
- Character emotion, inferred user emotion, stable personality, and presentation are represented separately; user emotion cannot mutate character emotion automatically.
- Profile ID/version are recorded and pinned per session/turn so a turn cannot mix versions.
- Emotion policies have the exact owner and reset semantics from §5 before emotion persistence is implemented.
- LLM assessment output is validated and bounded, with deterministic fallback on failure; this is Milestone 9 work.
- Legacy system-prompt behavior remains compatible without opening or accessing `configs/bot_config.yaml`.
- No runtime behavior is implemented in this design task.

## 9. Open questions for later milestones

No open question blocks Milestone 8.1. Before Milestone 8.2/8.3, review profile versioning and explicit switch API semantics. Before Milestone 9, choose the emotion label vocabulary, intensity meaning, deterministic fallback rules, model timeout/attempt policy, profile-switch state behavior, and storage/reset command surface. Before Milestone 10, map only actually configured voice/avatar resources. No character content is implied by these questions.

## 10. Change boundary

This contract records design decisions only. It does not authorize runtime code/config changes, prompt migration, emotion persistence, test execution, or Git operations. The protected config remains unaccessed.
