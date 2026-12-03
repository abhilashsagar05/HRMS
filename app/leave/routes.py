from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from app.extensions import db
from app.leave import leave_bp
from app.models.employee import Employee
from app.models.leave import LeaveBalance, LeaveRequest, LeaveType
from app.models.user import Role
from app.notifications.services import create_notification, notify_roles
from app.utils.audit_service import log_audit
from app.utils.decorators import hr_required


@leave_bp.route("/", methods=["GET", "POST"])
@login_required
def index():
    today = date.today()

    # Handle Leave Submission (Employee or HR with linked employee)
    if request.method == "POST":
        action = request.form.get("action", "submit_leave")
        if action == "submit_leave":
            employee = current_user.employee
            if not employee:
                flash("Only linked employees can submit personal leave requests.", "warning")
                return redirect(url_for("leave.index"))

            leave_type_id = request.form.get("leave_type_id", type=int)
            start_str = request.form.get("start_date", "").strip()
            end_str = request.form.get("end_date", "").strip()
            reason = request.form.get("reason", "").strip()

            leave_type = db.session.get(LeaveType, leave_type_id)
            if not leave_type or not leave_type.is_active:
                flash("Invalid leave type.", "danger")
                return redirect(url_for("leave.index"))

            try:
                start_dt = date.fromisoformat(start_str)
                end_dt = date.fromisoformat(end_str)
            except ValueError:
                flash("Invalid leave start or end date.", "danger")
                return redirect(url_for("leave.index"))

            if end_dt < start_dt:
                flash("End date cannot be earlier than start date.", "danger")
                return redirect(url_for("leave.index"))
            if not reason:
                flash("Please provide a reason for leave.", "danger")
                return redirect(url_for("leave.index"))

            # Prevent overlapping Pending/Approved leaves
            overlap = LeaveRequest.query.filter(
                LeaveRequest.employee_id == employee.id,
                LeaveRequest.status.in_([LeaveRequest.STATUS_PENDING, LeaveRequest.STATUS_APPROVED]),
                LeaveRequest.start_date <= end_dt,
                LeaveRequest.end_date >= start_dt,
            ).first()
            if overlap:
                flash(
                    f"Overlapping leave request exists ({overlap.start_date} to {overlap.end_date}).",
                    "danger",
                )
                return redirect(url_for("leave.index"))

            total_days = Decimal(str((end_dt - start_dt).days + 1))
            is_unpaid = not leave_type.is_paid

            # Check balance for paid leave
            bal = LeaveBalance.query.filter_by(
                employee_id=employee.id, leave_type_id=leave_type.id, year=start_dt.year
            ).first()
            if not is_unpaid and bal and Decimal(str(bal.remaining)) < total_days:
                flash(
                    f"Insufficient {leave_type.name} balance (Available: {bal.remaining:.1f} days). "
                    "Submit as Unpaid Leave or request HR balance update.",
                    "warning",
                )
                return redirect(url_for("leave.index"))

            lr = LeaveRequest(
                employee_id=employee.id,
                leave_type_id=leave_type.id,
                start_date=start_dt,
                end_date=end_dt,
                total_days=total_days,
                is_unpaid=is_unpaid,
                reason=reason,
                status=LeaveRequest.STATUS_PENDING,
            )
            db.session.add(lr)
            if bal:
                bal.pending = Decimal(bal.pending or 0) + total_days
            db.session.flush()

            log_audit(
                "LEAVE_REQUEST_SUBMITTED",
                "Leave",
                record_id=lr.id,
                details=f"{employee.employee_code} requested {total_days}d {leave_type.code}",
            )
            notify_roles(
                [Role.HEAD_HR, Role.EXECUTIVE_HR],
                f"Leave Request: {employee.full_name}",
                f"{employee.full_name} requested {total_days} day(s) of {leave_type.name} ({start_dt} to {end_dt}).",
                category="Leave",
                link_url="/leave/",
            )
            db.session.commit()
            flash("Leave request submitted successfully.", "success")
            return redirect(url_for("leave.index"))

    leave_types = LeaveType.query.filter_by(is_active=True).order_by(LeaveType.name).all()
    my_employee = current_user.employee
    my_balances = (
        LeaveBalance.query.filter_by(employee_id=my_employee.id, year=today.year).all()
        if my_employee
        else []
    )
    my_requests = (
        LeaveRequest.query.filter_by(employee_id=my_employee.id)
        .order_by(LeaveRequest.created_at.desc())
        .all()
        if my_employee
        else []
    )

    all_requests = []
    all_balances = []
    employees = []
    if current_user.is_hr:
        status_filter = request.args.get("status", "").strip()
        q = LeaveRequest.query
        if status_filter:
            q = q.filter(LeaveRequest.status == status_filter)
        all_requests = q.order_by(LeaveRequest.created_at.desc()).all()
        all_balances = (
            LeaveBalance.query.filter_by(year=today.year)
            .join(Employee)
            .order_by(Employee.employee_code)
            .all()
        )
        employees = Employee.query.filter_by(employment_status=Employee.STATUS_ACTIVE).order_by(Employee.employee_code).all()

    return render_template(
        "leave/index.html",
        leave_types=leave_types,
        my_employee=my_employee,
        my_balances=my_balances,
        my_requests=my_requests,
        all_requests=all_requests,
        all_balances=all_balances,
        employees=employees,
        today=today,
    )


