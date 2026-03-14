from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import pandas as pd


DATE_COLUMNS = (
    "effectiveDateTime",
    "issued",
    "authoredOn",
    "recordedDate",
    "onsetDateTime",
    "performedDateTime",
    "birthDate",
)


def model_to_dict(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(by_alias=True, exclude_none=True)
    if hasattr(value, "dict"):
        return value.dict(by_alias=True, exclude_none=True)
    if isinstance(value, list):
        return [model_to_dict(item) for item in value]
    if isinstance(value, dict):
        return {key: model_to_dict(item) for key, item in value.items()}
    return value


def extract_resources(fhir_response: Any) -> list[dict[str, Any]]:
    payload = model_to_dict(fhir_response)
    if not isinstance(payload, dict):
        return []
    if payload.get("resourceType") == "Bundle":
        entries = payload.get("entry", [])
        resources = [entry.get("resource") for entry in entries if isinstance(entry, dict) and entry.get("resource")]
        return [resource for resource in resources if isinstance(resource, dict)]
    return [payload]


def _display_name(resource: dict[str, Any]) -> str | None:
    resource_type = resource.get("resourceType")
    if resource_type == "Patient":
        names = resource.get("name") or []
        if names:
            first = names[0]
            given = " ".join(first.get("given", []))
            family = first.get("family", "")
            full_name = " ".join(part for part in (given, family) if part).strip()
            if full_name:
                return full_name
    code = resource.get("code") or {}
    codings = code.get("coding") or []
    if codings:
        display = codings[0].get("display")
        if display:
            return display
    return code.get("text") or resource.get("id")


def _extract_code(resource: dict[str, Any]) -> str | None:
    code = resource.get("code") or {}
    codings = code.get("coding") or []
    if codings:
        first = codings[0]
        return first.get("display") or first.get("code")
    return code.get("text")


def _extract_date(resource: dict[str, Any]) -> str | None:
    for column in DATE_COLUMNS:
        value = resource.get(column)
        if isinstance(value, str) and value:
            return value
    return None


def resources_to_frame(resources: Iterable[dict[str, Any]]) -> pd.DataFrame:
    resources = list(resources)
    if not resources:
        return pd.DataFrame()
    frame = pd.json_normalize(resources, sep=".")
    frame["resourceType"] = [resource.get("resourceType") for resource in resources]
    frame["display_name"] = [_display_name(resource) for resource in resources]
    frame["code_display"] = [_extract_code(resource) for resource in resources]
    frame["event_date"] = [_extract_date(resource) for resource in resources]
    return frame


def resource_mix_frame(resources: Iterable[dict[str, Any]]) -> pd.DataFrame:
    frame = resources_to_frame(resources)
    if frame.empty:
        return frame
    return (
        frame.groupby("resourceType", dropna=False)
        .size()
        .reset_index(name="count")
        .sort_values("count", ascending=False)
    )


def top_codes_frame(resources: Iterable[dict[str, Any]], limit: int = 10) -> pd.DataFrame:
    frame = resources_to_frame(resources)
    if frame.empty or "code_display" not in frame:
        return pd.DataFrame()
    filtered = frame.dropna(subset=["code_display"])
    if filtered.empty:
        return pd.DataFrame()
    return (
        filtered.groupby(["resourceType", "code_display"], dropna=False)
        .size()
        .reset_index(name="count")
        .sort_values("count", ascending=False)
        .head(limit)
    )


def timeline_frame(resources: Iterable[dict[str, Any]]) -> pd.DataFrame:
    frame = resources_to_frame(resources)
    if frame.empty or "event_date" not in frame:
        return pd.DataFrame()
    filtered = frame.dropna(subset=["event_date"]).copy()
    if filtered.empty:
        return pd.DataFrame()
    filtered["event_date"] = pd.to_datetime(filtered["event_date"], errors="coerce")
    filtered = filtered.dropna(subset=["event_date"])
    if filtered.empty:
        return pd.DataFrame()
    filtered["event_day"] = filtered["event_date"].dt.date.astype(str)
    return (
        filtered.groupby(["event_day", "resourceType"], dropna=False)
        .size()
        .reset_index(name="count")
        .sort_values("event_day")
    )

