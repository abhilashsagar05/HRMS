import logging
import os
from datetime import datetime
from logging.handlers import RotatingFileHandler
from flask import Flask, jsonify, redirect, url_for
from flask_login import current_user
from sqlalchemy import text
from config import config_map
from app.errors.handlers import register_error_handlers
from app.extensions import csrf, db, login_manager, migrate


def create_app(config_name: str | None = None) -> Flask:
    if config_name is None:
        config_name = os.environ.get("FLASK_CONFIG", "default")

    app = Flask(__name__)
    cfg_cls = config_map.get(config_name, config_map["default"])
    app.config.from_object(cfg_cls)
    if hasattr(cfg_cls, "init_app"):
        cfg_cls.init_app(app)

    # Ensure instance and upload folders exist
    os.makedirs(app.instance_path, exist_ok=True)
    for folder_key in (
        "UPLOAD_FOLDER",
        "RESUME_UPLOAD_FOLDER",
        "DOCUMENT_UPLOAD_FOLDER",
        "PAYSLIP_UPLOAD_FOLDER",
        "LOGO_UPLOAD_FOLDER",
    ):
        os.makedirs(app.config[folder_key], exist_ok=True)

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    # Import models so Alembic / SQLAlchemy metadata sees all tables
    from app import models  # noqa: F401

    # Register blueprints
    from app.auth import auth_bp
    from app.dashboard import dashboard_bp
    from app.recruitment import recruitment_bp
    from app.employees import employees_bp
    from app.payroll import payroll_bp
    from app.attendance import attendance_bp
    from app.leave import leave_bp
    from app.reports import reports_bp
    from app.notifications import notifications_bp
    from app.settings import settings_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(recruitment_bp)
    app.register_blueprint(employees_bp)
    app.register_blueprint(payroll_bp)
    app.register_blueprint(attendance_bp)
    app.register_blueprint(leave_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(settings_bp)

    register_error_handlers(app)
    _configure_logging(app)

    @app.route("/")
    def root_index():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard.index"))
        return redirect(url_for("auth.login"))

    @app.route("/health")
    def health_check():
        try:
            db.session.execute(text("SELECT 1"))
            return jsonify({"status": "healthy", "database": "connected"}), 200
        except Exception as exc:
            app.logger.error("Health check failed: %s", exc)
            return jsonify({"status": "unhealthy", "database": "error"}), 500

    @app.context_processor
    def inject_global_context():
        from app.models.notification import Notification
        from app.models.settings import SystemSetting

        unread_count = 0
        if current_user.is_authenticated:
            unread_count = Notification.query.filter_by(
                user_id=current_user.id, is_read=False
            ).count()

        try:
            app_settings = SystemSetting.get_all_dict()
        except Exception:
            app_settings = {k: v[0] for k, v in SystemSetting.DEFAULTS.items()}

        return {
            "unread_notifications_count": unread_count,
            "app_settings": app_settings,
            "current_year": datetime.now().year,
        }

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    return app


def _configure_logging(app: Flask) -> None:
    if app.testing:
        return
    log_dir = os.path.join(app.instance_path, "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "yula_hrms.log")
    handler = RotatingFileHandler(log_path, maxBytes=2 * 1024 * 1024, backupCount=5)
    handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    )
    handler.setLevel(logging.INFO)
    if not app.logger.handlers:
        app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)
