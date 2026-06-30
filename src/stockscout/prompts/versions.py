"""Prompt version registry — tracks all NLP prompts for LangFuse observability.

When a prompt is updated, both old and new versions run in parallel for one
batch cycle to detect regressions. Each prompt has a version, eval dataset,
and LangFuse prompt name.
"""

PROMPT_VERSIONS = {
    "transcript_analysis": {
        "version": "1.0.0",
        "last_updated": "2026-06-29",
        "langfuse_prompt_name": "stockscout-transcript-analysis",
        "eval_dataset": "evals/transcript_signals_v1.json",
    },
    "entity_extraction": {
        "version": "1.0.0",
        "last_updated": "2026-06-29",
        "langfuse_prompt_name": "stockscout-entity-extraction",
        "eval_dataset": "evals/entity_extraction_v1.json",
    },
    "layer_classification": {
        "version": "1.0.0",
        "last_updated": "2026-06-29",
        "langfuse_prompt_name": "stockscout-layer-classification",
        "eval_dataset": "evals/layer_classification_v1.json",
    },
    "intent_classification": {
        "version": "1.0.0",
        "last_updated": "2026-06-29",
        "langfuse_prompt_name": "stockscout-intent-classification",
        "eval_dataset": "evals/intent_parsing_v1.json",
    },
}


def get_version(prompt_name: str) -> str:
    """Get the current version string for a prompt."""
    return PROMPT_VERSIONS.get(prompt_name, {}).get("version", "unknown")
