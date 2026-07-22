from __future__ import annotations

from pydantic import AwareDatetime, Field

from nope.contracts.base import ContractModel, Sha256
from nope.contracts.enums import ReleaseState


class ReleaseHashes(ContractModel):
    config_sha256: Sha256
    dossier_sha256: Sha256
    resume_sha256: Sha256
    prompts_sha256: Sha256
    code_contract_sha256: Sha256


class RunRelease(ContractModel):
    release_id: str
    version: int = Field(gt=0)
    state: ReleaseState
    hashes: ReleaseHashes
    release_sha256: Sha256
    frozen_at: AwareDatetime | None = None
    pilot_approved_at: AwareDatetime | None = None
    invalidated_at: AwareDatetime | None = None
