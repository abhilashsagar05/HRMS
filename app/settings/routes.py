import os
from decimal import Decimal, InvalidOperation
from flask import current_app, flash, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user, login_required
from app.extensions import db
from app.models.audit import AuditLog
from app.models.employee import Department
from app.models.leave import LeaveType
from app.models.payroll import SalaryComponent
from app.models.settings import SystemSetting
from app.models.user import User
from app.settings import settings_bp
from app.utils.audit_service import log_audit
from app.utils.decorators import head_hr_required
from app.utils.file_security import safe_join_path, save_uploaded_file, validate_file_magic


@settings_bp.route("/logo")
@login_required
def company_logo():
    logo_name = SystemSetting.get_value("company_logo")
    if not logo_name:
        return redirect(url_for("static", filename="images/yula-logo.svg"))
    try:
        full_path = safe_join_path(current_app.config["LOGO_UPLOAD_FOLDER"], logo_name)
        if not os.path.exists(full_path):
            return redirect(url_for("static", filename="images/yula-logo.svg"))
        return send_from_directory(
            current_app.config["LOGO_UPLOAD_FOLDER"], os.path.basename(full_path)
        )
    except ValueError:
        return redirect(url_for("static", filename="images/yula-logo.svg"))


@settings_bp.route("/", methods=["GET", "POST"])
@head_hr_required
def index():
    if request.method == "POST":
        action = request.form.get("action", "update_settings")
        if action == "update_settings":
            keys = [
                "company_name",
                "company_tagline",
                "company_address",
                "company_phone",
                "company_email",
                "designations",
                "recruitment_sources",
                "working_days_per_month",
                "salary_calculation_method",
                "salary_payment_date",
                "financial_year",
                "default_pf_rate",
                "default_esi_rate",
                "default_pt_amount",
                "overtime_multiplier",
                "exec_hr_can_create_jobs",
            ]
            for key in keys:
                val = request.form.get(key, "").strip()
                if key == "exec_hr_can_create_jobs":
                    val = "true" if request.form.get(key) in {"true", "on", "1"} else "false"
                SystemSetting.set_value(key, val, user_id=current_user.id)

            logo_file = request.files.get("company_logo_file")
            if logo_file and logo_file.filename:
                ok, res = validate_file_magic(logo_file, {"png", "jpg", "jpeg"})
                if not ok:
                    flash(res, "danger")
                    return redirect(url_for("settings.index"))
                _, stored_name, _ = save_uploaded_file(
                    logo_file, current_app.config["LOGO_UPLOAD_FOLDER"], prefix="logo"
                )
                SystemSetting.set_value("company_logo", stored_name, user_id=current_user.id)

            log_audit(
                "SETTINGS_UPDATED",
                "Settings",
                details="Head HR updated system and payroll configuration settings.",
            )
            db.session.commit()
            flash("System settings updated successfully.", "success")
            return redirect(url_for("settings.index"))

        if action == "add_department":
            name = request.form.get("dept_name", "").strip()
            code = request.form.get("dept_code", "").strip().upper()
            desc = request.form.get("dept_description", "").strip()
            if not name or not code:
                flash("Department name and code are required.", "danger")
            elif Department.query.filter((Department.name == name) | (Department.code == code)).first():
                flash("Department with this name or code already exists.", "warning")
            else:
                dept = Department(name=name, code=code, description=desc)
                db.session.add(dept)
                db.session.flush()
                log_audit("DEPARTMENT_ADDED", "Settings", record_id=dept.id, details=f"Added department {name}")
                db.session.commit()
                flash(f"Department '{name}' added.", "success")
            return redirect(url_for("settings.index"))

        if action == "add_leave_type":
            name = request.form.get("lt_name", "").strip()
            code = request.form.get("lt_code", "").strip().upper()
            quota_raw = request.form.get("lt_quota", "12").strip()
            is_paid = request.form.get("lt_is_paid") == "on"
            try:
                quota = Decimal(quota_raw)
            except InvalidOperation:
                quota = Decimal("12")
            if not name or not code:
                flash("Leave type name and code are required.", "danger")
            elif LeaveType.query.filter((LeaveType.name == name) | (LeaveType.code == code)).first():
                flash("Leave type already exists.", "warning")
            else:
                lt = LeaveType(name=name, code=code, default_annual_quota=quota, is_paid=is_paid)
                db.session.add(lt)
                db.session.flush()
                log_audit("LEAVE_TYPE_ADDED", "Settings", record_id=lt.id, details=f"Added leave type {name}")
                db.session.commit()
                flash(f"Leave type '{name}' added.", "success")
            return redirect(url_for("settings.index"))

        if action == "add_salary_component":
            name = request.form.get("sc_name", "").strip()
            code = request.form.get("sc_code", "").strip().upper()
            comp_type = request.form.get("sc_type", "Earning")
            calc_type = request.form.get("sc_calc_type", "Fixed")
            val_raw = request.form.get("sc_default_value", "0").strip()
            is_stat = request.form.get("sc_statutory") == "on"
            try:
                val = Decimal(val_raw)
            except InvalidOperation:
                val = Decimal("0")
            if not name or not code:
                flash("Component name and code are required.", "danger")
            elif SalaryComponent.query.filter((SalaryComponent.name == name) | (SalaryComponent.code == code)).first():
                flash("Salary component already exists.", "warning")
            else:
                sc = SalaryComponent(
                    name=name,
                    code=code,
                    component_type=comp_type,
                    calculation_type=calc_type,
                    default_value=val,
                    is_statutory=is_stat,
                )
                db.session.add(sc)
                db.session.flush()
                log_audit("SALARY_COMPONENT_ADDED", "Settings", record_id=sc.id, details=f"Added component {name}")
                db.session.commit()
                flash(f"Salary component '{name}' added.", "success")
            return redirect(url_for("settings.index"))

    settings_dict = SystemSetting.get_all_dict()
    departments = Department.query.order_by(Department.name).all()
    leave_types = LeaveType.query.order_by(LeaveType.name).all()
    salary_components = SalaryComponent.query.order_by(SalaryComponent.component_type, SalaryComponent.name).all()

    return render_template(
        "settings/index.html",
        settings=settings_dict,
        departments=departments,
        leave_types=leave_types,
        salary_components=salary_components,
    )


@settings_bp.route("/audit-logs")
@head_hr_required
def audit_logs():
    page = max(1, request.args.get("page", 1, type=int))
    module_filter = request.args.get("module", "").strip()
    action_filter = request.args.get("action", "").strip()
    user_id = request.args.get("user_id", type=int)

    query = AuditLog.query
    if module_filter:
        query = query.filter(AuditLog.module == module_filter)
    if action_filter:
        query = query.filter(AuditLog.action.ilike(f"%{action_filter}%"))
    if user_id:
        query = query.filter(AuditLog.user_id == user_id)

    pagination = query.order_by(AuditLog.created_at.desc()).paginate(
        page=page, per_page=30, error_out=False
    )
    modules = [r[0] for r in db.session.query(AuditLog.module).distinct().order_by(AuditLog.module).all()]
    users = User.query.order_by(User.full_name).all()

    return render_template(
        "settings/audit_logs.html",
        pagination=pagination,
        modules=modules,
        users=users,
        module_filter=module_filter,
        action_filter=action_filter,
        selected_user_id=user_id,
    )
