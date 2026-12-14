import hmac
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session
from typing import Optional

from app.database.database import get_db
from app.models.dataset import AnalysisSession


def extract_session_token(request: Request) -> Optional[str]:
    """Extract session ownership token from X-Session-Token, Bearer header, or ?token= query param."""
    token = request.headers.get("X-Session-Token")
    if token:
        return token.strip()
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    q_token = request.query_params.get("token")
    if q_token:
        return q_token.strip()
    return None


def get_authorized_session(
    session_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> AnalysisSession:
    """Fetch an AnalysisSession and enforce owner_token authorization when set."""
    session = db.query(AnalysisSession).filter(AnalysisSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    if session.owner_token:
        provided = extract_session_token(request)
        if not provided or not hmac.compare_digest(provided, session.owner_token):
            raise HTTPException(
                status_code=403,
                detail="Access denied: invalid or missing session ownership token.",
            )
    return session
