import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional, Set
from sqlalchemy.orm import Session

from app.models.dataset import AuditLog, DatasetVersion


def compute_file_sha256(file_path: Optional[str]) -> Optional[str]:
    if not file_path or not os.path.exists(file_path):
        return None
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_payload_sha256(payload: Any) -> str:
    serialized = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def record_audit_event(
    db: Session,
    session_id: str,
    agent_name: str,
    action: str,
    status: str,
    details: Optional[Dict[str, Any]] = None,
    file_path: Optional[str] = None,
) -> AuditLog:
    result_hash = compute_file_sha256(file_path) if file_path else (
        compute_payload_sha256(details) if details is not None else None
    )
    entry = AuditLog(
        session_id=session_id,
        agent_name=agent_name,
        action=action,
        status=status,
        result_hash=result_hash,
        details_json=json.dumps(details, default=str) if details is not None else None,
    )
    db.add(entry)
    db.commit()
    return entry


def record_dataset_version(
    db: Session,
    session_id: str,
    file_path: str,
    operation: str,
    quality_score: Optional[float] = None,
) -> DatasetVersion:
    latest = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.session_id == session_id)
        .order_by(DatasetVersion.version_number.desc())
        .first()
    )
    next_version = (latest.version_number + 1) if latest else 1
    version = DatasetVersion(
        session_id=session_id,
        version_number=next_version,
        file_path=file_path,
        file_hash=compute_file_sha256(file_path),
        operation=operation,
        quality_score=quality_score,
    )
    db.add(version)
    db.commit()
    return version


def _collect_reference_numbers(obj: Any, bucket: Set[float]) -> None:
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        val = float(obj)
        bucket.add(val)
        for dec in (0, 1, 2, 3, 4):
            bucket.add(round(val, dec))
            bucket.add(round(val * 100.0, dec))
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect_reference_numbers(v, bucket)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _collect_reference_numbers(v, bucket)
    elif isinstance(obj, str):
        for tok in re.findall(r"-?\d[\d,]*(?:\.\d+)?", obj):
            try:
                num = float(tok.replace(",", ""))
                bucket.add(num)
                for dec in (0, 1, 2):
                    bucket.add(round(num, dec))
            except ValueError:
                pass


def verify_llm_numbers(text: str, reference_payload: Any) -> Dict[str, Any]:
    """
    Independent deterministic verifier checking whether numeric values cited in
    LLM-generated narratives match the actual computed analytical payload.
    """
    if not text or not isinstance(text, str):
        return {
            "verified": True,
            "checked_numbers": 0,
            "matched_count": 0,
            "unmatched_numbers": [],
            "status": "no_narrative",
        }

    ref_nums: Set[float] = set()
    _collect_reference_numbers(reference_payload, ref_nums)

    # Extract meaningful metric-like numbers (decimals, percentages, or >= 10 values)
    tokens = re.findall(r"-?\d[\d,]*(?:\.\d+)?%?", text)
    checked: List[str] = []
    unmatched: List[str] = []

    for tok in tokens:
        raw_clean = tok.rstrip("%").replace(",", "")
        try:
            val = float(raw_clean)
        except ValueError:
            continue
        is_pct = tok.endswith("%")
        is_decimal = "." in raw_clean
        # Ignore small list ordinals like 1, 2, 3 unless written as decimal or percentage
        if not is_pct and not is_decimal and abs(val) < 10:
            continue

        checked.append(tok)
        matched = any(
            abs(val - ref) <= max(0.05, 0.015 * abs(ref))
            for ref in ref_nums
        )
        if not matched and is_pct:
            matched = any(
                abs((val / 100.0) - ref) <= 0.005
                for ref in ref_nums
            )
        if not matched:
            unmatched.append(tok)

    matched_count = len(checked) - len(unmatched)
    return {
        "verified": len(unmatched) == 0,
        "checked_numbers": len(checked),
        "matched_count": matched_count,
        "unmatched_numbers": unmatched[:8],
        "status": "verified" if len(unmatched) == 0 else "ungrounded_warning",
    }
