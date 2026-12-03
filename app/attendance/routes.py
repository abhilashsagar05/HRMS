import calendar
import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import pandas as pd
from flask import flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from app.attendance import attendance_bp
from app.attendance.services import (
    generate_attendance_template_excel,
    get_monthly_attendance_summary,
    import_attendance_from_excel,
)
from app.extensions import db
from app.models.attendance import Attendance
from app.models.employee import Employee
from app.models.settings import SystemSetting
from app.utils.audit_service import log_audit
from app.utils.decorators import hr_required


@attendance_bp.route("/", methods=["GET", "POST"])
@hr_required
def index():
    today = date.today()
    month = request.args.get("month", today.month, type=int)
    year = request.args.get("year", today.year, type=int)
    selected_date_str = request.args.get("date", today.isoformat())
    try:
        selected_date = date.fromisoformat(selected_date_str)
    except ValueError:
        selected_date = today

    if request.method == "POST":
        action = request.form.get("action", "single")
        if action == "single":
            emp_id = request.form.get("employee_id", type=int)
            att_date_str = request.form.get("date", "").strip()
            status = request.form.get("status", Attendance.STATUS_PRESENT).strip()
            check_in_str = request.form.get("check_in", "").strip()
            check_out_str = request.form.get("check_out", "").strip()
            ot_str = request.form.get("overtime_hours", "0").strip() or "0"
            remarks = request.form.get("remarks", "").strip()

            try:
                att_date = date.fromisoformat(att_date_str)
            except ValueError:
                flash("Invalid attendance date.", "danger")
                return redirect(url_for("attendance.index"))

            if status not in Attendance.STATUSES:
                flash("Invalid attendance status.", "danger")
                return redirect(url_for("attendance.index"))

            existing = Attendance.query.filter_by(employee_id=emp_id, date=att_date).first()
            if existing:
                flash("Duplicate attendance entry blocked for this employee and date. Use Edit instead.", "warning")
                return redirect(url_for("attendance.index", date=att_date.isoformat()))

            try:
                ci = datetime.strptime(check_in_str, "%H:%M").time() if check_in_str else None
                co = datetime.strptime(check_out_str, "%H:%M").time() if check_out_str else None
                ot = Decimal(ot_str)
            except (ValueError, InvalidOperation):
                flash("Invalid time or overtime value.", "danger")
                return redirect(url_for("attendance.index"))

            rec = Attendance(
                employee_id=emp_id,
                date=att_date,
                status=status,
                check_in=ci,
                check_out=co,
                overtime_hours=ot,
                remarks=remarks or None,
                recorded_by_id=current_user.id,
            )
            db.session.add(rec)
            log_audit(
                "ATTENDANCE_RECORDED",
                "Attendance",
                record_id=emp_id,
                details=f"Recorded {status} for employee_id={emp_id} on {att_date}",
            )
            db.session.commit()
            flash("Attendance recorded.", "success")
            return redirect(url_for("attendance.index", date=att_date.isoformat()))

    active_employees = (
        Employee.query.filter_by(employment_status=Employee.STATUS_ACTIVE)
        .order_by(Employee.employee_code)
        .all()
    )
    day_records = (
        Attendance.query.filter_by(date=selected_date)
        .join(Employee)
        .order_by(Employee.employee_code)
        .all()
    )

    working_days = int(SystemSetting.get_value("working_days_per_month", "26") or 26)
    monthly_summaries = [
        {
            "employee": emp,
            "summary": get_monthly_attendance_summary(emp.id, month, year, working_days),
        }
        for emp in active_employees
    ]

    return render_template(
        "attendance/index.html",
        employees=active_employees,
        day_records=day_records,
        selected_date=selected_date,
        month=month,
        year=year,
        month_name=calendar.month_name[month],
        statuses=Attendance.STATUSES,
        monthly_summaries=monthly_summaries,
    )


