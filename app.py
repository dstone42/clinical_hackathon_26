from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from clinical_hackathon_26.analytics import resource_mix_frame, resources_to_frame, timeline_frame, top_codes_frame
from clinical_hackathon_26.phenoml_client import (
    PHENOML_API_KEY,
    analyze_cohort,
    create_client,
    create_summary,
    list_fhir_providers,
)


DATA_REQUEST_HINTS = (
    "find",
    "get",
    "load",
    "pull",
    "retrieve",
    "show me",
    "patients",
    "cohort",
    "with",
    "who have",
)
SUMMARY_HINTS = (
    "summarize",
    "summary",
    "what data",
    "what do we have",
    "overview",
    "describe",
    "analyze",
    "analytics",
    "chart",
    "visualize",
)
DEFAULT_FHIR_PROVIDER_ID = "sandbox"


def ensure_state() -> None:
    st.session_state.setdefault("client", None)
    st.session_state.setdefault("provider_options", [])
    st.session_state.setdefault("provider_id", DEFAULT_FHIR_PROVIDER_ID)
    st.session_state.setdefault("messages", [])
    st.session_state.setdefault("resources", [])
    st.session_state.setdefault("fhir_payload", None)
    st.session_state.setdefault("cohort_result", None)
    st.session_state.setdefault("cohort_fetch_result", None)


def initialize_client() -> None:
    if st.session_state["client"] is not None:
        return
    client = create_client()
    providers = list_fhir_providers(client)
    st.session_state["client"] = client
    st.session_state["provider_options"] = providers
    if providers and not st.session_state["provider_id"]:
        first_id = providers[0].get("id") or ""
        st.session_state["provider_id"] = first_id


def selected_provider_label() -> str:
    provider_id = st.session_state["provider_id"]
    for provider in st.session_state["provider_options"]:
        if provider.get("id") == provider_id:
            return provider.get("name") or provider_id
    return provider_id or "Not set"


def require_provider_id() -> str:
    provider_id = st.session_state["provider_id"].strip()
    if not provider_id:
        raise ValueError("Set a FHIR provider ID in the sidebar first.")
    return provider_id


def add_message(role: str, content: str) -> None:
    st.session_state["messages"].append({"role": role, "content": content})


def describe_current_data(resources: list[dict[str, Any]]) -> str:
    if not resources:
        return "No data is loaded yet. Ask for a cohort, for example: `female patients over 65 with diabetes`."

    mix = resource_mix_frame(resources)
    codes = top_codes_frame(resources, limit=5)
    timeline = timeline_frame(resources)

    lines = [
        f"Loaded {len(resources)} unique resources across {mix['resourceType'].nunique() if not mix.empty else 0} resource types.",
    ]
    if not mix.empty:
        top_types = ", ".join(f"{row.resourceType}: {row.count}" for row in mix.itertuples(index=False))
        lines.append(f"Resource mix: {top_types}.")
    if not codes.empty:
        top_codes = ", ".join(f"{row.code_display} ({row.count})" for row in codes.itertuples(index=False))
        lines.append(f"Top coded concepts: {top_codes}.")
    if not timeline.empty:
        lines.append(f"Timeline spans {timeline['event_day'].min()} to {timeline['event_day'].max()}.")
    lines.append("Use the tables below for cohort details, or ask for another cohort to replace the current dataset.")
    return "\n".join(lines)


