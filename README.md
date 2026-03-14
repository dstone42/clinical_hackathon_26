# Clinical Hackathon 26

Chat-first Streamlit app for pulling EHR/FHIR data with the PhenoML Python SDK.

## What it does

- Uses a single hard-coded PhenoML API key
- Starts on a chat interface instead of a login screen
- Treats natural-language prompts as cohort requests when loading data
- Uses `client.tools.analyze_cohort(...)` to retrieve cohort patient IDs directly
- Enriches those IDs by calling `Patient/<id>/$everything` for each patient
- Shows the returned patient list, enrichment fetch status, charts, and summaries for the current cohort

## Setup

1. Put your PhenoML API key in `clinical_hackathon_26/phenoml_client.py` by replacing `PHENOML_API_KEY`.
2. Start the app:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/streamlit run app.py
```

## Notes

- The SDK surface used here was verified against `phenoml==9.1.0`.
- The app now uses `client.tools.analyze_cohort(...)`, whose response model includes `patientIds` and `patientCount`.
- After the cohort step, the app runs `Patient/<id>/$everything` for each returned patient ID, then merges the returned resources into one working bundle for analytics and summary generation.
