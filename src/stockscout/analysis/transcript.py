"""LLM-powered transcript analysis — extracts Signals 2 & 4 via LiteLLM.

Sends earnings transcripts to the configured LLM with the transcript analysis
system prompt, validates the response against anti-hallucination rules,
and returns structured Signal objects.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any

import litellm

from stockscout.core.models import Signal, SignalType
from stockscout.prompts.transcript_analysis import get_transcript_prompt
from stockscout.prompts.versions import get_version
from stockscout.config.settings import get_settings

NLP_SEM = asyncio.Semaphore(5)  # Max 5 concurrent LLM calls
COST_BUDGET_USD = 5.00

_prompt_version = get_version("transcript_analysis")


class BudgetExceededError(Exception):
    """Raised when LLM cost budget is exceeded during a run."""


class CostTracker:
    """Tracks cumulative LLM cost during a pipeline run."""

    def __init__(self):
        self.total: float = 0.0
        self.calls: int = 0

    def add(self, response: Any) -> None:
        """Add cost from a LiteLLM response."""
        try:
            cost = litellm.completion_cost(completion_response=response)
            if cost:
                self.total += cost
        except Exception:
            pass
        self.calls += 1


def _validate_excerpt(transcript_text: str, excerpt: str) -> bool:
    """Verify that excerpt is a verbatim substring of the transcript.

    Per anti-hallucination rule 1: extracted text must be a direct substring.
    Normalises whitespace to handle minor formatting differences.
    """
    if not excerpt:
        return False

    def _normalise(s: str) -> str:
        import re
        s = re.sub(r'[^a-zA-Z0-9\s]', '', s)
        return " ".join(s.split())


    normalised_transcript = _normalise(transcript_text)
    normalised_excerpt = _normalise(excerpt)

    return normalised_excerpt in normalised_transcript


def _parse_signals(
    response_data: dict,
    ticker: str,
    source_document: str,
) -> list[Signal]:
    """Parse LLM response into Signal objects with validation."""
    signals: list[Signal] = []
    raw_signals = response_data.get("signals", [])

    for item in raw_signals:
        signal_type_str = item.get("signal_type", "")
        score = item.get("score", 0)
        excerpt = item.get("source_excerpt", "")
        confidence = item.get("confidence", 0.0)
        context = item.get("context", "")
        mentioned_ticker = item.get("mentioned_ticker", "")

        # Map to SignalType
        if signal_type_str == "hyperscaler_mention":
            sig_type = SignalType.HYPERSCALER_MENTION
        elif signal_type_str == "bottleneck_detected":
            sig_type = SignalType.BOTTLENECK_DETECTED
        else:
            continue

        # The signal is attributed to the mentioned company (not the filing company)
        signal_ticker = mentioned_ticker.upper() if mentioned_ticker else ticker

        signals.append(Signal(
            signal_type=sig_type,
            ticker=signal_ticker,
            detected_at=datetime.now(),
            source_document=source_document,
            source_excerpt=excerpt,
            confidence=max(0.0, min(1.0, confidence)),
            metadata={
                "score": score,
                "context": context,
                "prompt_version": _prompt_version,
                "source_company": ticker,
            },
        ))

    return signals


async def analyze_transcript(
    ticker: str,
    transcript_text: str,
    source_document: str,
    cost_tracker: CostTracker | None = None,
    model: str | None = None,
    target_companies: list[str] | None = None,
) -> list[Signal]:
    """Analyze a single earnings transcript/filing for Signals 2 & 4.

    Args:
        ticker: Stock ticker for the company whose filing we're analyzing
        transcript_text: Raw filing text (10-Q, 8-K, or transcript)
        source_document: Filing ID or URL for provenance
        cost_tracker: Optional shared cost tracker for budget enforcement
        model: Override LLM model (defaults to config setting)
        target_companies: List of "TICKER (Name)" strings to search for in the text

    Returns:
        List of validated Signal objects. Empty if no signals found.
    """
    settings = get_settings()
    model = model or f"anthropic/{settings.llm.model}"
    system_prompt = get_transcript_prompt()

    # Build target companies context for the user message
    target_str = ""
    if target_companies:
        target_str = (
            f"\n\nCompanies to look for in this filing (mention them if found):\n"
            + "\n".join(f"  - {c}" for c in target_companies)
            + "\n\nIf any of these companies or their products are mentioned, "
            f"extract a signal with 'mentioned_ticker' set to that company's ticker.\n"
            f"Also identify any supply chain bottlenecks discussed, even if not "
            f"related to the companies above."
        )

    async with NLP_SEM:
        # Check budget before making the call
        if cost_tracker and cost_tracker.total > COST_BUDGET_USD:
            raise BudgetExceededError(
                f"Run cost ${cost_tracker.total:.2f} exceeds budget ${COST_BUDGET_USD:.2f}"
            )

        try:
            response = await litellm.acompletion(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": (
                        f"Analyze this 10-Q filing from {ticker}. "
                        f"Look for mentions of supply chain companies and bottleneck signals.{target_str}\n\n"
                        f"Filing text:\n\n{transcript_text[:50000]}"
                    )},
                ],
                response_format={"type": "json_object"},
                temperature=0.0,
                max_tokens=3000,
            )

            # Track cost
            if cost_tracker:
                cost_tracker.add(response)

            # Parse response
            content = response.choices[0].message.content

            # Robust JSON extraction — Claude may wrap in markdown or add preamble
            json_str = content
            if "```json" in content:
                json_str = content.split("```json")[1].split("```")[0]
            elif "```" in content:
                json_str = content.split("```")[1].split("```")[0]

            # Try to find JSON object if still not clean
            json_str = json_str.strip()
            if not json_str.startswith("{"):
                start = json_str.find("{")
                end = json_str.rfind("}")
                if start != -1 and end != -1:
                    json_str = json_str[start:end + 1]


            #ßresponse_data = json.loads(content)
            print(f"  [{ticker}] Raw response length: {len(content)}, first 200 chars: {content[:200]}")
            response_data = json.loads(json_str)


            signals = _parse_signals(response_data, ticker, source_document)

            print(f"  [{ticker}] Parsed {len(signals)} signals from LLM")
            if len(signals) == 0:
                print(f"  [{ticker}] LLM returned: {content[:300]}")

            # Validate excerpts against transcript (anti-hallucination)
            valid_signals = [
                s for s in signals
                if _validate_excerpt(transcript_text, s.source_excerpt)
            ]

            rejected = len(signals) - len(valid_signals)
            if rejected > 0:
                print(f"  [{ticker}] {rejected} signals rejected by excerpt validation")
                for s in signals:
                    if s not in valid_signals:
                        print(f"    Rejected excerpt: {s.source_excerpt[:120]}...")

            return valid_signals

        except json.JSONDecodeError:
            print(f"  [{ticker}] Failed to parse LLM response as JSON")
            return []
        except BudgetExceededError:
            raise
        except Exception as e:
            print(f"  [{ticker}] NLP error: {e}")
            return []


async def analyze_transcripts_batch(
    transcripts: list[tuple[str, str, str]],
    cost_tracker: CostTracker | None = None,
    target_companies: list[str] | None = None,
) -> list[Signal]:
    """Analyze multiple transcripts concurrently.

    Args:
        transcripts: List of (ticker, transcript_text, source_document)
        cost_tracker: Shared cost tracker for budget enforcement
        target_companies: List of "TICKER (Name)" strings to search for

    Returns:
        Flat list of all signals from all transcripts.
    """
    tasks = [
        analyze_transcript(ticker, text, source, cost_tracker, target_companies=target_companies)
        for ticker, text, source in transcripts
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    all_signals: list[Signal] = []
    for r in results:
        if isinstance(r, list):
            all_signals.extend(r)
        # BudgetExceededError and other exceptions are silently skipped
        # to avoid killing the entire batch

    return all_signals


def get_mention_score(signals: list[Signal]) -> float:
    """Extract the highest hyperscaler mention score from signals."""
    mention_signals = [
        s for s in signals
        if s.signal_type == SignalType.HYPERSCALER_MENTION
    ]
    if not mention_signals:
        return 0.0
    return max(s.metadata.get("score", 0) for s in mention_signals)


def get_bottleneck_score(signals: list[Signal]) -> float:
    """Extract the highest bottleneck relevance score from signals."""
    bottleneck_signals = [
        s for s in signals
        if s.signal_type == SignalType.BOTTLENECK_DETECTED
    ]
    if not bottleneck_signals:
        return 0.0
    return max(s.metadata.get("score", 0) for s in bottleneck_signals)