def cohort_fetch_response(fetch_result: dict[str, Any], cohort_result: dict[str, Any]) -> str:
    patient_ids = fetch_result["patient_ids"]
    resources = fetch_result["resources"]
    fetches = fetch_result["fetches"]
    mix = resource_mix_frame(resources)
    patient_count = cohort_result.get("patientCount")
    failed_fetches = sum(1 for fetch in fetches if fetch.get("error"))

    lines = [
        cohort_result.get("message") or "Cohort criteria analyzed.",
        f"Cohort returned {patient_count if patient_count is not None else len(patient_ids)} patient(s).",
        f"Enrichment loaded {len(resources)} total resource(s) across {mix['resourceType'].nunique() if not mix.empty else 0} resource type(s).",
    ]
    if patient_ids:
        preview = ", ".join(patient_ids[:10])
        suffix = " ..." if len(patient_ids) > 10 else ""
        lines.append(f"First patient IDs: {preview}{suffix}")
    if failed_fetches:
        lines.append(f"{failed_fetches} enrichment request(s) failed. Check the fetch table below.")
    if not mix.empty:
        lines.append(
            "Current resource mix: "
            + ", ".join(f"{row.resourceType}: {row.count}" for row in mix.itertuples(index=False))
            + "."
        )
    lines.append(
        "This flow uses `client.tools.analyze_cohort(...)` for the cohort, then calls `Patient/<id>/$everything` for each returned patient ID."
    )
    return "\n".join(lines)


def should_fetch_data(prompt: str, has_data: bool) -> bool:
    prompt_lower = prompt.lower()
    if not has_data:
        return True
    return any(hint in prompt_lower for hint in DATA_REQUEST_HINTS) and not any(
        hint in prompt_lower for hint in ("summary", "summarize", "what data", "overview")
    )


def maybe_generate_summary(prompt: str) -> str | None:
    prompt_lower = prompt.lower()
    if "ips" not in prompt_lower and "summary" not in prompt_lower and "summarize" not in prompt_lower:
        return None
    payload = st.session_state["fhir_payload"]
    if not payload:
        return None

    mode = "ips" if "ips" in prompt_lower else "flatten"
    result = create_summary(st.session_state["client"], fhir_payload=payload, mode=mode)
    summary_text = result.get("summary") or "Summary endpoint returned no summary text."
    return f"Generated `{mode}` summary:\n\n{summary_text}"


def answer_prompt(prompt: str) -> str:
    client = st.session_state["client"]
    resources = st.session_state["resources"]

    if should_fetch_data(prompt, bool(resources)):
        fetch_result = analyze_cohort(
            client,
            text=prompt,
            provider=require_provider_id(),
        )
        cohort_result = fetch_result["cohort"]
        st.session_state["cohort_result"] = cohort_result
        st.session_state["cohort_fetch_result"] = fetch_result
        st.session_state["resources"] = fetch_result["resources"]
        st.session_state["fhir_payload"] = fetch_result["bundle"]
        return cohort_fetch_response(fetch_result, cohort_result)

    summary_response = maybe_generate_summary(prompt)
    if summary_response:
        return summary_response

    prompt_lower = prompt.lower()
    if any(hint in prompt_lower for hint in SUMMARY_HINTS):
        return describe_current_data(resources)

    if resources:
        return (
            describe_current_data(resources)
            + "\n\nIf you want a new cohort, ask in natural language and I will run the cohort endpoint to fetch more data."
        )
    return "No data is loaded yet. Ask for a cohort in natural language and I will retrieve it through PhenoML."


def render_sidebar() -> None:
    providers = st.session_state["provider_options"]
    provider_lookup = {
        f"{provider.get('name', 'Unnamed provider')} ({provider.get('id', 'no-id')})": provider.get("id", "")
        for provider in providers
    }

    with st.sidebar:
        st.header("Data Source")
        st.caption("The app uses a fixed API key from the codebase and calls `tools.analyze_cohort(...)` against this provider.")
        if provider_lookup:
            current_id = st.session_state["provider_id"]
            labels = list(provider_lookup.keys())
            current_index = None
            for index, label in enumerate(labels):
                if provider_lookup[label] == current_id:
                    current_index = index
                    break
            if current_index is None:
                current_index = 0
            selected_label = st.selectbox("FHIR provider", options=labels, index=current_index)
            st.session_state["provider_id"] = provider_lookup[selected_label]

        st.session_state["provider_id"] = st.text_input("Provider ID override", value=st.session_state["provider_id"])
        if st.button("Clear loaded data", use_container_width=True):
            st.session_state["resources"] = []
            st.session_state["fhir_payload"] = None
            st.session_state["cohort_result"] = None
            st.session_state["cohort_fetch_result"] = None
            st.session_state["messages"] = []
            st.rerun()

        st.divider()
        st.metric("Current provider", selected_provider_label())
        st.metric("Loaded resources", len(st.session_state["resources"]))
        st.metric("API key configured", "Yes" if "PASTE_YOUR_PHENOML_API_KEY_HERE" not in PHENOML_API_KEY else "No")


