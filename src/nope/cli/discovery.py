from __future__ import annotations

import asyncio
import json
import os
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

import typer
from pydantic import TypeAdapter, ValidationError

from nope.cli._output import emit_json, fail
from nope.config.loader import ConfigurationLoadError, load_settings
from nope.contracts.enums import ATSKind
from nope.contracts.gateway import DestinationProvenance, WebSearchRequest
from nope.contracts.runtime import RuntimeCapabilities
from nope.discovery.sources import load_fixture_snapshot, manual_url_seeds
from nope.parsing import parser_for
from nope.ports.web import WebGateway
from nope.providers.errors import ProviderFailureError, ProviderTimeoutError
from nope.providers.model import (
    AzureCompatibleModelGateway,
    AzureResponsesTransport,
    PinnedHttpsJsonClient,
)
from nope.providers.web import AzureGroundedWebGateway
from nope.security.network_guard import SystemHostResolver, admit_destination

discovery_app = typer.Typer(
    no_args_is_help=True,
    help="Inspect deterministic discovery inputs without fetching public URLs.",
)
_AWARE_DATETIME = TypeAdapter(datetime)
_DISCOVERY_HOSTS = {
    "jobs.ashbyhq.com": ATSKind.ASHBY,
    "job-boards.greenhouse.io": ATSKind.GREENHOUSE,
    "boards.greenhouse.io": ATSKind.GREENHOUSE,
    "jobs.lever.co": ATSKind.LEVER,
}
_ATS_SEARCH_SITES = (
    ("jobs.ashbyhq.com", ATSKind.ASHBY),
    ("job-boards.greenhouse.io", ATSKind.GREENHOUSE),
    ("jobs.lever.co", ATSKind.LEVER),
)
_TARGET_ROLES = (
    "Backend Software Engineer",
    "Distributed Systems Engineer",
    "Infrastructure Engineer",
    "Platform Engineer",
    "AI Engineer",
    "Applied AI Engineer",
    "ML Systems Engineer",
    "ML Infrastructure Engineer",
    "Inference Engineer",
    "LLM Systems Engineer",
    "Developer Infrastructure Engineer",
    "Data Infrastructure Engineer",
    "Product Engineer with backend focus",
    "Site Reliability Engineer",
    "Software Engineer, New Graduate",
    "Software Engineering Intern",
)
_TARGET_LOCATIONS = (
    "India",
    "Bengaluru, India",
    "Example Target Companyrabad, India",
    "Pune, India",
    "Mumbai, India",
    "Gurugram or Delhi NCR, India",
    "remote within India",
)
_TARGET_LEVELS = (
    "new-graduate, university-graduate, or early-career (0-2 years)",
    "entry-level or SDE 1 (0-3 years)",
    "student internship or 2027-graduate internship",
)
_PRIORITY_COMPANIES = (
    "Anthropic",
    "OpenAI",
    "Perplexity",
    "Example Target Company",
    "Databricks",
    "Snowflake",
    "Cloudflare",
    "Confluent",
    "MongoDB",
    "Cockroach Labs",
    "Grafana Labs",
    "Postman",
    "BrowserStack",
    "Rippling",
    "Rubrik",
    "Razorpay",
    "Zeta",
    "Innovaccer",
    "Atlassian",
    "Nutanix",
)
_SENIOR_TITLE = re.compile(
    r"\b(?:senior|staff|principal|distinguished|director|manager)\b"
    r"|\bsr\.?\b|\bhead of\b|\bvice president\b|\bvp\b"
    r"|\blead (?:software |technical |platform |infrastructure )?(?:engineer|developer)\b"
    r"|\b(?:engineering|software|technical|team) lead\b",
    flags=re.IGNORECASE,
)
_CLOSED_RESULT = re.compile(
    r"\b(?:expired|inactive)\b|\bno longer (?:available|accepting|open)\b"
    r"|\bposition (?:has been|is) filled\b|\bjob (?:is )?closed\b"
    r"|\bapplications? (?:are |is )?closed\b|[\[(](?:closed|expired)[\])]",
    flags=re.IGNORECASE,
)
_QUANT_TITLE = re.compile(
    r"\bquant(?:itative)?\b|\bquant trading\b|\balgorithmic trader\b"
    r"|\btrading (?:engineer|developer|researcher)\b",
    flags=re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class _DiscoveryQuery:
    strategy: Literal["role_first", "company_first"]
    ats_kind: ATSKind
    host: str
    role: str
    location: str
    level: str
    company: str | None = None

    def render(self) -> str:
        company = f' at company "{self.company}"' if self.company else ""
        return (
            f'Find currently active "{self.role}" roles{company} for {self.level} '
            f"candidates located in {self.location}. Search only site:{self.host}. "
            "Prefer roles posted or refreshed within the last 30 days. Return direct public "
            "job application URLs, not board homepages. Exclude senior, staff, principal, "
            "lead, manager, quantitative-finance, and trading roles."
        )


@dataclass(slots=True)
class _DiscoveryCounters:
    raw_results: int = 0
    supported_ats_results: int = 0
    unsupported_ats_results: int = 0
    invalid_or_non_job_urls: int = 0
    duplicate_results: int = 0
    rejected_obvious_senior: int = 0
    rejected_closed: int = 0
    rejected_quant: int = 0
    target_overflow_results: int = 0
    failed_search_calls: int = 0

    def as_dict(self, *, admitted_leads: int) -> dict[str, int]:
        return {
            "raw_results": self.raw_results,
            "supported_ats_results": self.supported_ats_results,
            "unsupported_ats_results": self.unsupported_ats_results,
            "invalid_or_non_job_urls": self.invalid_or_non_job_urls,
            "duplicate_results": self.duplicate_results,
            "rejected_obvious_leads": (
                self.rejected_obvious_senior + self.rejected_closed + self.rejected_quant
            ),
            "rejected_obvious_senior": self.rejected_obvious_senior,
            "rejected_closed": self.rejected_closed,
            "rejected_quant": self.rejected_quant,
            "target_overflow_results": self.target_overflow_results,
            "failed_search_calls": self.failed_search_calls,
            "admitted_leads": admitted_leads,
        }


@discovery_app.command("manual-seeds")
def inspect_manual_seeds(
    urls: Annotated[list[str], typer.Argument(help="Operator-provided public job URLs.")],
    ats_kind: Annotated[ATSKind, typer.Option("--ats-kind")] = ATSKind.UNKNOWN,
) -> None:
    """Canonicalize and deduplicate operator seeds; this command never opens them."""

    try:
        seeds = manual_url_seeds(urls, ats_hint=ats_kind)
    except (ValueError, ValidationError):
        fail("one or more manual discovery URLs were rejected")
    emit_json(
        {
            "network_accessed": False,
            "seed_count": len(seeds),
            "seeds": [
                {
                    "ats_kind": seed.ats_hint.value,
                    "provenance_kind": seed.provenance.kind,
                    "seed_id": seed.seed_id,
                    "url": seed.url,
                }
                for seed in seeds
            ],
        }
    )


@discovery_app.command("fixture-parse")
def inspect_fixture_parse(
    fixture: Annotated[Path, typer.Argument(help="Local UTF-8 fixture file.")],
    source_url: Annotated[str, typer.Option("--source-url")],
    ats_kind: Annotated[ATSKind, typer.Option("--ats-kind")],
    retrieved_at: Annotated[
        str,
        typer.Option(
            "--retrieved-at",
            help="Timezone-aware ISO-8601 timestamp used for deterministic snapshot identity.",
        ),
    ],
    company_hint: Annotated[str | None, typer.Option("--company-hint")] = None,
) -> None:
    """Parse an already-local fixture through the frozen ATS parser registry."""

    try:
        timestamp = _AWARE_DATETIME.validate_python(retrieved_at)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("retrieved_at must be timezone-aware")
        snapshot = load_fixture_snapshot(
            fixture,
            source_url=source_url,
            ats_hint=ats_kind,
            retrieved_at=timestamp,
        )
        result = parser_for(ats_kind).parse(snapshot, company_hint=company_hint)
    except (OSError, UnicodeError, ValueError, ValidationError):
        fail("fixture parsing was rejected; verify the fixture, URL, ATS kind, and timestamp")

    job = result.job
    emit_json(
        {
            "network_accessed": False,
            "parse": {
                "ats_kind": result.ats_kind.value,
                "blocking_issue_codes": sorted(
                    issue.code for issue in result.issues if issue.blocking
                ),
                "extraction_source": (
                    result.extraction_source.value if result.extraction_source else None
                ),
                "issue_codes": sorted(issue.code for issue in result.issues),
                "parser_name": result.parser_name,
                "parser_version": result.parser_version,
                "success": job is not None,
            },
            "job": (
                None
                if job is None
                else {
                    "application_url": job.application_url,
                    "ats_kind": job.ats_kind.value,
                    "canonical_url": job.canonical_url,
                    "company_id": job.company_id,
                    "company_name": job.company_name,
                    "fingerprint": job.fingerprint,
                    "job_id": job.job_id,
                    "level": job.level,
                    "parser_confidence": job.parser_confidence,
                    "role_family": job.role_family,
                    "title": job.title,
                }
            ),
            "snapshot": {
                "content_sha256": snapshot.content_sha256,
                "content_type": snapshot.content_type,
                "snapshot_id": snapshot.snapshot_id,
            },
        }
    )
    if job is None:
        fail("fixture did not contain a safely parseable job", code=2)


@discovery_app.command("azure-search")
def azure_search(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    endpoint: Annotated[str, typer.Option("--endpoint")],
    deployment: Annotated[str, typer.Option("--deployment")],
    output: Annotated[Path, typer.Option("--output")],
    target: Annotated[int, typer.Option("--target", min=1, max=7500)] = 1000,
    maximum_calls: Annotated[int, typer.Option("--maximum-calls", min=1, max=500)] = 80,
    query_offset: Annotated[int, typer.Option("--query-offset", min=0)] = 0,
    ats_kind: Annotated[ATSKind | None, typer.Option("--ats-kind")] = None,
    concurrency: Annotated[int, typer.Option("--concurrency", min=1, max=20)] = 1,
    execute_paid_calls: Annotated[bool, typer.Option("--execute-paid-calls")] = False,
) -> None:
    """Discover public ATS jobs through Azure Responses web search."""

    if not execute_paid_calls:
        fail("Azure discovery requires --execute-paid-calls", code=2)
    if output.exists():
        fail("output path already exists", code=2)
    api_key = os.environ.get("AZURE_OPENAI_API_KEY", "")
    if not api_key.strip():
        fail("AZURE_OPENAI_API_KEY is not set", code=2)
    try:
        settings = load_settings(
            config,
            environment={},
            cli_overrides={
                "app_mode": "shadow",
                "model_provider": "azure",
                "web_provider": "azure_grounded",
                "submission_enabled": False,
                "external_network_enabled": True,
            },
        )
        run_id = f"azure-discovery-{uuid.uuid4().hex}"
        capabilities = settings.capabilities(run_id=run_id, release=None, attended=True)
        resolver = SystemHostResolver()
        admission = admit_destination(
            endpoint,
            provenance=DestinationProvenance(kind="operator_seed", source_id=run_id),
            offline=False,
            resolver=resolver,
        )
        model = AzureCompatibleModelGateway(
            capabilities=capabilities,
            endpoint=admission,
            deployment=deployment,
            api_version="v1",
            transport=AzureResponsesTransport(
                api_key=api_key,
                reasoning_effort="low",
                input_cost_per_million_usd=Decimal(0),
                output_cost_per_million_usd=Decimal(0),
                maximum_output_tokens=2_500,
                client=PinnedHttpsJsonClient(timeout_seconds=90),
            ),
            resolver=resolver,
            timeout_seconds=100,
        )
        payload = asyncio.run(
            _discover_with_azure(
                gateway=AzureGroundedWebGateway(model),
                capabilities=capabilities,
                target=target,
                maximum_calls=maximum_calls,
                query_offset=query_offset,
                ats_kind=ats_kind,
                concurrency=concurrency,
            )
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        output.chmod(0o600)
    except (ConfigurationLoadError, OSError, ValueError) as error:
        fail(f"Azure discovery was rejected: {error}")
    emit_json(
        {
            "counters": payload["counters"],
            "output": str(output.resolve()),
            "search_calls": payload["search_calls"],
            "unique_jobs": payload["unique_jobs"],
            "target": target,
        }
    )


async def _discover_with_azure(
    *,
    gateway: WebGateway,
    capabilities: RuntimeCapabilities,
    target: int,
    maximum_calls: int,
    query_offset: int,
    ats_kind: ATSKind | None = None,
    concurrency: int = 1,
) -> dict[str, object]:
    if not 1 <= concurrency <= 20:
        raise ValueError("discovery concurrency must be between 1 and 20")
    queries = _build_discovery_queries()
    indexed_queries = tuple(
        (index, query)
        for index, query in enumerate(queries)
        if ats_kind is None or query.ats_kind is ats_kind
    )
    selected_queries = indexed_queries[query_offset : query_offset + maximum_calls]
    seen: dict[str, dict[str, object]] = {}
    counters = _DiscoveryCounters()
    strategy_calls = {"role_first": 0, "company_first": 0}
    ats_calls = {kind.value: 0 for _, kind in _ATS_SEARCH_SITES}
    calls = 0
    if concurrency > 1:
        asyncio.get_running_loop().set_default_executor(
            ThreadPoolExecutor(
                max_workers=concurrency,
                thread_name_prefix="nope-discovery",
            )
        )
    for batch_start in range(0, len(selected_queries), concurrency):
        if len(seen) >= target:
            break
        batch = selected_queries[batch_start : batch_start + concurrency]
        results = await asyncio.gather(
            *(
                gateway.search(
                    WebSearchRequest(
                        request_id=f"search-{query_number}-{uuid.uuid4().hex}",
                        query=query.render(),
                        purpose="campaign_job_discovery",
                        capabilities=capabilities,
                        maximum_results=20,
                    )
                )
                for query_number, query in batch
            ),
            return_exceptions=True,
        )
        calls += len(batch)
        for (query_number, query), result in zip(batch, results, strict=True):
            strategy_calls[query.strategy] += 1
            ats_calls[query.ats_kind.value] += 1
            if isinstance(result, (ProviderFailureError, ProviderTimeoutError)):
                counters.failed_search_calls += 1
                continue
            if isinstance(result, BaseException):
                raise result
            for hit in result.hits:
                counters.raw_results += 1
                host = _url_host(hit.url)
                observed_kind = _DISCOVERY_HOSTS.get(host)
                if observed_kind is None:
                    counters.unsupported_ats_results += 1
                    continue
                counters.supported_ats_results += 1
                canonical = _canonical_job_url(
                    hit.url,
                    ats_kind=observed_kind,
                    host=host,
                )
                if canonical is None:
                    counters.invalid_or_non_job_urls += 1
                    continue
                canonical_url, deduplication_key = canonical
                rejection = _obvious_rejection(title=hit.title, snippet=hit.snippet)
                if rejection == "closed":
                    counters.rejected_closed += 1
                    continue
                if rejection == "quant":
                    counters.rejected_quant += 1
                    continue
                if rejection == "senior":
                    counters.rejected_obvious_senior += 1
                    continue
                if deduplication_key in seen:
                    counters.duplicate_results += 1
                    continue
                if len(seen) >= target:
                    counters.target_overflow_results += 1
                    continue
                seen[deduplication_key] = {
                    "ats_kind": observed_kind.value,
                    "title": hit.title,
                    "url": canonical_url,
                    "snippet": hit.snippet,
                    "source_id": hit.source_id,
                    "discovery_strategy": query.strategy,
                    "discovery_query_index": query_number,
                }
    jobs = list(seen.values())
    return {
        "provider": "azure_responses_web_search",
        "search_calls": calls,
        "query_offset": query_offset,
        "query_plan_size": len(queries),
        "selected_query_count": len(selected_queries),
        "requested_ats_kind": ats_kind.value if ats_kind is not None else None,
        "concurrency": concurrency,
        "target": target,
        "unique_jobs": len(jobs),
        "counters": counters.as_dict(admitted_leads=len(jobs)),
        "query_strategy_calls": strategy_calls,
        "ats_search_calls": ats_calls,
        "jobs": jobs,
    }


def _build_discovery_queries() -> tuple[_DiscoveryQuery, ...]:
    """Build a stable, quality-first plan so offsets can resume without hidden state."""

    primary = tuple(
        _DiscoveryQuery(
            strategy="role_first",
            ats_kind=ats_kind,
            host=host,
            role=role,
            location=_TARGET_LOCATIONS[0],
            level=_TARGET_LEVELS[0],
        )
        for role in _TARGET_ROLES
        for host, ats_kind in _ATS_SEARCH_SITES
    )
    company_first = tuple(
        _DiscoveryQuery(
            strategy="company_first",
            ats_kind=ats_kind,
            host=host,
            role=(
                "backend, platform, infrastructure, distributed-systems, AI/ML-systems, "
                "or product software engineering"
            ),
            location="India or remote within India",
            level="new-graduate, internship, or early-career (0-3 years)",
            company=company,
        )
        for company in _PRIORITY_COMPANIES
        for host, ats_kind in _ATS_SEARCH_SITES
    )
    expansion = tuple(
        _DiscoveryQuery(
            strategy="role_first",
            ats_kind=ats_kind,
            host=host,
            role=role,
            location=location,
            level=level,
        )
        for location in _TARGET_LOCATIONS
        for level in _TARGET_LEVELS
        for role in _TARGET_ROLES
        for host, ats_kind in _ATS_SEARCH_SITES
        if location != _TARGET_LOCATIONS[0] or level != _TARGET_LEVELS[0]
    )
    return (*primary, *company_first, *expansion)


def _url_host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").casefold().rstrip(".")
    except ValueError:
        return ""


def _canonical_job_url(
    url: str,
    *,
    ats_kind: ATSKind,
    host: str,
) -> tuple[str, str] | None:
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme.casefold() != "https"
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in {None, 443}
        ):
            return None
    except ValueError:
        return None

    segments = [segment for segment in parsed.path.split("/") if segment]
    if ats_kind is ATSKind.ASHBY:
        if segments and segments[-1].casefold() == "application":
            segments.pop()
        valid_shape = len(segments) == 2
    elif ats_kind is ATSKind.GREENHOUSE:
        if segments and segments[-1].casefold() == "application":
            segments.pop()
        valid_shape = len(segments) == 3 and segments[-2].casefold() == "jobs"
    elif ats_kind is ATSKind.LEVER:
        if segments and segments[-1].casefold() == "apply":
            segments.pop()
        valid_shape = len(segments) == 2
    else:
        return None
    if not valid_shape:
        return None

    normalized_path = "/".join(segments)
    canonical_url = f"https://{host}/{normalized_path}"
    deduplication_host = "greenhouse" if ats_kind is ATSKind.GREENHOUSE else host
    deduplication_key = f"{ats_kind.value}:{deduplication_host}:{normalized_path.casefold()}"
    return canonical_url, deduplication_key


def _obvious_rejection(
    *,
    title: str,
    snippet: str,
) -> Literal["closed", "quant", "senior"] | None:
    if _CLOSED_RESULT.search(f"{title}\n{snippet}"):
        return "closed"
    if _QUANT_TITLE.search(title):
        return "quant"
    if _SENIOR_TITLE.search(title):
        return "senior"
    return None
