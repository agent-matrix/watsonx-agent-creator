# Offline watsonx configuration

Use agent_creator.offline_mapping.map_reviewed with the reviewed solution,
the generated LM-041 files and its handoff scope. Supply a separate OwnerReview
and explicit provider reference names. This module imports no SDK, dotenv,
generation or deployment code. The ordinary generator and template stay intact.

The configuration preserves the exact approved model identifier and names
WATSONX_APIKEY, WATSONX_URL and PROJECT_ID without reading values. The exported
runtime still expects an OpenAI-compatible provider. A compatible endpoint,
provider availability and authorization require separate owner review.
Deployment stays disabled. Tool templates operate on isolated local inputs
only. A mismatch raises Unsupported with field categories, without payloads.

Run `python -m pytest -q tests/test_watsonx_mapping.py`. The paired CI job builds
the reviewed example through LM-023, LM-024, LM-025 and LM-041 in a clean
environment. The existing Poetry distribution shares its name with the upstream
generator, so the test imports this checkout by path and installs only the
upstream engine package. No provider request, generated source execution,
credential loading or deployment is required. Discard the mapping to roll back.
