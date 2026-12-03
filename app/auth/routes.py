from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse
from flask import (
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from app.auth import auth_bp
from app.auth.forms import (
    AdminResetPasswordForm,
    ChangePasswordForm,
    CreateUserForm,
    LoginForm,
)
from app.extensions import db
from app.models.employee import Employee
from app.models.user import Role, User
from app.utils.audit_service import log_audit
from app.utils.decorators import head_hr_required


def _is_safe_next_url(target: str | None) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc and target.startswith("/")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    form = LoginForm()
    if form.validate_on_submit():
        identifier = form.username.data.strip()
        user = User.query.filter(
            (User.username == identifier) | (User.email == identifier.lower())
        ).first()

        now = datetime.now(timezone.utc)
        max_attempts = current_app.config.get("MAX_LOGIN_ATTEMPTS", 5)
        lockout_minutes = current_app.config.get("LOGIN_LOCKOUT_MINUTES", 15)

        if user and not user.is_active:
            log_audit(
                "LOGIN_BLOCKED_INACTIVE",
                "Auth",
                record_id=user.id,
                details=f"Inactive account login attempt: {identifier}",
                user_id=user.id,
                commit=True,
            )
            flash("Your account is deactivated. Please contact Head HR.", "danger")
            return render_template("login.html", form=form), 403

        if user and user.is_locked():
            log_audit(
                "LOGIN_LOCKED",
                "Auth",
                record_id=user.id,
                details=f"Locked account login attempt: {identifier}",
                user_id=user.id,
                commit=True,
            )
            flash(
                "Account temporarily locked due to repeated failed login attempts. "
                "Please try again later or contact Head HR.",
                "danger",
            )
            return render_template("login.html", form=form), 429

        if user and user.check_password(form.password.data):
            user.failed_login_attempts = 0
            user.locked_until = None
            user.last_login_at = now
            forwarded = request.headers.get("X-Forwarded-For", "")
            user.last_login_ip = (
                forwarded.split(",")[0].strip() if forwarded else request.remote_addr
            )
            login_user(user, remember=form.remember_me.data)
            log_audit(
                "LOGIN_SUCCESS",
                "Auth",
                record_id=user.id,
                details=f"User {user.username} logged in as {user.role_display}",
                user_id=user.id,
                commit=True,
            )
            next_page = request.args.get("next")
            if _is_safe_next_url(next_page):
                return redirect(next_page)
            return redirect(url_for("dashboard.index"))

        # Failed login handling
        if user:
            user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
            if user.failed_login_attempts >= max_attempts:
                user.locked_until = now + timedelta(minutes=lockout_minutes)
                log_audit(
                    "ACCOUNT_LOCKED",
                    "Auth",
                    record_id=user.id,
                    details=f"Account locked after {user.failed_login_attempts} failed attempts.",
                    user_id=user.id,
                )
            else:
                log_audit(
                    "LOGIN_FAILED",
                    "Auth",
                    record_id=user.id,
                    details=f"Invalid password attempt ({user.failed_login_attempts}/{max_attempts}).",
                    user_id=user.id,
                )
            db.session.commit()
        else:
            log_audit(
                "LOGIN_FAILED",
                "Auth",
                details=f"Unknown username/email login attempt: {identifier}",
                commit=True,
            )

        flash("Invalid username/email or password.", "danger")

    return render_template("login.html", form=form)


@auth_bp.route("/logout", methods=["POST", "GET"])
@login_required
def logout():
    uid = current_user.id
    uname = current_user.username
    log_audit(
        "LOGOUT",
        "Auth",
        record_id=uid,
        details=f"User {uname} logged out.",
        user_id=uid,
        commit=True,
    )
    logout_user()
    flash("You have been logged out securely.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    form = ChangePasswordForm()
    if form.validate_on_submit():
        if not current_user.check_password(form.current_password.data):
            flash("Current password is incorrect.", "danger")
        elif form.current_password.data == form.new_password.data:
            flash("New password must differ from current password.", "warning")
        else:
            current_user.set_password(form.new_password.data)
            current_user.must_change_password = False
            log_audit(
                "PASSWORD_CHANGED",
                "Auth",
                record_id=current_user.id,
                details=f"User {current_user.username} updated their password.",
                commit=False,
            )
            db.session.commit()
            flash("Your password has been updated successfully.", "success")
            return redirect(url_for("dashboard.index"))
    return render_template("auth/change_password.html", form=form)


@auth_bp.route("/users", methods=["GET", "POST"])
@head_hr_required
def manage_users():
    form = CreateUserForm()
    roles = Role.query.order_by(Role.id).all()
    form.role_id.choices = [(r.id, r.display_name) for r in roles]

    unlinked_employees = (
        Employee.query.filter(Employee.user_id.is_(None))
        .order_by(Employee.full_name)
        .all()
    )
    form.employee_id.choices = [(0, "-- None --")] + [
        (e.id, f"{e.employee_code} - {e.full_name}") for e in unlinked_employees
    ]

    if form.validate_on_submit():
        username = form.username.data.strip()
        email = form.email.data.strip().lower()
        existing = User.query.filter(
            (User.username == username) | (User.email == email)
        ).first()
        if existing:
            flash("Username or email already exists.", "danger")
        else:
            user = User(
                username=username,
                email=email,
                full_name=form.full_name.data.strip(),
                role_id=form.role_id.data,
                is_active=True,
            )
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.flush()

            if form.employee_id.data and form.employee_id.data > 0:
                emp = db.session.get(Employee, form.employee_id.data)
                if emp and emp.user_id is None:
                    emp.user_id = user.id

            log_audit(
                "USER_CREATED",
                "Auth",
                record_id=user.id,
                details=f"Created user {user.username} with role_id={user.role_id}",
            )
            db.session.commit()
            flash(f"User account '{user.username}' created successfully.", "success")
            return redirect(url_for("auth.manage_users"))

    users = User.query.join(Role).order_by(Role.id, User.full_name).all()
    reset_form = AdminResetPasswordForm()
    return render_template(
        "auth/users.html",
        users=users,
        form=form,
        reset_form=reset_form,
        roles=roles,
    )


@auth_bp.route("/users/<int:user_id>/toggle-active", methods=["POST"])
@head_hr_required
def toggle_user_active(user_id: int):
    user = db.session.get(User, user_id)
    if not user:
        flash("User not found.", "danger")
        return redirect(url_for("auth.manage_users"))

    if user.id == current_user.id:
        flash("You cannot deactivate your own active Head HR account.", "warning")
        return redirect(url_for("auth.manage_users"))

    user.is_active = not user.is_active
    user.failed_login_attempts = 0
    user.locked_until = None
    action = "USER_ACTIVATED" if user.is_active else "USER_DEACTIVATED"
    log_audit(
        action,
        "Auth",
        record_id=user.id,
        details=f"User {user.username} active status set to {user.is_active}",
    )
    db.session.commit()
    state = "activated" if user.is_active else "deactivated"
    flash(f"User '{user.username}' has been {state}.", "success")
    return redirect(url_for("auth.manage_users"))


@auth_bp.route("/users/<int:user_id>/unlock", methods=["POST"])
@head_hr_required
def unlock_user(user_id: int):
    user = db.session.get(User, user_id)
    if not user:
        flash("User not found.", "danger")
        return redirect(url_for("auth.manage_users"))

    user.failed_login_attempts = 0
    user.locked_until = None
    log_audit(
        "USER_UNLOCKED",
        "Auth",
        record_id=user.id,
        details=f"Unlocked user {user.username}",
    )
    db.session.commit()
    flash(f"User '{user.username}' unlocked.", "success")
    return redirect(url_for("auth.manage_users"))


@auth_bp.route("/users/<int:user_id>/reset-password", methods=["POST"])
@head_hr_required
def reset_user_password(user_id: int):
    user = db.session.get(User, user_id)
    if not user:
        flash("User not found.", "danger")
        return redirect(url_for("auth.manage_users"))

    form = AdminResetPasswordForm()
    if form.validate_on_submit():
        user.set_password(form.new_password.data)
        user.failed_login_attempts = 0
        user.locked_until = None
        log_audit(
            "ADMIN_PASSWORD_RESET",
            "Auth",
            record_id=user.id,
            details=f"Head HR reset password for {user.username}",
        )
        db.session.commit()
        flash(f"Password reset for '{user.username}'.", "success")
    else:
        flash("Password must be at least 8 characters.", "danger")
    return redirect(url_for("auth.manage_users"))
