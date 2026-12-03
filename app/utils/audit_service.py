from flask import has_request_context, request
from flask_login import current_user
from app.extensions import db
from app.models.audit import AuditLog


def log_audit(
    action: str,
    module: str,
    record_id: str | int | None = None,
    details: str | None = None,
    user_id: int | None = None,
    commit: bool = False,
) -> AuditLog:
    """Create an immutable audit log entry without storing secrets or full bank info."""
    uid = user_id
    if uid is None and has_request_context() and current_user and current_user.is_authenticated:
        uid = current_user.id

    ip = None
    if has_request_context():
        forwarded = request.headers.get("X-Forwarded-For", "")
        ip = forwarded.split(",")[0].strip() if forwarded else request.remote_addr

    entry = AuditLog(
        user_id=uid,
        action=action,
        module=module,
        record_id=str(record_id) if record_id is not None else None,
        ip_address=ip,
        details=details,
    )
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry
