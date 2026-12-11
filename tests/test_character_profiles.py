from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from server.character_profiles import (
    CharacterProfileError,
    MAX_GLOBAL_FILE_BYTES,
    MAX_LIST_ITEM_CHARS,
    MAX_LIST_ITEMS,
    MAX_PROFILE_FILE_BYTES,
    load_profile_selection,
    validate_global_config,
    validate_profile,
    validate_profile_id,
)


def _global_config(active_profile: str | None = "neutral_example") -> dict:
    return {
        "schema_version": 1,
        "active_profile": active_profile,
        "profile_directory": "presets",
        "validation": {
            "unknown_fields": "error",
            "invalid_active_profile": "error",
        },
        "emotion": {"persistence": "none"},
    }


def _profile(profile_id: str = "neutral_example") -> dict:
    return {
        "schema_version": 1,
        "id": profile_id,
        "profile_version": 1,
        "display_name": "Neutral example",
        "identity": {
            "name": "",
            "role": "",
            "background": "",
            "facts": [],
            "boundaries": [],
        },
        "personality": {
            "summary": "",
            "traits": [],
            "values": [],
            "behavioral_tendencies": [],
            "communication_style": "",
            "preferences": [],
            "likes": [],
            "dislikes": [],
            "boundaries": [],
            "custom_instructions": [],
        },
        "prompt": {"instructions": ""},
    }


def _write_selection(
    root: Path, *, active_profile: str | None = "neutral_example"
) -> Path:
    config = root / "character_config.yaml"
    config.write_text(
        yaml.safe_dump(_global_config(active_profile), sort_keys=False)
    )
    presets = root / "presets"
    presets.mkdir(exist_ok=True)
    return config


def test_loads_selected_profile_and_multiple_profile_documents(tmp_path):
    config = _write_selection(tmp_path)
    presets = tmp_path / "presets"
    (presets / "neutral_example.yaml").write_text(
        yaml.safe_dump(_profile("neutral_example"))
    )
    second = _profile("alternate_2")
    second["display_name"] = "Another structural profile"
    (presets / "alternate_2.yaml").write_text(yaml.safe_dump(second))

    selected = load_profile_selection(config)

    assert selected is not None
    assert selected["profile"]["id"] == "neutral_example"
    assert validate_profile(second)["id"] == "alternate_2"

    config.write_text(
        yaml.safe_dump(_global_config("alternate_2"), sort_keys=False)
    )
    alternate_selection = load_profile_selection(config)
    assert alternate_selection is not None
    assert alternate_selection["profile"]["id"] == "alternate_2"


def test_neutral_example_has_no_authored_persona_content():
    root = Path(__file__).parents[1] / "configs"
    profile = validate_profile(
        yaml.safe_load((root / "presets" / "neutral_example.yaml").read_text()),
        expected_id="neutral_example",
    )
    assert profile["identity"]["facts"] == []
    assert profile["identity"]["background"] == ""
    assert profile["personality"]["traits"] == []
    assert profile["prompt"]["instructions"] == ""


def test_versioned_selector_example_loads_its_neutral_profile():
    root = Path(__file__).parents[1] / "configs"
    selected = load_profile_selection(root / "character_config_v1.example.yaml")
    assert selected is not None
    assert selected["global"]["active_profile"] == "neutral_example"
    assert selected["profile"]["id"] == "neutral_example"


def test_legacy_character_config_keeps_profile_mode_disabled(tmp_path):
    legacy = tmp_path / "character_config.yaml"
    legacy.write_text("character:\n  base_personality: default\nvoice:\n  model: legacy\n")
    assert load_profile_selection(legacy) is None


def test_missing_global_config_keeps_profile_mode_disabled(tmp_path):
    assert load_profile_selection(tmp_path / "missing.yaml") is None


def test_global_schema_rejects_missing_required_fields():
    with pytest.raises(CharacterProfileError):
        validate_global_config({"schema_version": 1})