def render_chat() -> None:
    st.subheader("Cohort Chat")
    st.caption("Ask for a cohort to load data, or ask what is in the currently loaded dataset.")

    if not st.session_state["messages"]:
        add_message(
            "assistant",
            "Ask for a cohort such as `female patients over 65 with diabetes`, or ask `what data do we have?` after data is loaded.",
        )

    for message in st.session_state["messages"]:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    prompt = st.chat_input("Ask for data or ask about the current dataset")
    if not prompt:
        return

    add_message("user", prompt)
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Thinking"):
            try:
                reply = answer_prompt(prompt)
            except Exception as exc:  # noqa: BLE001
                reply = f"Request failed: {exc}"
        st.markdown(reply)
    add_message("assistant", reply)


def render_loaded_data() -> None:
    resources = st.session_state["resources"]
    if not resources:
        return

    st.subheader("Loaded Dataset")
    frame = resources_to_frame(resources)
    resource_counts = resource_mix_frame(resources)
    codes = top_codes_frame(resources)
    timeline = timeline_frame(resources)

    metric_cols = st.columns(3)
    metric_cols[0].metric("Resources", len(resources))
    metric_cols[1].metric("Resource types", int(resource_counts["resourceType"].nunique()) if not resource_counts.empty else 0)
    metric_cols[2].metric("Table rows", len(frame))

    chart_cols = st.columns(2)
    with chart_cols[0]:
        if not resource_counts.empty:
            st.plotly_chart(
                px.bar(resource_counts, x="resourceType", y="count", title="Resource mix"),
                use_container_width=True,
            )
    with chart_cols[1]:
        if not codes.empty:
            st.plotly_chart(
                px.bar(
                    codes,
                    x="count",
                    y="code_display",
                    color="resourceType",
                    orientation="h",
                    title="Top coded concepts",
                ),
                use_container_width=True,
            )

    if not timeline.empty:
        st.plotly_chart(
            px.line(timeline, x="event_day", y="count", color="resourceType", markers=True, title="Event timeline"),
            use_container_width=True,
        )

    if st.session_state["cohort_fetch_result"]:
        cohort_payload = st.session_state["cohort_fetch_result"]["cohort"]
        patient_ids = st.session_state["cohort_fetch_result"]["patient_ids"]
        fetch_rows = st.session_state["cohort_fetch_result"]["fetches"]
        st.markdown("**Cohort result**")
        st.write(f"Patient count: {cohort_payload.get('patientCount', len(patient_ids))}")
        if patient_ids:
            st.dataframe(pd.DataFrame({"patient_id": patient_ids}), use_container_width=True, hide_index=True)
        queries = cohort_payload.get("queries") or []
        if queries:
            st.markdown("**Cohort query concepts**")
            st.dataframe(pd.DataFrame(queries), use_container_width=True, hide_index=True)
        if fetch_rows:
            st.markdown("**Patient `$everything` fetches**")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "patient_id": row.get("patient_id"),
                            "resources_found": row.get("resources_found"),
                            "bundle_total": row.get("bundle_total"),
                            "error": row.get("error"),
                        }
                        for row in fetch_rows
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )

    st.markdown("**Flattened resource table**")
    st.dataframe(frame, use_container_width=True, hide_index=True)


def main() -> None:
    st.set_page_config(page_title="Clinical Hackathon 26", page_icon=":stethoscope:", layout="wide")
    ensure_state()

    try:
        initialize_client()
    except Exception as exc:  # noqa: BLE001
        st.title("Clinical Hackathon 26")
        st.error(str(exc))
        st.stop()

    render_sidebar()
    st.title("Clinical Hackathon 26")
    st.caption("Chat-first cohort retrieval and lightweight analytics powered by PhenoML.")
    render_chat()
    render_loaded_data()


if __name__ == "__main__":
    main()
