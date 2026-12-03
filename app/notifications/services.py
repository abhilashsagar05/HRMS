from app.extensions import db
from app.models.notification import Notification
from app.models.user import Role, User


def create_notification(
    user_id: int,
    title: str,
    message: str,
    category: str = "General",
    link_url: str | None = None,
    commit: bool = False,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        title=title,
        message=message,
        category=category,
        link_url=link_url,
    )
    db.session.add(notif)
    if commit:
        db.session.commit()
    return notif


def notify_roles(
    role_names: list[str],
    title: str,
    message: str,
    category: str = "General",
    link_url: str | None = None,
    exclude_user_id: int | None = None,
) -> None:
    users = (
        User.query.join(Role)
        .filter(Role.name.in_(role_names), User.is_active.is_(True))
        .all()
    )
    for user in users:
        if exclude_user_id and user.id == exclude_user_id:
            continue
        create_notification(
            user_id=user.id,
            title=title,
            message=message,
            category=category,
            link_url=link_url,
        )
