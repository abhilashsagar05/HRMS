import calendar
import io
from datetime import date, datetime
from decimal import Decimal
import pandas as pd
from app.extensions import db
from app.models.attendance import Attendance
from app.models.employee import Employee
from app.models.leave import LeaveRequest
from app.utils.audit_service import log_audit


def get_monthly_attendance_summary(
    employee_id: int, month: int, year: int, default_working_days: int = 26
) -> dict:
    """Summarize attendance and approved unpaid leaves for payroll calculation."""
    last_day = calendar.monthrange(year, month)[1]
    start_dt = date(year, month, 1)
    end_dt = date(year, month, last_day)

    records = Attendance.query.filter(
        Attendance.employee_id == employee_id,
        Attendance.date >= start_dt,
        Attendance.date <= end_dt,
    ).all()

    counts = {s: Decimal("0") for s in Attendance.STATUSES}
    overtime_hours = Decimal("0")
    for rec in records:
        counts[rec.status] = counts.get(rec.status, Decimal("0")) + Decimal("1")
        overtime_hours += Decimal(rec.overtime_hours or 0)

    # Also check approved unpaid leave requests overlapping this month that might not have attendance rows
    unpaid_leaves = LeaveRequest.query.filter(
        LeaveRequest.employee_id == employee_id,
        LeaveRequest.status == LeaveRequest.STATUS_APPROVED,
        LeaveRequest.is_unpaid.is_(True),
        LeaveRequest.start_date <= end_dt,
        LeaveRequest.end_date >= start_dt,
    ).all()

    approved_unpaid_days = Decimal("0")
    recorded_unpaid_dates = {
        r.date for r in records if r.status in {Attendance.STATUS_UNPAID_LEAVE, Attendance.STATUS_ABSENT}
    }
    for lr in unpaid_leaves:
        cur = max(lr.start_date, start_dt)
        stop = min(lr.end_date, end_dt)
        while cur <= stop:
            if cur not in recorded_unpaid_dates:
                approved_unpaid_days += Decimal("1")
            cur = date.fromordinal(cur.toordinal() + 1)

    present_equiv = (
        counts[Attendance.STATUS_PRESENT]
        + (counts[Attendance.STATUS_HALF_DAY] * Decimal("0.5"))
        + counts[Attendance.STATUS_HOLIDAY]
        + counts[Attendance.STATUS_WEEKLY_OFF]
    )
    paid_leave_days = counts[Attendance.STATUS_PAID_LEAVE]
    unpaid_leave_days = (
        counts[Attendance.STATUS_UNPAID_LEAVE]
        + counts[Attendance.STATUS_ABSENT]
        + (counts[Attendance.STATUS_HALF_DAY] * Decimal("0.5"))
        + approved_unpaid_days
    )

    # If no attendance records exist for the month, default to full working days minus approved unpaid leave
    if not records:
        total_wd = Decimal(str(default_working_days))
        unpaid_leave_days = min(total_wd, approved_unpaid_days)
        present_equiv = total_wd - unpaid_leave_days
    else:
        total_wd = Decimal(str(default_working_days))

    return {
        "total_working_days": total_wd,
        "present_days": present_equiv,
        "paid_leave_days": paid_leave_days,
        "unpaid_leave_days": unpaid_leave_days,
        "overtime_hours": overtime_hours,
        "raw_records_count": len(records),
    }


def generate_attendance_template_excel() -> io.BytesIO:
    columns = ["employee_code", "date", "status", "check_in", "check_out", "overtime_hours", "remarks"]
    sample = [
        {
            "employee_code": "YULA-EMP-0001",
            "date": date.today().isoformat(),
            "status": "Present",
            "check_in": "09:00",
            "check_out": "18:00",
            "overtime_hours": 0,
            "remarks": "On site",
        }
    ]
    df = pd.DataFrame(sample, columns=columns)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Attendance")
    buf.seek(0)
    return buf


def import_attendance_from_excel(file_storage, user) -> dict:
    summary = {"total": 0, "imported": 0, "failed": 0, "duplicates": 0, "errors": []}
    try:
        df = pd.read_excel(file_storage)
    except Exception as exc:
        summary["errors"].append(f"Cannot read Excel file: {exc}")
        return summary

    df.columns = [str(c).strip().lower() for c in df.columns]
    required = {"employee_code", "date", "status"}
    missing = required - set(df.columns)
    if missing:
        summary["errors"].append(f"Missing required columns: {', '.join(sorted(missing))}")
        return summary

    emp_map = {e.employee_code.upper(): e.id for e in Employee.query.all()}
    summary["total"] = len(df)
    staged = []
    seen_keys = set()

    for idx, row in df.iterrows():
        row_num = idx + 2
        emp_code = str(row.get("employee_code", "") or "").strip().upper()
        status = str(row.get("status", "") or "").strip()

        if emp_code not in emp_map:
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Unknown employee_code '{emp_code}'.")
            continue
        if status not in Attendance.STATUSES:
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Invalid status '{status}'.")
            continue

        try:
            att_date = pd.to_datetime(row.get("date")).date()
        except Exception:
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Invalid date.")
            continue

        emp_id = emp_map[emp_code]
        key = (emp_id, att_date)
        if key in seen_keys or Attendance.query.filter_by(employee_id=emp_id, date=att_date).first():
            summary["duplicates"] += 1
            summary["errors"].append(f"Row {row_num}: Duplicate attendance for {emp_code} on {att_date}.")
            continue
        seen_keys.add(key)

        def _parse_time(val):
            if pd.isna(val) or str(val).strip() == "":
                return None
            if hasattr(val, "hour"):
                return val.time() if hasattr(val, "time") else val
            return datetime.strptime(str(val).strip()[:5], "%H:%M").time()

        try:
            ci = _parse_time(row.get("check_in"))
            co = _parse_time(row.get("check_out"))
        except Exception:
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Invalid check_in/check_out time (use HH:MM).")
            continue

        ot = Decimal("0")
        if pd.notna(row.get("overtime_hours")):
            try:
                ot = Decimal(str(row.get("overtime_hours")))
            except Exception:
                summary["failed"] += 1
                summary["errors"].append(f"Row {row_num}: Invalid overtime_hours.")
                continue

        staged.append(
            Attendance(
                employee_id=emp_id,
                date=att_date,
                status=status,
                check_in=ci,
                check_out=co,
                overtime_hours=ot,
                remarks=str(row.get("remarks", "") or "").strip() or None,
                recorded_by_id=user.id,
            )
        )

    if summary["failed"] > 0:
        return summary

    for rec in staged:
        db.session.add(rec)
        summary["imported"] += 1

    if summary["imported"] > 0:
        log_audit(
            "ATTENDANCE_EXCEL_IMPORT",
            "Attendance",
            details=f"Imported {summary['imported']} attendance entries.",
            user_id=user.id,
        )
        db.session.commit()
    return summary
