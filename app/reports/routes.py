import io
from collections import defaultdict
from datetime import date
from decimal import Decimal
import pandas as pd
from flask import render_template, request, send_file
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import func
from app.extensions import db
from app.models.candidate import Candidate
from app.models.employee import Department, Employee
from app.models.job import JobOpening
from app.models.payroll import Payroll, PayrollItem
from app.models.settings import SystemSetting
from app.reports import reports_bp
from app.utils.audit_service import log_audit
from app.utils.decorators import hr_required


def _build_pdf_report(title: str, headers: list[str], rows: list[list[str]]) -> io.BytesIO:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), topMargin=24, bottomMargin=24, leftMargin=24, rightMargin=24)
    styles = getSampleStyleSheet()
    company_name = SystemSetting.get_value("company_name", "YULA CONSTRUCTIONS")

    elements = [
        Paragraph(f"<b>{company_name}</b> &mdash; {title}", styles["Heading2"]),
        Paragraph(f"Generated on: {date.today().strftime('%d %b %Y')}", styles["Normal"]),
        Spacer(1, 12),
    ]
    data = [headers] + (rows if rows else [["No records found"] + [""] * (len(headers) - 1)])
    tbl = Table(data, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F2547")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(tbl)
    doc.build(elements)
    buf.seek(0)
    return buf


@reports_bp.route("/")
@hr_required
def index():
    start_str = request.args.get("start_date", "").strip()
    end_str = request.args.get("end_date", "").strip()
    dept_id = request.args.get("department_id", type=int)
    emp_id = request.args.get("employee_id", type=int)

    start_dt = date.fromisoformat(start_str) if start_str else None
    end_dt = date.fromisoformat(end_str) if end_str else None

    # Recruitment Analytics
    cand_q = Candidate.query
    if start_dt:
        cand_q = cand_q.filter(Candidate.registration_date >= start_dt)
    if end_dt:
        cand_q = cand_q.filter(Candidate.registration_date <= end_dt)
    candidates = cand_q.all()

    total_candidates = len(candidates)
    shortlisted = sum(1 for c in candidates if c.status == Candidate.STATUS_SHORTLISTED)
    selected = sum(1 for c in candidates if c.status == Candidate.STATUS_SELECTED)
    rejected = sum(1 for c in candidates if c.status == Candidate.STATUS_REJECTED)
    conversion_rate = round((selected / total_candidates) * 100, 1) if total_candidates else 0.0

    by_source = defaultdict(int)
    by_position = defaultdict(int)
    by_experience = {"0-2 yrs": 0, "2-5 yrs": 0, "5-10 yrs": 0, "10+ yrs": 0}
    monthly_hiring = defaultdict(int)
    for c in candidates:
        by_source[c.recruitment_source] += 1
        by_position[c.applied_position] += 1
        exp = float(c.total_experience or 0)
        if exp < 2:
            by_experience["0-2 yrs"] += 1
        elif exp < 5:
            by_experience["2-5 yrs"] += 1
        elif exp < 10:
            by_experience["5-10 yrs"] += 1
        else:
            by_experience["10+ yrs"] += 1
        if c.status == Candidate.STATUS_SELECTED and c.registration_date:
            monthly_hiring[c.registration_date.strftime("%Y-%m")] += 1

    vacancy_stats = []
    for job in JobOpening.query.order_by(JobOpening.created_at.desc()).all():
        apps = job.candidates.all()
        vacancy_stats.append(
            {
                "job_code": job.job_code,
                "title": job.title,
                "vacancies": job.vacancies,
                "applicants": len(apps),
                "shortlisted": sum(1 for a in apps if a.status == Candidate.STATUS_SHORTLISTED),
                "selected": sum(1 for a in apps if a.status == Candidate.STATUS_SELECTED),
                "status": job.status,
            }
        )

    # Employee Analytics
    emp_q = Employee.query
    if dept_id:
        emp_q = emp_q.filter(Employee.department_id == dept_id)
    if emp_id:
        emp_q = emp_q.filter(Employee.id == emp_id)
    employees_filtered = emp_q.all()

    emp_by_dept = defaultdict(int)
    emp_by_desig = defaultdict(int)
    active_count = 0
    inactive_count = 0
    for e in employees_filtered:
        emp_by_dept[e.department.name if e.department else "Unassigned"] += 1
        emp_by_desig[e.designation] += 1
        if e.employment_status == Employee.STATUS_ACTIVE:
            active_count += 1
        else:
            inactive_count += 1

    # Payroll Analytics
    payrolls = Payroll.query.order_by(Payroll.year.desc(), Payroll.month.desc()).all()
    dept_payroll = defaultdict(lambda: {"gross": Decimal("0"), "deductions": Decimal("0"), "net": Decimal("0")})
    latest_payroll = payrolls[0] if payrolls else None
    if latest_payroll:
        item_q = latest_payroll.items.join(Employee)
        if dept_id:
            item_q = item_q.filter(Employee.department_id == dept_id)
        if emp_id:
            item_q = item_q.filter(PayrollItem.employee_id == emp_id)
        for item in item_q.all():
            dname = item.employee.department.name if item.employee.department else "Unassigned"
            dept_payroll[dname]["gross"] += Decimal(item.gross_salary or 0)
            dept_payroll[dname]["deductions"] += Decimal(item.total_deductions or 0)
            dept_payroll[dname]["net"] += Decimal(item.net_salary or 0)

    salary_history = []
    if emp_id:
        salary_history = (
            PayrollItem.query.filter_by(employee_id=emp_id)
            .join(Payroll)
            .order_by(Payroll.year.desc(), Payroll.month.desc())
            .all()
        )

    return render_template(
        "reports/index.html",
        departments=Department.query.order_by(Department.name).all(),
        employees=Employee.query.order_by(Employee.employee_code).all(),
        start_date=start_str,
        end_date=end_str,
        selected_dept_id=dept_id,
        selected_emp_id=emp_id,
        rec_summary={
            "total": total_candidates,
            "shortlisted": shortlisted,
            "selected": selected,
            "rejected": rejected,
            "conversion_rate": conversion_rate,
            "by_source": dict(by_source),
            "by_position": dict(by_position),
            "by_experience": by_experience,
            "monthly_hiring": dict(sorted(monthly_hiring.items())),
        },
        vacancy_stats=vacancy_stats,
        emp_summary={
            "total": len(employees_filtered),
            "active": active_count,
            "inactive": inactive_count,
            "by_dept": dict(emp_by_dept),
            "by_desig": dict(emp_by_desig),
        },
        payrolls=payrolls,
        latest_payroll=latest_payroll,
        dept_payroll=dict(dept_payroll),
        salary_history=salary_history,
    )


@reports_bp.route("/export/<string:report_type>/<string:fmt>")
@hr_required
def export_report(report_type: str, fmt: str):
    if report_type == "recruitment":
        cands = Candidate.query.order_by(Candidate.created_at.desc()).all()
        headers = ["Code", "Name", "Position", "Experience", "Source", "Status", "Reg Date"]
        rows = [
            [
                c.candidate_code,
                c.full_name,
                c.applied_position,
                f"{c.total_experience}y",
                c.recruitment_source,
                c.status,
                c.registration_date.isoformat(),
            ]
            for c in cands
        ]
        title = "Recruitment Analytics Report"
    elif report_type == "employees":
        emps = Employee.query.order_by(Employee.employee_code).all()
        headers = ["Employee ID", "Name", "Department", "Designation", "Type", "Status", "Joined"]
        rows = [
            [
                e.employee_code,
                e.full_name,
                e.department.name if e.department else "-",
                e.designation,
                e.employment_type,
                e.employment_status,
                e.date_of_joining.isoformat(),
            ]
            for e in emps
        ]
        title = "Employee Directory Report"
    else:
        payrolls = Payroll.query.order_by(Payroll.year.desc(), Payroll.month.desc()).all()
        headers = ["Payroll Code", "Period", "Status", "Total Gross", "Total Deductions", "Total Net"]
        rows = [
            [
                p.payroll_code,
                p.period_label,
                p.status,
                f"{p.total_gross:,.2f}",
                f"{p.total_deductions:,.2f}",
                f"{p.total_net:,.2f}",
            ]
            for p in payrolls
        ]
        title = "Monthly Payroll Summary Report"

    log_audit("REPORT_EXPORTED", "Reports", details=f"Exported {report_type} report as {fmt}")
    db.session.commit()

    if fmt == "pdf":
        buf = _build_pdf_report(title, headers, rows)
        return send_file(
            buf,
            as_attachment=True,
            download_name=f"yula_{report_type}_report.pdf",
            mimetype="application/pdf",
        )

    df = pd.DataFrame(rows, columns=headers)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=report_type.title())
    buf.seek(0)
    return send_file(
        buf,
        as_attachment=True,
        download_name=f"yula_{report_type}_report.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
