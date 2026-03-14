from __future__ import annotations

from typing import Any
from phenoml import PhenomlClient
from phenoml.fhir import FhirBundle, FhirResource

from .analytics import model_to_dict


PHENOML_BASE_URL = "https://experiment.app.pheno.ml"
PHENOML_API_KEY = "eyJhbGciOiJFUzI1NiIsImtpZCI6InByb2plY3RzL3BoZW5vbWwtY29yZS9sb2NhdGlvbnMvdXMtY2VudHJhbDEva2V5UmluZ3Mvand0LXNpZ25pbmcvY3J5cHRvS2V5cy9leHBlcmltZW50LWp3dC9jcnlwdG9LZXlWZXJzaW9ucy8xIiwidHlwIjoiSldUIn0.eyJpc3MiOiJwaGVub21sLWV4cGVyaW1lbnQiLCJzdWIiOiJremE3ZXNnaDVqYzN0amoiLCJleHAiOjE3NzM2ODY0NTcsImlhdCI6MTc3MzUxMzY1NywidG9rZW5fdmVyc2lvbiI6MSwiYXV0aDBfdXNlcl9pZCI6ImF1dGgwfDY5YjU4ZTBiZDIwNGQ0NTM2OGMzOTM4MyJ9.S_zmMWxivERyVXLZUppd0FmRpNW6kgHCXBbV5vwMCx_YQgoCjvbjU3hxAzAJ-eVwz6W5y87IEjex39ra2gjE_Q"
DEFAULT_EVERYTHING_COUNT = 200


def create_client() -> PhenomlClient:
    api_key = PHENOML_API_KEY.strip()
    if not api_key or "PASTE_YOUR_PHENOML_API_KEY_HERE" in api_key:
        raise ValueError("Update PHENOML_API_KEY in clinical_hackathon_26/phenoml_client.py before running the app.")
    return PhenomlClient(base_url=PHENOML_BASE_URL, token=lambda: api_key)


def list_fhir_providers(client: PhenomlClient) -> list[dict[str, Any]]:
    response = client.fhir_provider.list()
    providers = response.fhir_providers or []
    return [model_to_dict(provider) for provider in providers]


def search_fhir_resources(
    client: PhenomlClient,
    *,
    fhir_provider_id: str,
    fhir_path: str,
    query_parameters: dict[str, str] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    response = client.fhir.search(
        fhir_provider_id=fhir_provider_id,
        fhir_path=fhir_path,
        query_parameters=query_parameters or None,
    )
    payload = model_to_dict(response)
    resources = payload.get("entry", []) if payload.get("resourceType") == "Bundle" else [payload]
    if payload.get("resourceType") == "Bundle":
        resources = [entry.get("resource") for entry in payload.get("entry", []) if entry.get("resource")]
    return payload, [resource for resource in resources if isinstance(resource, dict)]


def enrich_cohort_resources(
    client: PhenomlClient,
    *,
    provider: str,
    patient_ids: list[str],
    everything_count: int = DEFAULT_EVERYTHING_COUNT,
) -> dict[str, Any]:
    resource_index: dict[tuple[str, str], dict[str, Any]] = {}
    fetches: list[dict[str, Any]] = []

    for patient_id in patient_ids:
        try:
            payload, resources = search_fhir_resources(
                client,
                fhir_provider_id=provider,
                fhir_path=f"Patient/{patient_id}/$everything",
                query_parameters={"_count": str(everything_count)},
            )
            fetches.append(
                {
                    "patient_id": patient_id,
                    "resources_found": len(resources),
                    "error": None,
                    "bundle_total": payload.get("total"),
                }
            )
            for resource in resources:
                key = (resource.get("resourceType", "Unknown"), resource.get("id") or repr(resource))
                resource_index[key] = resource
        except Exception as exc:  # noqa: BLE001
            fetches.append(
                {
                    "patient_id": patient_id,
                    "resources_found": 0,
                    "error": str(exc),
                    "bundle_total": None,
                }
            )

    combined_resources = list(resource_index.values())
    return {
        "fetches": fetches,
        "resources": combined_resources,
        "bundle": build_bundle_from_resources(combined_resources),
    }


def build_bundle_from_resources(resources: list[dict[str, Any]]) -> dict[str, Any]:
    entries = [{"resource": resource} for resource in resources]
    return {"resourceType": "Bundle", "type": "collection", "total": len(resources), "entry": entries}


def analyze_cohort(
    client: PhenomlClient,
    *,
    text: str,
    provider: str,
) -> dict[str, Any]:
    response = client.tools.analyze_cohort(text=text, provider=provider)
    payload = model_to_dict(response)
    patient_ids = payload.get("patientIds") or []
    enrichment = enrich_cohort_resources(client, provider=provider, patient_ids=patient_ids) if patient_ids else {
        "fetches": [],
        "resources": [],
        "bundle": build_bundle_from_resources([]),
    }
    return {
        "cohort": payload,
        "patient_ids": patient_ids,
        "fetches": enrichment["fetches"],
        "resources": enrichment["resources"],
        "bundle": enrichment["bundle"],
    }


def create_summary(client: PhenomlClient, *, fhir_payload: dict[str, Any], mode: str) -> dict[str, Any]:
    resource_type = fhir_payload.get("resourceType")
    if resource_type == "Bundle":
        payload = FhirBundle.model_validate(fhir_payload)
    else:
        payload = FhirResource.model_validate(fhir_payload)
    response = client.summary.create(fhir_resources=payload, mode=mode)
    return model_to_dict(response)
