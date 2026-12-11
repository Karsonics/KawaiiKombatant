"""Strict, side-effect-free loading for versioned character profile YAML.

This module provides configuration validation only. It is not used by the
conversation runtime in Milestone 8.1.
"""

from __future__ import annotations

import math
import re
import stat
from pathlib import Path, PureWindowsPath
from typing import Any

import yaml


GLOBAL_SCHEMA_VERSION = 1
PROFILE_SCHEMA_VERSION = 1
MAX_GLOBAL_FILE_BYTES = 32 * 1024
MAX_PROFILE_FILE_BYTES = 128 * 1024
MAX_STRING_CHARS = 4096
MAX_PROMPT_INSTRUCTION_CHARS = 8192
MAX_LIST_ITEMS = 64
MAX_LIST_ITEM_CHARS = 512
MAX_TOTAL_TEXT_CHARS = 16 * 1024
_PROFILE_ID = re.compile(r"^[a-z0-9](?:[a-z0-9_-]{0,62}[a-z0-9])?$")
_WINDOWS_RESERVED_PROFILE_IDS = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{index}" for index in range(1, 10)),
    *(f"lpt{index}" for index in range(1, 10)),
}


class CharacterProfileError(ValueError):
    """Raised when profile configuration is malformed or unsafe."""


class _UniqueKeySafeLoader(yaml.SafeLoader):
    """Safe YAML loader that rejects duplicate mapping keys at every level."""


def _construct_unique_mapping(
    loader: _UniqueKeySafeLoader, node: yaml.MappingNode, deep: bool = False
) -> dict[Any, Any]:
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in mapping
        except TypeError as exc:
            raise CharacterProfileError("YAML mapping keys must be scalar") from exc
        if duplicate:
            raise CharacterProfileError("duplicate YAML key")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeySafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique_mapping
)


def _read_yaml(path: Path, *, max_bytes: int) -> Any:
    try:
        with path.open("rb") as stream:
            raw = stream.read(max_bytes + 1)
    except OSError as exc:
        raise CharacterProfileError("configuration file is unavailable") from exc
    if len(raw) > max_bytes:
        raise CharacterProfileError("configuration file exceeds the size limit")
    try:
        value = yaml.load(raw, Loader=_UniqueKeySafeLoader)
    except CharacterProfileError:
        raise
    except (yaml.YAMLError, UnicodeError, RecursionError) as exc:
        raise CharacterProfileError("malformed YAML configuration") from exc
    if not isinstance(value, dict):
        raise CharacterProfileError("configuration root must be a mapping")
    return value


def _mapping(value: Any, label: str) -> dict[Any, Any]:
    if not isinstance(value, dict):
        raise CharacterProfileError(f"{label} must be a mapping")
    return value


def _keys(
    value: dict[Any, Any],
    *,
    required: set[str],
    optional: set[str],
    label: str,
) -> None:
    keys = set(value)
    missing = required - keys
    unknown = keys - required - optional
    if missing:
        raise CharacterProfileError(f"{label} is missing required fields")
    if unknown:
        raise CharacterProfileError(f"{label} contains unsupported fields")


