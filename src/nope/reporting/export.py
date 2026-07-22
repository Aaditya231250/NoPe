from __future__ import annotations

import csv
import html
import json
import os
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import Engine

from nope.observability.redaction import redact_mapping, redacted_marker
from nope.persistence.models import FailureCluster
from nope.persistence.repositories import SqliteLedger
from nope.reporting.manifest import write_artifact_manifest


def _safe_failure_cluster(cluster: FailureCluster) -> dict[str, Any]:
    payload = asdict(cluster)
    safe_examples: list[dict[str, Any]] = []
    for example in payload["examples"]:
        sensitive = bool(example.pop("sensitive", False))
        redaction_class = str(example.pop("redaction_class", "none"))
        if "response_value" in example:
            response_value = example.pop("response_value")
            example["response_preview"] = redacted_marker(
                response_value, classification=redaction_class
            )
        # Guardrail rows are deliberately exact in the ledger, but reports are a
        # different trust boundary. Subject kinds other than ``response`` have no
        # redaction-class foreign key, so redact these fields unconditionally.
        evaluation_class = redaction_class if sensitive else "sensitive"
        example["observed_value"] = redacted_marker(
            example.get("observed_value"), classification=evaluation_class
        )
        example["required_value"] = redacted_marker(
            example.get("required_value"), classification=evaluation_class
        )
        example["detail"] = redacted_marker(
            example.get("detail"), classification=evaluation_class
        )
        redacted_example = redact_mapping(example)
        if not isinstance(redacted_example, dict):
            raise TypeError("failure example redaction must preserve its mapping shape")
        safe_examples.append(redacted_example)
    payload["examples"] = safe_examples
    return payload


def _static_html(summary: dict[str, Any], clusters: list[dict[str, Any]]) -> str:
    state_rows = "".join(
        f"<tr><td>{html.escape(state)}</td><td>{count}</td></tr>"
        for state, count in sorted(summary["state_counts"].items())
    )
    failure_rows = "".join(
        "<tr>"
        f"<td>{html.escape(cluster['reason_code'])}</td>"
        f"<td>{html.escape(cluster['guardrail_id'])}</td>"
        f"<td>{html.escape(cluster['stage'])}</td>"
        f"<td>{cluster['affected_applications']}</td>"
        f"<td>{cluster['evaluation_count']}</td>"
        "</tr>"
        for cluster in clusters
    )
    release_hash = summary.get("release_sha256") or "none"
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>NoPe campaign report</title>
  <style>
    body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #17212b; }}
    table {{ border-collapse: collapse; width: 100%; margin: 1rem 0 2rem; }}
    th, td {{ border: 1px solid #ccd4dc; padding: .5rem; text-align: left; }}
    th {{ background: #eef2f5; }}
    code {{ overflow-wrap: anywhere; }}
  </style>
</head>
<body>
  <h1>NoPe campaign report</h1>
  <p>Generated: {html.escape(summary['generated_at'])}</p>
  <p>Release SHA-256: <code>{html.escape(release_hash)}</code></p>
  <p>Recorded model cost: ${html.escape(summary['model_cost_usd'])}</p>
  <p>Submission receipts: {summary['submission_receipt_count']}</p>
  <h2>Application states</h2>
  <table><thead><tr><th>State</th><th>Count</th></tr></thead><tbody>{state_rows}</tbody></table>
  <h2>Failure clusters</h2>
  <table><thead><tr><th>Reason</th><th>Guardrail</th><th>Stage</th><th>Applications</th><th>Evaluations</th></tr></thead><tbody>{failure_rows}</tbody></table>
</body>
</html>
"""


def generate_reports(
    engine: Engine,
    output_directory: Path,
    *,
    generated_at: datetime,
) -> dict[str, Path]:
    """Generate deterministic redacted JSON/CSV/HTML reports plus a hash manifest."""

    output_directory.mkdir(parents=True, exist_ok=True)
    os.chmod(output_directory, 0o700)
    with engine.connect() as connection:
        ledger = SqliteLedger(connection)
        clusters = [_safe_failure_cluster(cluster) for cluster in ledger.failure_clusters()]
        latest_release = ledger.latest_release()
        summary = {
            "schema_version": 1,
            "generated_at": generated_at.isoformat(),
            "state_counts": ledger.state_counts(),
            "submission_receipt_count": ledger.submission_receipt_count(),
            "failure_cluster_count": len(clusters),
            "model_cost_usd": str(
                (Decimal(ledger.total_model_cost_microusd()) / Decimal(1_000_000)).quantize(
                    Decimal("0.000001")
                )
            ),
            "release_id": latest_release.release_id if latest_release else None,
            "release_sha256": latest_release.release_sha256 if latest_release else None,
            "release_hashes": (
                latest_release.hashes.model_dump(mode="json") if latest_release else None
            ),
        }

    summary_path = output_directory / "summary.json"
    summary_path.write_text(
        json.dumps(
            {"summary": summary, "failure_clusters": clusters},
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    csv_path = output_directory / "failures.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
        columns = (
            "reason_code",
            "guardrail_id",
            "guardrail_class",
            "stage",
            "affected_applications",
            "evaluation_count",
            "examples_json",
        )
        writer = csv.DictWriter(
            csv_file,
            fieldnames=columns,
            lineterminator="\n",
        )
        writer.writeheader()
        for cluster in clusters:
            writer.writerow(
                {
                    **{key: cluster[key] for key in columns if key != "examples_json"},
                    "examples_json": json.dumps(
                        cluster["examples"],
                        ensure_ascii=False,
                        separators=(",", ":"),
                        sort_keys=True,
                    ),
                }
            )

    html_path = output_directory / "report.html"
    html_path.write_text(_static_html(summary, clusters), encoding="utf-8")
    for artifact in (summary_path, csv_path, html_path):
        os.chmod(artifact, 0o600)

    manifest_path = output_directory / "manifest.json"
    write_artifact_manifest(
        manifest_path,
        artifacts=(summary_path, csv_path, html_path),
        generated_at=generated_at,
        metadata={
            "release_sha256": summary["release_sha256"],
            "failure_cluster_count": len(clusters),
        },
    )
    return {
        "summary_json": summary_path,
        "failures_csv": csv_path,
        "html": html_path,
        "manifest": manifest_path,
    }
