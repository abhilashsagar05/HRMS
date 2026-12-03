import io
import re
from datetime import date
from decimal import Decimal, InvalidOperation
import pandas as pd
from app.extensions import db
from app.models.employee import Department, Employee, EmployeeHistory
from app.models.leave import LeaveBalance, LeaveType
from app.models.payroll import SalaryStructure
from app.models.user import Role, User
from app.utils.audit_service import log_audit
from app.utils.id_generator import generate_sequential_code


def initialize_leave_balances(employee: Employee, year: int | None = None) -> None:
    target_year = year or date.today().year
    leave_types = LeaveType.query.filter_by(is_active=True).all()
    for lt in leave_types:
        existing = LeaveBalance.query.filter_by(
            employee_id=employee.id, leave_type_id=lt.id, year=target_year
        ).first()
        if not existing:
            db.session.add(
                LeaveBalance(
                    employee_id=employee.id,
                    leave_type_id=lt.id,
                    year=target_year,
                    allocated=lt.default_annual_quota,
                    used=0,
                    pending=0,
                )
            )


def create_default_salary_structure(employee: Employee, user_id: int | None = None) -> SalaryStructure:
    basic = Decimal(employee.basic_salary or 0)
    hra = (basic * Decimal("0.40")).quantize(Decimal("0.01"))
    conveyance = Decimal("1600.00") if basic > 0 else Decimal("0.00")
    special = (basic * Decimal("0.15")).quantize(Decimal("0.01"))
    ss = SalaryStructure(
        employee_id=employee.id,
        effective_from=employee.date_of_joining,
        is_active=True,
        basic_salary=basic,
        hra=hra,
        conveyance_allowance=conveyance,
        special_allowance=special,
        other_allowances=Decimal("0.00"),
        overtime_hourly_rate=(basic / Decimal("208")).quantize(Decimal("0.01")) if basic > 0 else Decimal("0.00"),
        pf_applicable=bool(employee.uan_number),
        esi_applicable=bool(employee.esi_number),
        pt_applicable=basic >= Decimal("15000"),
        created_by_id=user_id,
    )
    db.session.add(ss)
    return ss


def create_employee_user_account(employee: Employee, password: str) -> User | None:
    if employee.user_id:
        return employee.user
    emp_role = Role.query.filter_by(name=Role.EMPLOYEE).first()
    if not emp_role:
        return None
    base_username = employee.employee_code.lower().replace("-", "")
    username = base_username
    if User.query.filter_by(username=username).first():
        username = f"{base_username}_{employee.id}"
    if User.query.filter_by(email=employee.email.lower()).first():
        return None
    user = User(
        username=username,
        email=employee.email.lower(),
        full_name=employee.full_name,
        role_id=emp_role.id,
        is_active=(employee.employment_status == Employee.STATUS_ACTIVE),
    )
    user.set_password(password)
    db.session.add(user)
    db.session.flush()
    employee.user_id = user.id
    return user


def generate_employee_template_excel() -> io.BytesIO:
    columns = [
        "full_name",
        "email",
        "phone",
        "department_code",
        "designation",
        "date_of_joining",
        "employment_type",
        "basic_salary",
        "bank_name",
        "bank_account_number",
        "ifsc_code",
        "pan_number",
    ]
    sample = [
        {
            "full_name": "Nikhil Bhosale",
            "email": "nikhil.bhosale@yulaconstructions.com",
            "phone": "9822055443",
            "department_code": "ENG",
            "designation": "Site Engineer",
            "date_of_joining": date.today().isoformat(),
            "employment_type": "Full-Time",
            "basic_salary": 28000,
            "bank_name": "State Bank of India",
            "bank_account_number": "30123456789",
            "ifsc_code": "SBIN0001234",
            "pan_number": "ABCDE1234F",
        }
    ]
    df = pd.DataFrame(sample, columns=columns)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Employees")
    buf.seek(0)
    return buf