@attendance_bp.route("/<int:att_id>/edit", methods=["POST"])
@hr_required
def edit_attendance(att_id: int):
    rec = Attendance.query.get_or_404(att_id)
    status = request.form.get("status", rec.status).strip()
    ot_str = request.form.get("overtime_hours", "0").strip() or "0"
    remarks = request.form.get("remarks", "").strip()

    if status not in Attendance.STATUSES:
        flash("Invalid status.", "danger")
        return redirect(url_for("attendance.index", date=rec.date.isoformat()))

    try:
        ot = Decimal(ot_str)
    except InvalidOperation:
        flash("Invalid overtime hours.", "danger")
        return redirect(url_for("attendance.index", date=rec.date.isoformat()))

    rec.status = status
    rec.overtime_hours = ot
    rec.remarks = remarks or None
    log_audit(
        "ATTENDANCE_UPDATED",
        "Attendance",
        record_id=rec.id,
        details=f"Updated attendance for emp={rec.employee_id} on {rec.date} -> {status}",
    )
    db.session.commit()
    flash("Attendance record updated.", "success")
    return redirect(url_for("attendance.index", date=rec.date.isoformat()))


@attendance_bp.route("/import", methods=["GET", "POST"])
@hr_required
def import_attendance():
    summary = None
    if request.method == "POST":
        excel_file = request.files.get("excel_file")
        if not excel_file or not excel_file.filename:
            flash("Please choose an Excel file.", "warning")
        else:
            summary = import_attendance_from_excel(excel_file, current_user)
            if summary["imported"] > 0:
                flash(f"Imported {summary['imported']} attendance record(s).", "success")
            elif summary["errors"]:
                flash("Import validation issues found.", "danger")
    return render_template("attendance/import.html", summary=summary)


@attendance_bp.route("/template")
@hr_required
def attendance_template():
    return send_file(
        generate_attendance_template_excel(),
        as_attachment=True,
        download_name="yula_attendance_template.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@attendance_bp.route("/export")
@hr_required
def export_attendance():
    today = date.today()
    month = request.args.get("month", today.month, type=int)
    year = request.args.get("year", today.year, type=int)
    working_days = int(SystemSetting.get_value("working_days_per_month", "26") or 26)
    employees = Employee.query.filter_by(employment_status=Employee.STATUS_ACTIVE).order_by(Employee.employee_code).all()
    rows = []
    for emp in employees:
        s = get_monthly_attendance_summary(emp.id, month, year, working_days)
        rows.append(
            {
                "Employee ID": emp.employee_code,
                "Name": emp.full_name,
                "Department": emp.department.name if emp.department else "",
                "Month": f"{calendar.month_name[month]} {year}",
                "Working Days": float(s["total_working_days"]),
                "Present Days": float(s["present_days"]),
                "Paid Leave": float(s["paid_leave_days"]),
                "Unpaid Leave": float(s["unpaid_leave_days"]),
                "Overtime Hours": float(s["overtime_hours"]),
            }
        )
    df = pd.DataFrame(rows)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Attendance Summary")
    buf.seek(0)
    return send_file(
        buf,
        as_attachment=True,
        download_name=f"yula_attendance_{year}_{month:02d}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@attendance_bp.route("/my-attendance")
@login_required
def my_attendance():
    employee = current_user.employee
    if not employee:
        flash("No employee profile linked to your account.", "warning")
        return redirect(url_for("dashboard.index"))

    today = date.today()
    month = request.args.get("month", today.month, type=int)
    year = request.args.get("year", today.year, type=int)
    working_days = int(SystemSetting.get_value("working_days_per_month", "26") or 26)
    summary = get_monthly_attendance_summary(employee.id, month, year, working_days)

    last_day = calendar.monthrange(year, month)[1]
    records = (
        Attendance.query.filter(
            Attendance.employee_id == employee.id,
            Attendance.date >= date(year, month, 1),
            Attendance.date <= date(year, month, last_day),
        )
        .order_by(Attendance.date.desc())
        .all()
    )
    return render_template(
        "attendance/my_attendance.html",
        employee=employee,
        records=records,
        summary=summary,
        month=month,
        year=year,
        month_name=calendar.month_name[month],
    )