@leave_bp.route("/<int:req_id>/decision", methods=["POST"])
@hr_required
def decide_leave(req_id: int):
    lr = LeaveRequest.query.get_or_404(req_id)
    if lr.status != LeaveRequest.STATUS_PENDING:
        flash("Only pending leave requests can be processed.", "warning")
        return redirect(url_for("leave.index"))

    decision = request.form.get("decision", "").strip()
    remarks = request.form.get("review_remarks", "").strip()
    if decision not in {LeaveRequest.STATUS_APPROVED, LeaveRequest.STATUS_REJECTED}:
        flash("Invalid decision.", "danger")
        return redirect(url_for("leave.index"))

    bal = LeaveBalance.query.filter_by(
        employee_id=lr.employee_id, leave_type_id=lr.leave_type_id, year=lr.start_date.year
    ).first()
    if bal:
        bal.pending = max(Decimal("0"), Decimal(bal.pending or 0) - Decimal(lr.total_days))
        if decision == LeaveRequest.STATUS_APPROVED:
            bal.used = Decimal(bal.used or 0) + Decimal(lr.total_days)

    lr.status = decision
    lr.reviewed_by_id = current_user.id
    lr.reviewed_at = datetime.now(timezone.utc)
    lr.review_remarks = remarks or None

    log_audit(
        f"LEAVE_{decision.upper()}",
        "Leave",
        record_id=lr.id,
        details=f"{decision} leave for {lr.employee.employee_code} ({lr.total_days}d). {remarks}".strip(),
    )
    if lr.employee.user_id:
        create_notification(
            user_id=lr.employee.user_id,
            title=f"Leave {decision}",
            message=f"Your {lr.leave_type.name} request ({lr.start_date} to {lr.end_date}) was {decision.lower()}.",
            category="Leave",
            link_url="/leave/",
        )
    db.session.commit()
    flash(f"Leave request {decision.lower()}.", "success")
    return redirect(url_for("leave.index"))


@leave_bp.route("/<int:req_id>/cancel", methods=["POST"])
@login_required
def cancel_leave(req_id: int):
    lr = LeaveRequest.query.get_or_404(req_id)
    if not current_user.is_hr:
        if not current_user.employee or lr.employee_id != current_user.employee.id:
            abort(403)
    if lr.status != LeaveRequest.STATUS_PENDING:
        flash("Only pending leave requests can be cancelled.", "warning")
        return redirect(url_for("leave.index"))

    bal = LeaveBalance.query.filter_by(
        employee_id=lr.employee_id, leave_type_id=lr.leave_type_id, year=lr.start_date.year
    ).first()
    if bal:
        bal.pending = max(Decimal("0"), Decimal(bal.pending or 0) - Decimal(lr.total_days))

    lr.status = LeaveRequest.STATUS_CANCELLED
    log_audit("LEAVE_CANCELLED", "Leave", record_id=lr.id, details=f"Cancelled leave request #{lr.id}")
    db.session.commit()
    flash("Leave request cancelled.", "info")
    return redirect(url_for("leave.index"))


@leave_bp.route("/balances/update", methods=["POST"])
@hr_required
def update_balance():
    emp_id = request.form.get("employee_id", type=int)
    lt_id = request.form.get("leave_type_id", type=int)
    year = request.form.get("year", date.today().year, type=int)
    allocated_str = request.form.get("allocated", "0").strip()

    try:
        allocated = Decimal(allocated_str)
    except InvalidOperation:
        flash("Invalid quota value.", "danger")
        return redirect(url_for("leave.index"))

    bal = LeaveBalance.query.filter_by(
        employee_id=emp_id, leave_type_id=lt_id, year=year
    ).first()
    if not bal:
        bal = LeaveBalance(employee_id=emp_id, leave_type_id=lt_id, year=year, allocated=allocated)
        db.session.add(bal)
    else:
        bal.allocated = allocated

    log_audit(
        "LEAVE_BALANCE_UPDATED",
        "Leave",
        record_id=emp_id,
        details=f"Updated leave allocation emp={emp_id} type={lt_id} year={year} -> {allocated}",
    )
    db.session.commit()
    flash("Leave balance updated.", "success")
    return redirect(url_for("leave.index"))
