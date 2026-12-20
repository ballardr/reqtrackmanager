"""
Module: services.configuration_setting_values

The value rules of a project setting a governance profile can require (`ProjectConfigurationSetting`): checking a value
against what the setting accepts, combining the values of several sources, judging whether a project's value meets a
requirement and working out what to write when applying one.

Responsibilities:
- `normalise`: a requested value as the setting's canonical value, or the reason it is not one.
- `combine`: several sources' values as one, so no source relaxes another.
- `satisfies`: whether a project's value meets a requirement.
- `value_to_write`: the smallest change that makes a project meet a requirement.

Design decisions:
- Three value types cover the registered settings: a choice, a set and a mapping. Their combination rules follow the type:
  an ordered choice takes the stricter value; a set takes the union; an unordered choice, and each entry of a mapping,
  takes the first source (the caller passes sources strongest first: an Enforced profile, then by name).
- A requirement is met by a value at least as strict (an ordered choice), a superset (a set) or a mapping holding the
  required entries, so a project that already does more is never reported and applying never weakens it.
- Functions are pure: no database access, so the rules are the same wherever they are asked.

Dependencies: `modules.seams`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.modules.seams import ProjectConfigurationSetting, SettingKey

#: The longest text a mapping entry without a list of choices accepts.
MAX_TEXT_LENGTH = 100
#: The most entries a set or mapping holds.
MAX_ENTRIES = 50


class InvalidSettingValue(ValueError):
    """A value the setting does not accept; the message says why in formal words."""


def _text(value: Any, what: str) -> str:
    """`value` as non-empty text within the limit, else the reason it is not."""
    if not isinstance(value, str) or not value.strip():
        raise InvalidSettingValue(f"{what} needs a value.")
    if len(value) > MAX_TEXT_LENGTH:
        raise InvalidSettingValue(f"{what} is at most {MAX_TEXT_LENGTH} characters.")
    return value


def normalise(
    setting: ProjectConfigurationSetting, value: Any, order: Sequence[str], keys: Sequence[SettingKey] = (),
) -> Any:
    """A requested value as the setting's canonical value.

    Args:
        setting: The setting.
        value: The value as received: text for a choice, a list for a set, a mapping for a mapping.
        order: The accepted values of a choice or set, weakest first when the setting is ordered.
        keys: The entries a mapping setting accepts.

    Returns:
        The text, the list of members in `order` or the mapping with its entries in key order.

    Raises:
        InvalidSettingValue: When the value is the wrong shape, names something the setting does not accept, repeats a
            member or is empty.
    """
    if setting.value_type == "choice":
        if not isinstance(value, str) or value not in order:
            raise InvalidSettingValue(f"{setting.name} does not accept that value.")
        return value
    if setting.value_type == "set":
        if not isinstance(value, list | tuple) or not value or len(value) > MAX_ENTRIES:
            raise InvalidSettingValue(f"{setting.name} needs a list of values.")
        if len(set(value)) != len(value):
            raise InvalidSettingValue(f"{setting.name} names a value more than once.")
        if any(not isinstance(member, str) or member not in order for member in value):
            raise InvalidSettingValue(f"{setting.name} does not accept one of those values.")
        return [member for member in order if member in value]
    if not isinstance(value, Mapping) or not value or len(value) > MAX_ENTRIES:
        raise InvalidSettingValue(f"{setting.name} needs at least one entry.")
    known = {entry.key: entry for entry in keys}
    result: dict[str, str] = {}
    for entry_key in known:
        if entry_key not in value:
            continue
        entry = known[entry_key]
        text = value[entry_key]
        if entry.choices:
            if text not in {choice.value for choice in entry.choices}:
                raise InvalidSettingValue(f"{entry.label} does not accept that value.")
            result[entry_key] = text
        else:
            result[entry_key] = _text(text, entry.label).strip()
    if len(result) != len(value):
        raise InvalidSettingValue(f"{setting.name} names an entry it does not have.")
    return result


def _rank(order: Sequence[str], value: Any) -> int:
    """The position of `value` in `order` (weakest first); a value not in it ranks below every member."""
    return order.index(value) if isinstance(value, str) and value in order else -1


def combine(setting: ProjectConfigurationSetting, values: Sequence[Any], order: Sequence[str]) -> Any:
    """Several sources' values as one.

    Args:
        setting: The setting.
        values: One value per source, strongest source first; never empty.
        order: The accepted values of a choice or set, weakest first when the setting is ordered.

    Returns:
        The stricter value (an ordered choice), the first (an unordered choice), the union in `order` (a set) or the
        mapping that takes each entry from the first source that names it.
    """
    if setting.value_type == "choice":
        if setting.ordered:
            return max(values, key=lambda value: _rank(order, value))
        return values[0]
    if setting.value_type == "set":
        merged = {member for value in values for member in value}
        return [member for member in order if member in merged]
    merged_map: dict[str, Any] = {}
    for value in values:
        for entry_key, text in value.items():
            merged_map.setdefault(entry_key, text)
    return merged_map


def satisfies(setting: ProjectConfigurationSetting, current: Any, wanted: Any, order: Sequence[str]) -> bool:
    """Whether a project's `current` value meets the requirement `wanted`.

    Args:
        setting: The setting.
        current: The project's value, `None` when nothing is chosen.
        wanted: The required value.
        order: The accepted values of a choice or set, weakest first when the setting is ordered.
    """
    if setting.value_type == "choice":
        if setting.ordered:
            return _rank(order, current) >= _rank(order, wanted) >= 0
        return current == wanted
    if setting.value_type == "set":
        return set(wanted) <= set(current or ())
    return all((current or {}).get(entry_key) == text for entry_key, text in wanted.items())


def value_to_write(setting: ProjectConfigurationSetting, current: Any, wanted: Any, order: Sequence[str]) -> Any:
    """The value to store so the project meets `wanted`, keeping whatever it already has that does not conflict.

    Args:
        setting: The setting.
        current: The project's value, `None` when nothing is chosen.
        wanted: The required value.
        order: The accepted values of a choice or set, weakest first when the setting is ordered.

    Returns:
        `wanted` for a choice; the union of the two for a set; the project's mapping with the required entries set.
    """
    if setting.value_type == "choice":
        return current if satisfies(setting, current, wanted, order) else wanted
    if setting.value_type == "set":
        merged = set(current or ()) | set(wanted)
        return [member for member in order if member in merged]
    return {**(current or {}), **wanted}


def describe(setting: ProjectConfigurationSetting, value: Any, labels: Mapping[str, str]) -> str:
    """A value in words for a message: choice labels, a comma-joined set or `entry: value` pairs.

    Args:
        setting: The setting.
        value: The value; `None` reads as "not chosen".
        labels: Display names of the accepted values (a mapping setting's entry keys too).
    """
    if value is None or value == [] or value == {}:
        return "not chosen"
    if setting.value_type == "choice":
        return labels.get(value, str(value))
    if setting.value_type == "set":
        return ", ".join(labels.get(member, str(member)) for member in value)
    return ", ".join(f"{labels.get(entry_key, entry_key)}: {labels.get(text, text)}" for entry_key, text in value.items())