@pytest.mark.parametrize(
    "document",
    [
        {**_global_config(), "extra": True},
        {**_global_config(), "schema_version": True},
        {**_global_config(), "schema_version": 2},
        {**_global_config(), "active_profile": "../outside"},
        {**_global_config(), "profile_directory": "../outside"},
        {**_global_config(), "profile_directory": "presets\\nested"},
        {**_global_config(), "profile_directory": "presets//nested"},
        {**_global_config(), "profile_directory": "C:\\outside"},
        {**_global_config(), "emotion": {"persistence": "unknown"}},
        {**_global_config(), "emotion": {"persistence": []}},
        {**_global_config(), "validation": {"unknown_fields": "ignore", "invalid_active_profile": "error"}},
    ],
)
def test_global_schema_rejects_invalid_fields_and_values(document):
    with pytest.raises(CharacterProfileError):
        validate_global_config(document)


@pytest.mark.parametrize(
    "text",
    ["schema_version: [", "schema_version: 1\nschema_version: 1"],
)
def test_global_yaml_rejects_malformed_and_duplicate_keys(tmp_path, text):
    config = tmp_path / "character_config.yaml"
    config.write_text(text)
    with pytest.raises(CharacterProfileError):
        load_profile_selection(config)


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p.update(extra="not allowed"),
        lambda p: p.update(schema_version=True),
        lambda p: p.update(schema_version=2),
        lambda p: p.update(profile_version=True),
        lambda p: p.update(profile_version=0),
        lambda p: p.update(id="../escape"),
        lambda p: p["personality"].update(unknown_trait=True),
        lambda p: p["personality"].update(affection=True),
        lambda p: p["personality"].update(humor=float("nan")),
        lambda p: p["personality"].update(sarcasm=float("inf")),
        lambda p: p["personality"].update(traits=["x"] * (MAX_LIST_ITEMS + 1)),
        lambda p: p["personality"].update(traits=["x" * (MAX_LIST_ITEM_CHARS + 1)]),
        lambda p: p["prompt"].update(instructions="x" * 8193),
        lambda p: p["identity"].update(name="x" * 4097),
        lambda p: p["identity"].update(background=1),
    ],
)
def test_profile_validation_rejects_unknown_types_and_bounds(change):
    profile = _profile()
    change(profile)
    with pytest.raises(CharacterProfileError):
        validate_profile(profile)


def test_identity_background_is_separate_from_discrete_facts():
    profile = _profile()
    profile["identity"]["background"] = "Authored background text."
    profile["identity"]["facts"] = ["A discrete authored fact."]

    validated = validate_profile(profile)

    assert validated["identity"]["background"] == "Authored background text."
    assert validated["identity"]["facts"] == ["A discrete authored fact."]


@pytest.mark.parametrize("length", [128, 129])
def test_display_name_length_boundary(length):
    profile = _profile()
    profile["display_name"] = "x" * length
    if length == 128:
        assert validate_profile(profile)["display_name"] == "x" * 128
    else:
        with pytest.raises(CharacterProfileError):
            validate_profile(profile)


def test_profile_id_length_boundary():
    valid_id = "a" + ("_" * 62) + "z"
    assert len(valid_id) == 64
    assert validate_profile_id(valid_id) == valid_id
    with pytest.raises(CharacterProfileError):
        validate_profile_id(valid_id + "a")


def test_string_and_list_boundaries_accept_maximum_individual_values():
    profile = _profile()
    profile["identity"]["background"] = "b" * 4096
    profile["personality"]["traits"] = ["x"] * MAX_LIST_ITEMS
    profile["personality"]["values"] = ["v" * MAX_LIST_ITEM_CHARS]

    validated = validate_profile(profile)

    assert len(validated["identity"]["background"]) == 4096
    assert len(validated["personality"]["traits"]) == MAX_LIST_ITEMS
    assert len(validated["personality"]["values"][0]) == MAX_LIST_ITEM_CHARS