def export_employees_excel(employees: list[Employee]) -> io.BytesIO:
    rows = [
        {
            "Employee ID": e.employee_code,
            "Full Name": e.full_name,
            "Email": e.email,
            "Phone": e.phone,
            "Department": e.department.name if e.department else "",
            "Designation": e.designation,
            "Employment Type": e.employment_type,
            "Status": e.employment_status,
            "Date of Joining": e.date_of_joining.isoformat() if e.date_of_joining else "",
            "Basic Salary": float(e.basic_salary or 0),
            "Masked Account": e.masked_bank_account,
        }
        for e in employees
    ]
    df = pd.DataFrame(rows)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Employees")
    buf.seek(0)
    return buf


def import_employees_from_excel(file_storage, user) -> dict:
    summary = {"total": 0, "imported": 0, "failed": 0, "duplicates": 0, "errors": []}
    try:
        df = pd.read_excel(file_storage)
    except Exception as exc:
        summary["errors"].append(f"Unable to read Excel file: {exc}")
        return summary

    df.columns = [str(c).strip().lower() for c in df.columns]
    required = {"full_name", "email", "phone", "department_code", "designation", "date_of_joining", "basic_salary"}
    missing = required - set(df.columns)
    if missing:
        summary["errors"].append(f"Missing required columns: {', '.join(sorted(missing))}")
        return summary

    dept_map = {d.code.upper(): d.id for d in Department.query.all()}
    summary["total"] = len(df)
    staged = []
    seen_emails = set()

    for idx, row in df.iterrows():
        row_num = idx + 2
        full_name = str(row.get("full_name", "") or "").strip()
        email = str(row.get("email", "") or "").strip().lower()
        phone = str(row.get("phone", "") or "").strip()
        if phone.endswith(".0"):
            phone = phone[:-2]
        dept_code = str(row.get("department_code", "") or "").strip().upper()
        designation = str(row.get("designation", "") or "").strip()

        if not full_name or not email or not phone or not dept_code or not designation:
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Missing required fields.")
            continue

        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Invalid email '{email}'.")
            continue

        if dept_code not in dept_map:
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Unknown department_code '{dept_code}'.")
            continue

        if email in seen_emails or Employee.query.filter_by(email=email).first():
            summary["duplicates"] += 1
            summary["errors"].append(f"Row {row_num}: Duplicate employee email '{email}'.")
            continue
        seen_emails.add(email)

        try:
            doj = pd.to_datetime(row.get("date_of_joining")).date()
        except Exception:
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Invalid date_of_joining.")
            continue

        try:
            basic = Decimal(str(row.get("basic_salary")))
            if basic < 0:
                raise InvalidOperation()
        except Exception:
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Invalid basic_salary.")
            continue

        emp_type = str(row.get("employment_type", "Full-Time") or "Full-Time").strip()
        if emp_type not in Employee.EMPLOYMENT_TYPES:
            emp_type = "Full-Time"

        staged.append(
            {
                "full_name": full_name,
                "email": email,
                "phone": phone,
                "department_id": dept_map[dept_code],
                "designation": designation,
                "date_of_joining": doj,
                "employment_type": emp_type,
                "basic_salary": basic,
                "bank_name": str(row.get("bank_name", "") or "").strip() or None,
                "bank_account_number": str(row.get("bank_account_number", "") or "").strip() or None,
                "ifsc_code": str(row.get("ifsc_code", "") or "").strip().upper() or None,
                "pan_number": str(row.get("pan_number", "") or "").strip().upper() or None,
            }
        )

    if summary["failed"] > 0:
        return summary

    for item in staged:
        code = generate_sequential_code(Employee, "employee_code", "YULA-EMP-")
        emp = Employee(employee_code=code, employment_status=Employee.STATUS_ACTIVE, **item)
        db.session.add(emp)
        db.session.flush()
        db.session.add(
            EmployeeHistory(
                employee_id=emp.id,
                event_type="Joined",
                description=f"Imported as {emp.designation}",
                effective_date=emp.date_of_joining,
                recorded_by_id=user.id,
            )
        )
        create_default_salary_structure(emp, user_id=user.id)
        initialize_leave_balances(emp)
        summary["imported"] += 1

    if summary["imported"] > 0:
        log_audit(
            "EMPLOYEES_EXCEL_IMPORT",
            "Employees",
            details=f"Imported {summary['imported']} employees via Excel.",
            user_id=user.id,
        )
        db.session.commit()

    return summary
