import calendar
import io
import os
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from app.extensions import db
from app.models.employee import Employee
from app.models.payroll import Payroll, PayrollItem, Payslip, SalaryStructure
from app.models.settings import SystemSetting
from app.utils.audit_service import log_audit
from app.utils.file_security import safe_join_path

TWO_PLACES = Decimal("0.01")


def _money(val) -> Decimal:
    return Decimal(str(val or 0)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def calculate_payroll_item_amounts(
    structure: SalaryStructure | None,
    basic_fallback: Decimal,
    total_working_days: Decimal,
    present_days: Decimal,
    paid_leave_days: Decimal,
    unpaid_leave_days: Decimal,
    overtime_hours: Decimal,
    other_deductions_override: Decimal | None = None,
    overtime_multiplier: Decimal = Decimal("1.5"),
) -> dict:
    """Decimal-safe backend payroll calculation."""
    wd = Decimal(str(total_working_days or 26))
    if wd <= 0:
        wd = Decimal("26")
    unpaid_days = max(Decimal("0"), Decimal(str(unpaid_leave_days or 0)))
    ot_hours = max(Decimal("0"), Decimal(str(overtime_hours or 0)))

    if structure:
        basic = _money(structure.basic_salary)
        hra = _money(structure.hra)
        conveyance = _money(structure.conveyance_allowance)
        special = _money(structure.special_allowance)
        other_all = _money(structure.other_allowances)
        ot_rate = _money(structure.overtime_hourly_rate)
        pf_applicable = structure.pf_applicable
        pf_rate = Decimal(str(structure.pf_rate or 0))
        esi_applicable = structure.esi_applicable
        esi_rate = Decimal(str(structure.esi_rate or 0))
        pt_applicable = structure.pt_applicable
        pt_amount = _money(structure.pt_amount)
        default_other_ded = _money(structure.other_deductions_default)
    else:
        basic = _money(basic_fallback)
        hra = Decimal("0.00")
        conveyance = Decimal("0.00")
        special = Decimal("0.00")
        other_all = Decimal("0.00")
        ot_rate = Decimal("0.00")
        pf_applicable = False
        pf_rate = Decimal("0")
        esi_applicable = False
        esi_rate = Decimal("0")
        pt_applicable = False
        pt_amount = Decimal("0.00")
        default_other_ded = Decimal("0.00")

    base_gross = basic + hra + conveyance + special + other_all

    if ot_hours > 0:
        if ot_rate > 0:
            overtime_amount = _money(ot_hours * ot_rate)
        elif basic > 0:
            hourly = basic / (wd * Decimal("8"))
            overtime_amount = _money(hourly * overtime_multiplier * ot_hours)
        else:
            overtime_amount = Decimal("0.00")
    else:
        overtime_amount = Decimal("0.00")

    gross_salary = _money(base_gross + overtime_amount)

    # Attendance-based unpaid leave deduction
    unpaid_leave_deduction = (
        _money((base_gross / wd) * unpaid_days) if unpaid_days > 0 else Decimal("0.00")
    )
    unpaid_leave_deduction = min(unpaid_leave_deduction, base_gross)

    # Statutory deductions (only if configured for this employee)
    pf_deduction = _money((basic * pf_rate) / Decimal("100")) if pf_applicable else Decimal("0.00")
    esi_deduction = (
        _money((gross_salary * esi_rate) / Decimal("100")) if esi_applicable else Decimal("0.00")
    )
    professional_tax = pt_amount if pt_applicable else Decimal("0.00")
    other_deductions = (
        _money(other_deductions_override)
        if other_deductions_override is not None
        else default_other_ded
    )

    total_deductions = _money(
        pf_deduction
        + esi_deduction
        + professional_tax
        + unpaid_leave_deduction
        + other_deductions
    )
    net_salary = max(Decimal("0.00"), _money(gross_salary - total_deductions))

    return {
        "basic_salary": basic,
        "hra": hra,
        "conveyance_allowance": conveyance,
        "special_allowance": special,
        "other_allowances": other_all,
        "overtime_amount": overtime_amount,
        "gross_salary": gross_salary,
        "pf_deduction": pf_deduction,
        "esi_deduction": esi_deduction,
        "professional_tax": professional_tax,
        "unpaid_leave_deduction": unpaid_leave_deduction,
        "other_deductions": other_deductions,
        "total_deductions": total_deductions,
        "net_salary": net_salary,
    }


def recompute_payroll_totals(payroll: Payroll) -> None:
    items = payroll.items.all()
    payroll.total_gross = _money(sum((Decimal(str(i.gross_salary or 0)) for i in items), Decimal("0")))
    payroll.total_deductions = _money(
        sum((Decimal(str(i.total_deductions or 0)) for i in items), Decimal("0"))
    )
    payroll.total_net = _money(sum((Decimal(str(i.net_salary or 0)) for i in items), Decimal("0")))


def generate_payslip_pdf(payslip: Payslip, output_dir: str) -> str:
    """Generate a professional PDF payslip using ReportLab and return the full file path."""
    os.makedirs(output_dir, exist_ok=True)
    full_path = safe_join_path(output_dir, payslip.pdf_filename)

    item = payslip.payroll_item
    emp = payslip.employee
    company_name = SystemSetting.get_value("company_name", "YULA CONSTRUCTIONS")
    company_addr = SystemSetting.get_value("company_address", "")
    company_phone = SystemSetting.get_value("company_phone", "")
    company_email = SystemSetting.get_value("company_email", "")

    doc = SimpleDocTemplate(
        full_path,
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
    )
    styles = getSampleStyleSheet()
    navy = colors.HexColor("#0F2547")
    accent = colors.HexColor("#2563EB")
    light_bg = colors.HexColor("#F1F5F9")

    title_style = ParagraphStyle(
        "YulaTitle", parent=styles["Heading1"], fontSize=16, textColor=colors.white, alignment=1, spaceAfter=2
    )
    sub_style = ParagraphStyle(
        "YulaSub", parent=styles["Normal"], fontSize=8.5, textColor=colors.HexColor("#CBD5E1"), alignment=1
    )
    section_style = ParagraphStyle(
        "SectionHdr", parent=styles["Heading3"], fontSize=10, textColor=navy, spaceBefore=8, spaceAfter=4
    )

    elements = []

    # Header Banner
    header_tbl = Table(
        [
            [Paragraph(company_name, title_style)],
            [Paragraph(f"{company_addr} | {company_phone} | {company_email}", sub_style)],
            [Paragraph(f"<b>SALARY PAYSLIP &mdash; {calendar.month_name[payslip.month].upper()} {payslip.year}</b>", sub_style)],
        ],
        colWidths=[178 * mm],
    )
    header_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), navy),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(header_tbl)
    elements.append(Spacer(1, 8))

    # Employee & Payslip Metadata
    meta_rows = [
        ["Payslip No:", payslip.payslip_number, "Pay Period:", f"{calendar.month_name[payslip.month]} {payslip.year}"],
        ["Employee ID:", emp.employee_code, "Employee Name:", emp.full_name],
        ["Department:", emp.department.name if emp.department else "-", "Designation:", emp.designation],
        ["Date of Joining:", emp.date_of_joining.strftime("%d %b %Y"), "Bank Name:", emp.bank_name or "N/A"],
        ["Bank A/C (Masked):", emp.masked_bank_account, "PAN (Masked):", emp.masked_pan],
        [
            "Working / Present:",
            f"{item.total_working_days} / {item.present_days}",
            "Paid / Unpaid Leave:",
            f"{item.paid_leave_days} / {item.unpaid_leave_days}",
        ],
    ]
    meta_tbl = Table(meta_rows, colWidths=[34 * mm, 55 * mm, 36 * mm, 53 * mm])
    meta_tbl.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("BACKGROUND", (0, 0), (0, -1), light_bg),
                ("BACKGROUND", (2, 0), (2, -1), light_bg),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(meta_tbl)
    elements.append(Spacer(1, 10))

    # Earnings & Deductions Table
    def fmt(v):
        return f"INR {Decimal(str(v or 0)):,.2f}"

    ed_rows = [
        ["EARNINGS", "AMOUNT", "DEDUCTIONS", "AMOUNT"],
        ["Basic Salary", fmt(item.basic_salary), "Provident Fund (PF)", fmt(item.pf_deduction)],
        ["House Rent Allowance (HRA)", fmt(item.hra), "Employee State Insurance (ESI)", fmt(item.esi_deduction)],
        ["Conveyance Allowance", fmt(item.conveyance_allowance), "Professional Tax", fmt(item.professional_tax)],
        ["Special Allowance", fmt(item.special_allowance), "Unpaid Leave Deduction", fmt(item.unpaid_leave_deduction)],
        ["Other Allowances", fmt(item.other_allowances), "Other Deductions", fmt(item.other_deductions)],
        [f"Overtime ({item.overtime_hours} hrs)", fmt(item.overtime_amount), "", ""],
        ["GROSS SALARY", fmt(item.gross_salary), "TOTAL DEDUCTIONS", fmt(item.total_deductions)],
    ]
    ed_tbl = Table(ed_rows, colWidths=[56 * mm, 33 * mm, 56 * mm, 33 * mm])
    ed_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), navy),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("BACKGROUND", (0, -1), (-1, -1), light_bg),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("ALIGN", (1, 1), (1, -1), "RIGHT"),
                ("ALIGN", (3, 1), (3, -1), "RIGHT"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(ed_tbl)
    elements.append(Spacer(1, 12))

    # Net Salary Highlight Box
    net_tbl = Table(
        [["NET SALARY PAYABLE", fmt(item.net_salary)]],
        colWidths=[115 * mm, 63 * mm],
    )
    net_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), accent),
                ("TEXTCOLOR", (0, 0), (-1, -1), colors.white),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 11),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ("PADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    elements.append(net_tbl)
    elements.append(Spacer(1, 16))

    elements.append(Paragraph("Remarks & Notes", section_style))
    elements.append(
        Paragraph(
            item.remarks or "Standard monthly payroll disbursement.",
            ParagraphStyle("Note", parent=styles["Normal"], fontSize=8.5, textColor=colors.HexColor("#475569")),
        )
    )
    elements.append(Spacer(1, 20))
    elements.append(
        Paragraph(
            f"This is a computer-generated payslip issued by {company_name} via YULA HRMS. "
            "No physical signature is required.",
            ParagraphStyle("Footer", parent=styles["Normal"], fontSize=8, textColor=colors.grey, alignment=1),
        )
    )

    doc.build(elements)
    return full_path


def generate_salary_template_excel() -> io.BytesIO:
    columns = [
        "employee_code",
        "effective_from",
        "basic_salary",
        "hra",
        "conveyance_allowance",
        "special_allowance",
        "other_allowances",
        "overtime_hourly_rate",
        "pf_applicable",
        "esi_applicable",
        "pt_applicable",
    ]
    sample = [
        {
            "employee_code": "YULA-EMP-0001",
            "effective_from": date.today().isoformat(),
            "basic_salary": 32000,
            "hra": 12800,
            "conveyance_allowance": 2000,
            "special_allowance": 6000,
            "other_allowances": 0,
            "overtime_hourly_rate": 250,
            "pf_applicable": "TRUE",
            "esi_applicable": "FALSE",
            "pt_applicable": "TRUE",
        }
    ]
    df = pd.DataFrame(sample, columns=columns)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Salary Structures")
    buf.seek(0)
    return buf


def import_salary_structures_from_excel(file_storage, user) -> dict:
    summary = {"total": 0, "imported": 0, "failed": 0, "duplicates": 0, "errors": []}
    try:
        df = pd.read_excel(file_storage)
    except Exception as exc:
        summary["errors"].append(f"Cannot read Excel file: {exc}")
        return summary

    df.columns = [str(c).strip().lower() for c in df.columns]
    required = {"employee_code", "effective_from", "basic_salary"}
    missing = required - set(df.columns)
    if missing:
        summary["errors"].append(f"Missing required columns: {', '.join(sorted(missing))}")
        return summary

    emp_map = {e.employee_code.upper(): e for e in Employee.query.all()}
    summary["total"] = len(df)
    staged = []

    for idx, row in df.iterrows():
        row_num = idx + 2
        code = str(row.get("employee_code", "") or "").strip().upper()
        if code not in emp_map:
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Unknown employee_code '{code}'.")
            continue

        try:
            eff_date = pd.to_datetime(row.get("effective_from")).date()
        except Exception:
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Invalid effective_from date.")
            continue

        def _dec(col, default="0"):
            val = row.get(col, default)
            if pd.isna(val) or str(val).strip() == "":
                return Decimal(default)
            d = Decimal(str(val))
            if d < 0:
                raise InvalidOperation()
            return _money(d)

        try:
            basic = _dec("basic_salary")
            hra = _dec("hra")
            conv = _dec("conveyance_allowance")
            spec = _dec("special_allowance")
            other = _dec("other_allowances")
            ot_rate = _dec("overtime_hourly_rate")
        except Exception:
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Invalid numeric salary field.")
            continue

        def _bool(col, default=False):
            val = str(row.get(col, default) or "").strip().lower()
            return val in {"true", "1", "yes", "y"}

        staged.append(
            (
                emp_map[code],
                eff_date,
                basic,
                hra,
                conv,
                spec,
                other,
                ot_rate,
                _bool("pf_applicable", False),
                _bool("esi_applicable", False),
                _bool("pt_applicable", False),
            )
        )

    if summary["failed"] > 0:
        return summary

    for emp, eff_date, basic, hra, conv, spec, other, ot_rate, pf_app, esi_app, pt_app in staged:
        SalaryStructure.query.filter_by(employee_id=emp.id, is_active=True).update(
            {"is_active": False, "effective_to": eff_date}
        )
        ss = SalaryStructure(
            employee_id=emp.id,
            effective_from=eff_date,
            is_active=True,
            basic_salary=basic,
            hra=hra,
            conveyance_allowance=conv,
            special_allowance=spec,
            other_allowances=other,
            overtime_hourly_rate=ot_rate,
            pf_applicable=pf_app,
            esi_applicable=esi_app,
            pt_applicable=pt_app,
            notes="Imported via Excel",
            created_by_id=user.id,
        )
        emp.basic_salary = basic
        db.session.add(ss)
        summary["imported"] += 1

    if summary["imported"] > 0:
        log_audit(
            "SALARY_STRUCTURES_IMPORTED",
            "Payroll",
            details=f"Imported {summary['imported']} salary structures via Excel.",
            user_id=user.id,
        )
        db.session.commit()
    return summary
