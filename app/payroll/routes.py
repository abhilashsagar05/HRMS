import calendar
import io
import os
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import pandas as pd
from flask import (
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required
from app.attendance.services import get_monthly_attendance_summary
from app.extensions import db
from app.models.employee import Department, Employee
from app.models.payroll import (
    Payroll,
    PayrollAdjustment,
    PayrollItem,
    Payslip,
    SalaryStructure,
)
from app.models.settings import SystemSetting
from app.models.user import Role
from app.notifications.services import create_notification, notify_roles
from app.payroll import payroll_bp
from app.payroll.forms import SalaryStructureForm
from app.payroll.services import (
    calculate_payroll_item_amounts,
    generate_payslip_pdf,
    generate_salary_template_excel,
    import_salary_structures_from_excel,
    recompute_payroll_totals,
)
from app.utils.audit_service import log_audit
from app.utils.decorators import head_hr_required, hr_required
from app.utils.file_security import safe_join_path


@payroll_bp.route("/")
@hr_required
def index():
    payrolls = Payroll.query.order_by(Payroll.year.desc(), Payroll.month.desc()).all()
    today = date.today()
    return render_template(
        "payroll/index.html",
        payrolls=payrolls,
        default_month=today.month,
        default_year=today.year,
        months=[(i, calendar.month_name[i]) for i in range(1, 13)],
    )


@payroll_bp.route("/create", methods=["POST"])
@hr_required
def create_payroll():
    month = request.form.get("month", type=int)
    year = request.form.get("year", type=int)
    if not month or not year or month < 1 or month > 12:
        flash("Please select a valid payroll month and year.", "danger")
        return redirect(url_for("payroll.index"))

    existing = Payroll.query.filter_by(month=month, year=year).first()
    if existing:
        flash(
            f"Payroll for {calendar.month_name[month]} {year} already exists ({existing.payroll_code}).",
            "warning",
        )
        return redirect(url_for("payroll.payroll_detail", payroll_id=existing.id))

    working_days = int(SystemSetting.get_value("working_days_per_month", "26") or 26)
    calc_method = SystemSetting.get_value("salary_calculation_method", "prorated_working_days")
    if calc_method == "calendar_days":
        working_days = calendar.monthrange(year, month)[1]
    ot_mult = Decimal(SystemSetting.get_value("overtime_multiplier", "1.5") or "1.5")

    payroll_code = f"YULA-PAY-{year}{month:02d}"
    payroll = Payroll(
        payroll_code=payroll_code,
        month=month,
        year=year,
        status=Payroll.STATUS_DRAFT,
        total_working_days=working_days,
        calculation_method=calc_method,
        prepared_by_id=current_user.id,
    )
    db.session.add(payroll)
    db.session.flush()

    active_employees = (
        Employee.query.filter_by(employment_status=Employee.STATUS_ACTIVE)
        .order_by(Employee.employee_code)
        .all()
    )
    for emp in active_employees:
        structure = (
            SalaryStructure.query.filter_by(employee_id=emp.id, is_active=True)
            .order_by(SalaryStructure.effective_from.desc())
            .first()
        )
        att = get_monthly_attendance_summary(emp.id, month, year, working_days)
        amounts = calculate_payroll_item_amounts(
            structure=structure,
            basic_fallback=Decimal(emp.basic_salary or 0),
            total_working_days=att["total_working_days"],
            present_days=att["present_days"],
            paid_leave_days=att["paid_leave_days"],
            unpaid_leave_days=att["unpaid_leave_days"],
            overtime_hours=att["overtime_hours"],
            overtime_multiplier=ot_mult,
        )
        item = PayrollItem(
            payroll_id=payroll.id,
            employee_id=emp.id,
            salary_structure_id=structure.id if structure else None,
            total_working_days=att["total_working_days"],
            present_days=att["present_days"],
            paid_leave_days=att["paid_leave_days"],
            unpaid_leave_days=att["unpaid_leave_days"],
            overtime_hours=att["overtime_hours"],
            **amounts,
        )
        db.session.add(item)

    db.session.flush()
    recompute_payroll_totals(payroll)
    log_audit(
        "PAYROLL_DRAFT_CREATED",
        "Payroll",
        record_id=payroll.id,
        details=f"Prepared payroll draft {payroll_code} for {len(active_employees)} active employees.",
    )
    db.session.commit()
    flash(f"Payroll draft {payroll_code} generated for {len(active_employees)} employees.", "success")
    return redirect(url_for("payroll.payroll_detail", payroll_id=payroll.id))


@payroll_bp.route("/<int:payroll_id>")
@hr_required
def payroll_detail(payroll_id: int):
    payroll = Payroll.query.get_or_404(payroll_id)
    dept_id = request.args.get("department_id", type=int)

    items_q = payroll.items.join(Employee).order_by(Employee.employee_code)
    if dept_id:
        items_q = items_q.filter(Employee.department_id == dept_id)
    items = items_q.all()
    departments = Department.query.order_by(Department.name).all()
    return render_template(
        "payroll/detail.html",
        payroll=payroll,
        items=items,
        departments=departments,
        selected_dept_id=dept_id,
    )


@payroll_bp.route("/items/<int:item_id>/update", methods=["POST"])
@hr_required
def update_payroll_item(item_id: int):
    item = PayrollItem.query.get_or_404(item_id)
    payroll = item.payroll

    if payroll.is_locked or item.is_locked:
        flash("Approved or paid payroll records are locked and cannot be edited directly.", "danger")
        return redirect(url_for("payroll.payroll_detail", payroll_id=payroll.id))

    try:
        present_days = Decimal(request.form.get("present_days", str(item.present_days)))
        paid_leave = Decimal(request.form.get("paid_leave_days", str(item.paid_leave_days)))
        unpaid_leave = Decimal(request.form.get("unpaid_leave_days", str(item.unpaid_leave_days)))
        overtime_hours = Decimal(request.form.get("overtime_hours", str(item.overtime_hours)))
        other_ded = Decimal(request.form.get("other_deductions", str(item.other_deductions)))
    except InvalidOperation:
        flash("Invalid numeric value entered.", "danger")
        return redirect(url_for("payroll.payroll_detail", payroll_id=payroll.id))

    ot_mult = Decimal(SystemSetting.get_value("overtime_multiplier", "1.5") or "1.5")
    amounts = calculate_payroll_item_amounts(
        structure=item.salary_structure,
        basic_fallback=Decimal(item.employee.basic_salary or 0),
        total_working_days=Decimal(item.total_working_days),
        present_days=present_days,
        paid_leave_days=paid_leave,
        unpaid_leave_days=unpaid_leave,
        overtime_hours=overtime_hours,
        other_deductions_override=other_ded,
        overtime_multiplier=ot_mult,
    )

    item.present_days = present_days
    item.paid_leave_days = paid_leave
    item.unpaid_leave_days = unpaid_leave
    item.overtime_hours = overtime_hours
    item.remarks = request.form.get("remarks", "").strip() or item.remarks
    for k, v in amounts.items():
        setattr(item, k, v)

    recompute_payroll_totals(payroll)
    log_audit(
        "PAYROLL_ITEM_RECALCULATED",
        "Payroll",
        record_id=item.id,
        details=f"Updated {payroll.payroll_code} for {item.employee.employee_code} (Net: {item.net_salary})",
    )
    db.session.commit()
    flash(f"Recalculated payroll for {item.employee.full_name}.", "success")
    return redirect(url_for("payroll.payroll_detail", payroll_id=payroll.id))


@payroll_bp.route("/<int:payroll_id>/submit", methods=["POST"])
@hr_required
def submit_payroll(payroll_id: int):
    payroll = Payroll.query.get_or_404(payroll_id)
    if payroll.status not in {Payroll.STATUS_DRAFT, Payroll.STATUS_REJECTED}:
        flash("Only Draft or Rejected payrolls can be submitted for approval.", "warning")
        return redirect(url_for("payroll.payroll_detail", payroll_id=payroll.id))

    payroll.status = Payroll.STATUS_SUBMITTED
    payroll.submitted_by_id = current_user.id
    payroll.submitted_at = datetime.now(timezone.utc)
    recompute_payroll_totals(payroll)

    log_audit(
        "PAYROLL_SUBMITTED",
        "Payroll",
        record_id=payroll.id,
        details=f"Submitted {payroll.payroll_code} (Net Total: INR {payroll.total_net})",
    )
    notify_roles(
        [Role.HEAD_HR],
        f"Payroll Approval Required: {payroll.period_label}",
        f"{current_user.full_name} submitted {payroll.payroll_code} (Net: INR {payroll.total_net:,.2f}).",
        category="Payroll",
        link_url=f"/payroll/{payroll.id}",
    )
    db.session.commit()
    flash(f"Payroll {payroll.payroll_code} submitted for Head HR approval.", "success")
    return redirect(url_for("payroll.payroll_detail", payroll_id=payroll.id))


@payroll_bp.route("/<int:payroll_id>/decision", methods=["POST"])
@head_hr_required
def decide_payroll(payroll_id: int):
    payroll = Payroll.query.get_or_404(payroll_id)
    decision = request.form.get("decision", "").strip()
    remarks = request.form.get("approval_remarks", "").strip()

    if decision not in {Payroll.STATUS_APPROVED, Payroll.STATUS_REJECTED, Payroll.STATUS_PAID}:
        flash("Invalid payroll decision.", "danger")
        return redirect(url_for("payroll.payroll_detail", payroll_id=payroll.id))

    if decision == Payroll.STATUS_PAID:
        if payroll.status != Payroll.STATUS_APPROVED:
            flash("Payroll must be Approved before marking Paid.", "warning")
            return redirect(url_for("payroll.payroll_detail", payroll_id=payroll.id))
        payroll.status = Payroll.STATUS_PAID
        payroll.paid_at = datetime.now(timezone.utc)
        log_audit("PAYROLL_MARKED_PAID", "Payroll", record_id=payroll.id, details=f"Marked {payroll.payroll_code} as Paid")
        db.session.commit()
        flash("Payroll marked as Paid.", "success")
        return redirect(url_for("payroll.payroll_detail", payroll_id=payroll.id))

    if payroll.status != Payroll.STATUS_SUBMITTED and not (
        payroll.status == Payroll.STATUS_DRAFT and decision == Payroll.STATUS_APPROVED
    ):
        flash("Payroll is not in a submittable/pending state.", "warning")
        return redirect(url_for("payroll.payroll_detail", payroll_id=payroll.id))

    payroll.status = decision
    payroll.approved_by_id = current_user.id
    payroll.approved_at = datetime.now(timezone.utc)
    payroll.approval_remarks = remarks or None

    if decision == Payroll.STATUS_APPROVED:
        # Lock all items and generate PDF payslips
        payslip_dir = current_app.config["PAYSLIP_UPLOAD_FOLDER"]
        items = payroll.items.all()
        for idx, item in enumerate(items, start=1):
            item.is_locked = True
            existing_slip = Payslip.query.filter_by(
                employee_id=item.employee_id, month=payroll.month, year=payroll.year
            ).first()
            if not existing_slip:
                slip_num = f"YULA-SLP-{payroll.year}{payroll.month:02d}-{item.employee.employee_code.split('-')[-1]}"
                pdf_name = f"{slip_num}.pdf"
                slip = Payslip(
                    payslip_number=slip_num,
                    payroll_item_id=item.id,
                    employee_id=item.employee_id,
                    month=payroll.month,
                    year=payroll.year,
                    pdf_filename=pdf_name,
                    generated_by_id=current_user.id,
                )
                db.session.add(slip)
                db.session.flush()
                generate_payslip_pdf(slip, payslip_dir)
                if item.employee.user_id:
                    create_notification(
                        user_id=item.employee.user_id,
                        title=f"Payslip Available: {payroll.period_label}",
                        message=f"Your salary payslip for {payroll.period_label} (Net: INR {item.net_salary:,.2f}) is ready.",
                        category="Payroll",
                        link_url="/payroll/my-payslips",
                    )

        log_audit(
            "PAYROLL_APPROVED",
            "Payroll",
            record_id=payroll.id,
            details=f"Head HR approved {payroll.payroll_code} and generated {len(items)} payslips.",
        )
        notify_roles(
            [Role.EXECUTIVE_HR],
            f"Payroll Approved: {payroll.period_label}",
            f"Head HR approved {payroll.payroll_code}. Payslips generated.",
            category="Payroll",
            link_url=f"/payroll/{payroll.id}",
        )
        flash(f"Payroll approved, locked, and {len(items)} PDF payslips generated.", "success")
    else:
        log_audit(
            "PAYROLL_REJECTED",
            "Payroll",
            record_id=payroll.id,
            details=f"Head HR rejected {payroll.payroll_code}: {remarks}",
        )
        notify_roles(
            [Role.EXECUTIVE_HR],
            f"Payroll Rejected: {payroll.period_label}",
            f"Head HR rejected {payroll.payroll_code}. Remarks: {remarks or 'None'}",
            category="Payroll",
            link_url=f"/payroll/{payroll.id}",
        )
        flash("Payroll rejected and returned to Executive HR.", "warning")

    db.session.commit()
    return redirect(url_for("payroll.payroll_detail", payroll_id=payroll.id))


@payroll_bp.route("/items/<int:item_id>/adjust", methods=["POST"])
@head_hr_required
def adjust_locked_item(item_id: int):
    """Authorized Head HR post-approval adjustment with audit history."""
    item = PayrollItem.query.get_or_404(item_id)
    payroll = item.payroll
    adj_type = request.form.get("adjustment_type", "Addition").strip()
    reason = request.form.get("reason", "").strip()
    try:
        amount = Decimal(request.form.get("amount", "0").strip())
    except InvalidOperation:
        flash("Invalid adjustment amount.", "danger")
        return redirect(url_for("payroll.payroll_detail", payroll_id=payroll.id))

    if amount <= 0 or not reason:
        flash("Positive amount and adjustment reason are required.", "danger")
        return redirect(url_for("payroll.payroll_detail", payroll_id=payroll.id))

    adj = PayrollAdjustment(
        payroll_item_id=item.id,
        adjustment_type=adj_type,
        amount=amount,
        reason=reason,
        created_by_id=current_user.id,
        approved_by_id=current_user.id,
    )
    db.session.add(adj)

    if adj_type == "Addition":
        item.other_allowances = Decimal(item.other_allowances) + amount
        item.gross_salary = Decimal(item.gross_salary) + amount
        item.net_salary = Decimal(item.net_salary) + amount
    else:
        item.other_deductions = Decimal(item.other_deductions) + amount
        item.total_deductions = Decimal(item.total_deductions) + amount
        item.net_salary = max(Decimal("0.00"), Decimal(item.net_salary) - amount)

    recompute_payroll_totals(payroll)
    if item.payslip:
        generate_payslip_pdf(item.payslip, current_app.config["PAYSLIP_UPLOAD_FOLDER"])

    log_audit(
        "PAYROLL_ADJUSTMENT",
        "Payroll",
        record_id=item.id,
        details=f"Head HR {adj_type} INR {amount} on {item.employee.employee_code} ({payroll.payroll_code}): {reason}",
    )
    db.session.commit()
    flash("Authorized payroll adjustment recorded.", "success")
    return redirect(url_for("payroll.payroll_detail", payroll_id=payroll.id))


# ---------------- SALARY STRUCTURES ----------------


@payroll_bp.route("/salary-structures")
@hr_required
def salary_structures_list():
    employees = Employee.query.order_by(Employee.employee_code).all()
    active_map = {
        ss.employee_id: ss
        for ss in SalaryStructure.query.filter_by(is_active=True).all()
    }
    return render_template(
        "payroll/salary_structures.html",
        employees=employees,
        active_map=active_map,
    )


@payroll_bp.route("/salary-structures/<int:employee_id>", methods=["GET", "POST"])
@hr_required
def salary_structure_manage(employee_id: int):
    employee = Employee.query.get_or_404(employee_id)
    current_ss = (
        SalaryStructure.query.filter_by(employee_id=employee.id, is_active=True)
        .order_by(SalaryStructure.effective_from.desc())
        .first()
    )
    form = SalaryStructureForm(obj=current_ss)
    if request.method == "GET":
        form.effective_from.data = date.today()
        if not current_ss:
            form.basic_salary.data = employee.basic_salary

    if form.validate_on_submit():
        # Archive previous active salary structure without mutating historical approved payroll
        SalaryStructure.query.filter_by(employee_id=employee.id, is_active=True).update(
            {"is_active": False, "effective_to": form.effective_from.data}
        )
        new_ss = SalaryStructure(
            employee_id=employee.id,
            effective_from=form.effective_from.data,
            is_active=True,
            basic_salary=form.basic_salary.data,
            hra=form.hra.data,
            conveyance_allowance=form.conveyance_allowance.data,
            special_allowance=form.special_allowance.data,
            other_allowances=form.other_allowances.data,
            overtime_hourly_rate=form.overtime_hourly_rate.data,
            pf_applicable=form.pf_applicable.data,
            pf_rate=form.pf_rate.data,
            esi_applicable=form.esi_applicable.data,
            esi_rate=form.esi_rate.data,
            pt_applicable=form.pt_applicable.data,
            pt_amount=form.pt_amount.data,
            other_deductions_default=form.other_deductions_default.data,
            notes=form.notes.data,
            created_by_id=current_user.id,
        )
        employee.basic_salary = form.basic_salary.data
        db.session.add(new_ss)
        log_audit(
            "SALARY_STRUCTURE_UPDATED",
            "Payroll",
            record_id=employee.id,
            details=f"Updated salary structure for {employee.employee_code} (Gross Base: INR {new_ss.monthly_gross_base})",
        )
        db.session.commit()
        flash(f"New salary structure saved for {employee.full_name}.", "success")
        return redirect(url_for("payroll.salary_structure_manage", employee_id=employee.id))

    history = (
        SalaryStructure.query.filter_by(employee_id=employee.id)
        .order_by(SalaryStructure.effective_from.desc())
        .all()
    )
    return render_template(
        "payroll/salary_structure_form.html",
        employee=employee,
        form=form,
        history=history,
    )


@payroll_bp.route("/salary-structures/import", methods=["GET", "POST"])
@hr_required
def import_salary_structures():
    summary = None
    if request.method == "POST":
        excel_file = request.files.get("excel_file")
        if not excel_file or not excel_file.filename:
            flash("Please select an Excel file.", "warning")
        else:
            summary = import_salary_structures_from_excel(excel_file, current_user)
            if summary["imported"] > 0:
                flash(f"Imported {summary['imported']} salary structure(s).", "success")
            elif summary["errors"]:
                flash("Validation errors found.", "danger")
    return render_template("payroll/import_salary.html", summary=summary)


@payroll_bp.route("/salary-structures/template")
@hr_required
def salary_template():
    return send_file(
        generate_salary_template_excel(),
        as_attachment=True,
        download_name="yula_salary_structures_template.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


# ---------------- PAYSLIPS ----------------


@payroll_bp.route("/payslips")
@hr_required
def payslips_list():
    month = request.args.get("month", type=int)
    year = request.args.get("year", type=int)
    emp_id = request.args.get("employee_id", type=int)

    q = Payslip.query.join(Employee)
    if month:
        q = q.filter(Payslip.month == month)
    if year:
        q = q.filter(Payslip.year == year)
    if emp_id:
        q = q.filter(Payslip.employee_id == emp_id)

    payslips = q.order_by(Payslip.year.desc(), Payslip.month.desc(), Employee.employee_code).all()
    employees = Employee.query.order_by(Employee.employee_code).all()
    return render_template(
        "payroll/payslips_list.html",
        payslips=payslips,
        employees=employees,
        selected_month=month,
        selected_year=year,
        selected_emp_id=emp_id,
    )


@payroll_bp.route("/my-payslips")
@login_required
def my_payslips():
    employee = current_user.employee
    if not employee:
        flash("No employee profile linked to your account.", "warning")
        return redirect(url_for("dashboard.index"))

    payslips = (
        Payslip.query.filter_by(employee_id=employee.id)
        .order_by(Payslip.year.desc(), Payslip.month.desc())
        .all()
    )
    active_structure = (
        SalaryStructure.query.filter_by(employee_id=employee.id, is_active=True)
        .order_by(SalaryStructure.effective_from.desc())
        .first()
    )
    return render_template(
        "payroll/my_payslips.html",
        employee=employee,
        payslips=payslips,
        active_structure=active_structure,
    )


@payroll_bp.route("/payslips/<int:payslip_id>/download")
@login_required
def download_payslip(payslip_id: int):
    payslip = Payslip.query.get_or_404(payslip_id)

    # Strict authorization: HR or the owning employee ONLY
    if not current_user.is_hr:
        if not current_user.employee or current_user.employee.id != payslip.employee_id:
            abort(403)

    if payslip.payroll_item.payroll.status not in {Payroll.STATUS_APPROVED, Payroll.STATUS_PAID}:
        abort(403)

    payslip_dir = current_app.config["PAYSLIP_UPLOAD_FOLDER"]
    try:
        full_path = safe_join_path(payslip_dir, payslip.pdf_filename)
    except ValueError:
        abort(403)

    if not os.path.exists(full_path):
        generate_payslip_pdf(payslip, payslip_dir)

    return send_from_directory(
        payslip_dir,
        os.path.basename(full_path),
        as_attachment=True,
        download_name=payslip.pdf_filename,
        mimetype="application/pdf",
    )


@payroll_bp.route("/<int:payroll_id>/export")
@hr_required
def export_payroll_excel(payroll_id: int):
    payroll = Payroll.query.get_or_404(payroll_id)
    rows = []
    for item in payroll.items.join(Employee).order_by(Employee.employee_code).all():
        rows.append(
            {
                "Employee ID": item.employee.employee_code,
                "Name": item.employee.full_name,
                "Department": item.employee.department.name if item.employee.department else "",
                "Working Days": float(item.total_working_days),
                "Present Days": float(item.present_days),
                "Unpaid Leave": float(item.unpaid_leave_days),
                "OT Hours": float(item.overtime_hours),
                "Basic": float(item.basic_salary),
                "HRA": float(item.hra),
                "Conveyance": float(item.conveyance_allowance),
                "Special": float(item.special_allowance),
                "Other Allowances": float(item.other_allowances),
                "Overtime Pay": float(item.overtime_amount),
                "Gross Salary": float(item.gross_salary),
                "PF": float(item.pf_deduction),
                "ESI": float(item.esi_deduction),
                "PT": float(item.professional_tax),
                "Unpaid Leave Ded.": float(item.unpaid_leave_deduction),
                "Other Ded.": float(item.other_deductions),
                "Total Deductions": float(item.total_deductions),
                "Net Salary": float(item.net_salary),
            }
        )
    df = pd.DataFrame(rows)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Payroll")
    buf.seek(0)
    return send_file(
        buf,
        as_attachment=True,
        download_name=f"{payroll.payroll_code}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
