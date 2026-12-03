from datetime import datetime, timezone
from flask import flash, redirect, render_template, url_for
from flask_login import current_user, login_required
from app.extensions import db
from app.models.notification import Notification
from app.notifications import notifications_bp


@notifications_bp.route("/")
@login_required
def index():
    page = 1
    try:
        from flask import request

        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1

    pagination = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .paginate(page=page, per_page=20, error_out=False)
    )
    return render_template("notifications/index.html", pagination=pagination)


@notifications_bp.route("/<int:notif_id>/read", methods=["POST"])
@login_required
def mark_read(notif_id: int):
    notif = Notification.query.filter_by(id=notif_id, user_id=current_user.id).first_or_404()
    if not notif.is_read:
        notif.is_read = True
        notif.read_at = datetime.now(timezone.utc)
        db.session.commit()
    if notif.link_url and notif.link_url.startswith("/"):
        return redirect(notif.link_url)
    return redirect(url_for("notifications.index"))


@notifications_bp.route("/mark-all-read", methods=["POST"])
@login_required
def mark_all_read():
    now = datetime.now(timezone.utc)
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update(
        {"is_read": True, "read_at": now}
    )
    db.session.commit()
    flash("All notifications marked as read.", "success")
    return redirect(url_for("notifications.index"))