def test_profile_yaml_rejects_duplicate_keys(tmp_path):
    config = _write_selection(tmp_path)
    (tmp_path / "presets" / "neutral_example.yaml").write_text(
        "schema_version: 1\nid: neutral_example\nid: neutral_example\n"
    )
    with pytest.raises(CharacterProfileError, match="duplicate YAML key"):
        load_profile_selection(config)


def test_malformed_utf8_is_rejected(tmp_path):
    config = tmp_path / "character_config.yaml"
    config.write_bytes(b"schema_version: 1\ninvalid: \xff")
    with pytest.raises(CharacterProfileError, match="malformed YAML"):
        load_profile_selection(config)


@pytest.mark.parametrize(
    ("filename", "content", "maximum"),
    [
        (
            "character_config.yaml",
            yaml.safe_dump(_global_config()) + "#" + ("x" * MAX_GLOBAL_FILE_BYTES),
            MAX_GLOBAL_FILE_BYTES,
        ),
    ],
)
def test_global_file_size_limit_is_enforced(tmp_path, filename, content, maximum):
    config = tmp_path / filename
    config.write_text(content)
    assert len(config.read_bytes()) > maximum
    with pytest.raises(CharacterProfileError, match="size limit"):
        load_profile_selection(config)


@pytest.mark.parametrize("target_kind", ["global", "profile"])
def test_oversized_yaml_is_rejected_after_only_bounded_read(
    tmp_path, monkeypatch, target_kind
):
    config = _write_selection(tmp_path)
    if target_kind == "global":
        target = config
        maximum = MAX_GLOBAL_FILE_BYTES
        target.write_bytes(
            yaml.safe_dump(_global_config()).encode() + b"\n#" + b"x" * maximum
        )
    else:
        target = tmp_path / "presets" / "neutral_example.yaml"
        maximum = MAX_PROFILE_FILE_BYTES
        target.write_bytes(yaml.safe_dump(_profile()).encode() + b"\n#" + b"x" * maximum)

    original_open = Path.open
    requested_sizes = []
    returned_sizes = []

    class ReadTracker:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def read(self, size=-1):
            requested_sizes.append(size)
            data = self.stream.read(size)
            returned_sizes.append(len(data))
            return data

    def tracked_open(path, mode="r", *args, **kwargs):
        stream = original_open(path, mode, *args, **kwargs)
        if path == target:
            return ReadTracker(stream)
        return stream

    monkeypatch.setattr(Path, "open", tracked_open)

    with pytest.raises(CharacterProfileError, match="size limit"):
        load_profile_selection(config)

    assert requested_sizes == [maximum + 1]
    assert returned_sizes == [maximum + 1]


def test_profile_file_size_limit_is_enforced(tmp_path):
    config = _write_selection(tmp_path)
    profile_path = tmp_path / "presets" / "neutral_example.yaml"
    profile_path.write_text(
        yaml.safe_dump(_profile()) + "\n#" + ("x" * MAX_PROFILE_FILE_BYTES)
    )
    assert len(profile_path.read_bytes()) > MAX_PROFILE_FILE_BYTES
    with pytest.raises(CharacterProfileError, match="size limit"):
        load_profile_selection(config)


def test_total_profile_text_limit_is_enforced():
    profile = _profile()
    profile["identity"]["name"] = "n" * 4096
    profile["personality"]["summary"] = "s" * 4096
    profile["personality"]["communication_style"] = "c" * 4096
    profile["prompt"]["instructions"] = "i" * 4096
    with pytest.raises(CharacterProfileError, match="total size limit"):
        validate_profile(profile)


def test_selection_rejects_missing_profile_and_mismatched_id(tmp_path):
    config = _write_selection(tmp_path)
    profile_path = tmp_path / "presets" / "neutral_example.yaml"
    with pytest.raises(CharacterProfileError):
        load_profile_selection(config)

    profile_path.write_text(yaml.safe_dump(_profile("other_profile")))
    with pytest.raises(CharacterProfileError, match="does not match"):
        load_profile_selection(config)


def test_profile_schema_rejects_missing_required_fields():
    with pytest.raises(CharacterProfileError):
        validate_profile({"schema_version": 1, "id": "missing_fields"})


@pytest.mark.parametrize(
    "profile_id", ["../x", "a/b", "a\\b", ".", "..", "UPPER", "con", "nul"]
)
def test_selection_rejects_unsafe_profile_ids(tmp_path, profile_id):
    with pytest.raises(CharacterProfileError):
        validate_global_config(_global_config(profile_id))


def test_profile_directory_symlink_escape_is_rejected_when_supported(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "root"
    root.mkdir()
    config = root / "character_config.yaml"
    config.write_text(yaml.safe_dump(_global_config()))
    try:
        (root / "presets").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"directory symlink creation unavailable: {exc}")
    (outside / "neutral_example.yaml").write_text(yaml.safe_dump(_profile()))

    with pytest.raises(CharacterProfileError):
        load_profile_selection(config)


def test_profile_file_symlink_escape_is_rejected_when_supported(tmp_path):
    config = _write_selection(tmp_path)
    outside = tmp_path / "outside.yaml"
    outside.write_text(yaml.safe_dump(_profile()))
    profile_path = tmp_path / "presets" / "neutral_example.yaml"
    try:
        profile_path.symlink_to(outside)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"file symlink creation unavailable: {exc}")

    with pytest.raises(CharacterProfileError):
        load_profile_selection(config)


def test_profile_resolution_runtime_error_is_normalized(tmp_path, monkeypatch):
    config = _write_selection(tmp_path)
    (tmp_path / "presets" / "neutral_example.yaml").write_text(
        yaml.safe_dump(_profile())
    )
    original_resolve = Path.resolve

    def raise_loop_for_profile(path, strict=False):
        if path.name == "neutral_example.yaml":
            raise RuntimeError("symlink loop")
        return original_resolve(path, strict=strict)

    monkeypatch.setattr(Path, "resolve", raise_loop_for_profile)

    with pytest.raises(CharacterProfileError, match="outside its profile directory"):
        load_profile_selection(config)


def test_profile_symlink_loop_is_rejected_when_supported(tmp_path):
    config = _write_selection(tmp_path)
    profile_path = tmp_path / "presets" / "neutral_example.yaml"
    try:
        profile_path.symlink_to(profile_path)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink-loop creation unavailable: {exc}")

    with pytest.raises(CharacterProfileError):
        load_profile_selection(config)


def test_existing_directory_is_not_treated_as_missing_selector(tmp_path):
    with pytest.raises(CharacterProfileError, match="not a regular file"):
        load_profile_selection(tmp_path)


def test_selector_stat_failure_is_reported(tmp_path, monkeypatch):
    config = tmp_path / "character_config.yaml"
    config.write_text(yaml.safe_dump(_global_config()))
    original_stat = Path.stat

    def deny_selector_stat(path, *args, **kwargs):
        if path == config:
            raise PermissionError("denied")
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", deny_selector_stat)
    with pytest.raises(CharacterProfileError, match="selector path is unavailable"):
        load_profile_selection(config)


def test_dangling_selector_symlink_is_invalid_when_supported(tmp_path):
    selector = tmp_path / "character_config.yaml"
    try:
        selector.symlink_to(tmp_path / "missing-target.yaml")
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation unavailable: {exc}")
    with pytest.raises(CharacterProfileError, match="not a regular file"):
        load_profile_selection(selector)


def test_disabled_profile_selection_validates_policy_without_loading_profile(tmp_path):
    config = _write_selection(tmp_path, active_profile=None)
    selected = load_profile_selection(config)
    assert selected == {"global": validate_global_config(_global_config(None)), "profile": None}
