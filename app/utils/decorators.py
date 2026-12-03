from functools import wraps
from flask import abort, flash, redirect, url_for
from flask_login import current_user, login_required
from app.models.user import Role


def role_required(*allowed_roles):
    """Ensure the authenticated user holds one of the allowed roles."""

    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapper(*args, **kwargs):
            if not current_user.is_active:
                flash("Your account has been deactivated.", "danger")
                return redirect(url_for("auth.logout"))
            if current_user.role_name not in allowed_roles:
                abort(403)
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def head_hr_required(fn):
    return role_required(Role.HEAD_HR)(fn)


def hr_required(fn):
    return role_required(Role.HEAD_HR, Role.EXECUTIVE_HR)(fn)