def _version(value: Any, label: str, supported: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value != supported:
        raise CharacterProfileError(f"unsupported {label} schema version")


def _string(value: Any, label: str, *, maximum: int = MAX_STRING_CHARS, nonempty: bool = False) -> str:
    if not isinstance(value, str):
        raise CharacterProfileError(f"{label} must be a string")
    if len(value) > maximum or (nonempty and not value.strip()):
        raise CharacterProfileError(f"{label} exceeds its allowed size or is empty")
    return value


def validate_profile_id(value: Any) -> str:
    if (
        not isinstance(value, str)
        or not _PROFILE_ID.fullmatch(value)
        or value in _WINDOWS_RESERVED_PROFILE_IDS
    ):
        raise CharacterProfileError("profile ID is invalid")
    return value


def _string_list(value: Any, label: str) -> list[str]:
    if not isinstance(value, list) or len(value) > MAX_LIST_ITEMS:
        raise CharacterProfileError(f"{label} must be a bounded list of strings")
    for item in value:
        _string(item, label, maximum=MAX_LIST_ITEM_CHARS)
    return value


def _bounded_unit_interval(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CharacterProfileError(f"{label} must be a finite number from 0 to 1")
    try:
        number = float(value)
    except (OverflowError, ValueError) as exc:
        raise CharacterProfileError(
            f"{label} must be a finite number from 0 to 1"
        ) from exc
    if not math.isfinite(number) or not 0 <= number <= 1:
        raise CharacterProfileError(f"{label} must be a finite number from 0 to 1")
    return number


def validate_global_config(document: Any) -> dict[str, Any]:
    """Validate and return a normalized version-1 profile selector document."""
    config = _mapping(document, "global profile configuration")
    _keys(
        config,
        required={"schema_version", "profile_directory", "validation", "emotion"},
        optional={"active_profile"},
        label="global profile configuration",
    )
    _version(config["schema_version"], "global", GLOBAL_SCHEMA_VERSION)

    profile_directory = _string(config["profile_directory"], "profile_directory", nonempty=True)
    directory_path = Path(profile_directory)
    windows_directory_path = PureWindowsPath(profile_directory)
    if (
        directory_path.is_absolute()
        or windows_directory_path.is_absolute()
        or windows_directory_path.drive
        or "\\" in profile_directory
        or ":" in profile_directory
        or any(part in {"", ".", ".."} for part in profile_directory.split("/"))
        or any(part in {".", ".."} for part in directory_path.parts)
        or any(part in {".", ".."} for part in windows_directory_path.parts)
    ):
        raise CharacterProfileError("profile_directory must be a safe relative path")

    active_profile = config.get("active_profile")
    if active_profile is not None:
        active_profile = validate_profile_id(active_profile)

    validation = _mapping(config["validation"], "validation")
    _keys(
        validation,
        required={"unknown_fields", "invalid_active_profile"},
        optional=set(),
        label="validation policy",
    )
    if validation != {"unknown_fields": "error", "invalid_active_profile": "error"}:
        raise CharacterProfileError("validation policy must reject unknown or invalid profile fields")

    emotion = _mapping(config["emotion"], "emotion policy")
    _keys(emotion, required={"persistence"}, optional=set(), label="emotion policy")
    persistence = emotion["persistence"]
    if not isinstance(persistence, str) or persistence not in {
        "none",
        "session",
        "user_global",
    }:
        raise CharacterProfileError("emotion persistence policy is unsupported")

    return {
        "schema_version": GLOBAL_SCHEMA_VERSION,
        "active_profile": active_profile,
        "profile_directory": profile_directory,
        "validation": dict(validation),
        "emotion": {"persistence": persistence},
    }


def validate_profile(
    document: Any, *, expected_id: str | None = None
) -> dict[str, Any]:
    """Validate and return a version-1 profile without rendering or activating it."""
    profile = _mapping(document, "profile")
    _keys(
        profile,
        required={"schema_version", "id", "profile_version", "display_name"},
        optional={"identity", "personality", "prompt"},
        label="profile",
    )
    _version(profile["schema_version"], "profile", PROFILE_SCHEMA_VERSION)
    profile_id = validate_profile_id(profile["id"])
    if expected_id is not None and profile_id != expected_id:
        raise CharacterProfileError("profile ID does not match its selected ID")

    version = profile["profile_version"]
    if isinstance(version, bool) or not isinstance(version, int) or version <= 0:
        raise CharacterProfileError("profile_version must be a positive integer")
    display_name = _string(profile["display_name"], "display_name", maximum=128, nonempty=True)

    normalized: dict[str, Any] = {
        "schema_version": PROFILE_SCHEMA_VERSION,
        "id": profile_id,
        "profile_version": version,
        "display_name": display_name,
    }
    total_text = len(display_name)

    if "identity" in profile:
        identity = _mapping(profile["identity"], "identity")
        identity_fields = {"name", "role", "background", "facts", "boundaries"}
        _keys(identity, required=set(), optional=identity_fields, label="identity")
        checked_identity = {}
        for key in identity:
            if key in {"facts", "boundaries"}:
                checked_identity[key] = _string_list(identity[key], f"identity.{key}")
                total_text += sum(len(item) for item in checked_identity[key])
            else:
                checked_identity[key] = _string(identity[key], f"identity.{key}")
                total_text += len(checked_identity[key])
        normalized["identity"] = checked_identity

    if "personality" in profile:
        personality = _mapping(profile["personality"], "personality")
        string_fields = {"summary", "communication_style"}
        list_fields = {
            "traits", "values", "behavioral_tendencies", "preferences", "likes",
            "dislikes", "boundaries", "custom_instructions",
        }
        scalar_fields = {"affection", "assertiveness", "humor", "teasing", "sarcasm"}
        _keys(
            personality,
            required=set(),
            optional=string_fields | list_fields | scalar_fields,
            label="personality",
        )
        checked_personality = {}
        for key, value in personality.items():
            if key in string_fields:
                checked_personality[key] = _string(value, f"personality.{key}")
                total_text += len(checked_personality[key])
            elif key in list_fields:
                checked_personality[key] = _string_list(value, f"personality.{key}")
                total_text += sum(len(item) for item in checked_personality[key])
            else:
                checked_personality[key] = _bounded_unit_interval(value, f"personality.{key}")
        normalized["personality"] = checked_personality

    if "prompt" in profile:
        prompt = _mapping(profile["prompt"], "prompt")
        _keys(prompt, required=set(), optional={"instructions"}, label="prompt")
        instructions = _string(
            prompt.get("instructions", ""),
            "prompt.instructions",
            maximum=MAX_PROMPT_INSTRUCTION_CHARS,
        )
        total_text += len(instructions)
        normalized["prompt"] = {"instructions": instructions}

    if total_text > MAX_TOTAL_TEXT_CHARS:
        raise CharacterProfileError("profile text exceeds the total size limit")
    return normalized


def load_profile_selection(global_config_path: str | Path) -> dict[str, Any] | None:
    """Load an explicitly versioned profile selection, or return None for legacy mode.

    A legacy document without ``schema_version`` remains inert. This helper is
    intentionally not called by KuroEngine in Milestone 8.1.
    """
    config_path = Path(global_config_path)
    try:
        selector_stat = config_path.stat()
    except FileNotFoundError:
        try:
            config_path.lstat()
        except FileNotFoundError:
            return None
        except (OSError, RuntimeError) as exc:
            raise CharacterProfileError("selector path is unavailable") from exc
        raise CharacterProfileError("selector path is not a regular file")
    except (OSError, RuntimeError) as exc:
        raise CharacterProfileError("selector path is unavailable") from exc
    if not stat.S_ISREG(selector_stat.st_mode):
        raise CharacterProfileError("selector path is not a regular file")
    document = _read_yaml(config_path, max_bytes=MAX_GLOBAL_FILE_BYTES)
    if "schema_version" not in document:
        return None

    global_config = validate_global_config(document)
    selected_id = global_config["active_profile"]
    result: dict[str, Any] = {"global": global_config, "profile": None}
    if selected_id is None:
        return result

    try:
        config_root = config_path.parent.resolve(strict=True)
        canonical_root = (config_root / global_config["profile_directory"]).resolve(
            strict=True
        )
        canonical_root.relative_to(config_root)
        if not canonical_root.is_dir():
            raise OSError("profile directory is unavailable")
        profile_path = canonical_root / f"{selected_id}.yaml"
        canonical_profile = profile_path.resolve(strict=True)
        canonical_profile.relative_to(canonical_root)
    except (OSError, ValueError, RuntimeError) as exc:
        raise CharacterProfileError("selected profile is missing or outside its profile directory") from exc
    if canonical_profile.suffix.lower() != ".yaml" or not canonical_profile.is_file():
        raise CharacterProfileError("selected profile must be a regular YAML file")
    profile_document = _read_yaml(canonical_profile, max_bytes=MAX_PROFILE_FILE_BYTES)
    result["profile"] = validate_profile(profile_document, expected_id=selected_id)
    return result
