import os
from datetime import date, datetime, timezone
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
from app.employees import employees_bp
from app.employees.forms import EmployeeForm
from app.employees.services import (
    create_default_salary_structure,
    create_employee_user_account,
    export_employees_excel,
    generate_employee_template_excel,
    import_employees_from_excel,
    initialize_leave_balances,
)
from app.extensions import db
from app.models.candidate import Candidate
from app.models.employee import Department, Employee, EmployeeDocument, EmployeeHistory
from app.models.payroll import SalaryStructure
from app.utils.audit_service import log_audit
from app.utils.decorators import hr_required
from app.utils.file_security import safe_join_path, save_uploaded_file, validate_file_magic
from app.utils.id_generator import generate_sequential_code


def _populate_employee_form_choices(form: EmployeeForm, exclude_id: int | None = None) -> None:
    form.department_id.choices = [
        (d.id, d.name) for d in Department.query.filter_by(is_active=True).order_by(Department.name).all()
    ]
    mgr_q = Employee.query.filter_by(employment_status=Employee.STATUS_ACTIVE)
    if exclude_id:
        mgr_q = mgr_q.filter(Employee.id != exclude_id)
    form.reporting_manager_id.choices = [(0, "-- None --")] + [
        (e.id, f"{e.employee_code} - {e.full_name} ({e.designation})")
        for e in mgr_q.order_by(Employee.full_name).all()
    ]


@employees_bp.route("/")
@hr_required
def employee_list():
    page = max(1, request.args.get("page", 1, type=int))
    q = request.args.get("q", "").strip()
    dept_id = request.args.get("department_id", type=int)
    designation = request.args.get("designation", "").strip()
    status_filter = request.args.get("status", "").strip()

    query = Employee.query
    if q:
        like = f"%{q}%"
        query = query.filter(
            (Employee.full_name.ilike(like))
            | (Employee.employee_code.ilike(like))
            | (Employee.email.ilike(like))
            | (Employee.phone.ilike(like))
            | (Employee.designation.ilike(like))
        )
    if dept_id:
        query = query.filter(Employee.department_id == dept_id)
    if designation:
        query = query.filter(Employee.designation == designation)
    if status_filter:
        query = query.filter(Employee.employment_status == status_filter)

    pagination = query.order_by(Employee.employee_code.asc()).paginate(
        page=page, per_page=20, error_out=False
    )
    departments = Department.query.order_by(Department.name).all()
    designations = [
        r[0] for r in db.session.query(Employee.designation).distinct().order_by(Employee.designation).all()
    ]
    return render_template(
        "employees/list.html",
        pagination=pagination,
        departments=departments,
        designations=designations,
        statuses=Employee.STATUSES,
        q=q,
        selected_dept_id=dept_id,
        selected_designation=designation,
        status_filter=status_filter,
    )


@employees_bp.route("/new", methods=["GET", "POST"])
@hr_required
def employee_create():
    form = EmployeeForm()
    _populate_employee_form_choices(form)

    if form.validate_on_submit():
        email_clean = form.email.data.strip().lower()
        if Employee.query.filter_by(email=email_clean).first():
            flash("An employee with this email address already exists.", "danger")
            return render_template("employees/form.html", form=form, title="Register New Employee")

        code = generate_sequential_code(Employee, "employee_code", "YULA-EMP-")
        emp = Employee(
            employee_code=code,
            full_name=form.full_name.data.strip(),
            email=email_clean,
            phone=form.phone.data.strip(),
            date_of_birth=form.date_of_birth.data,
            gender=form.gender.data or None,
            address=form.address.data,
            emergency_contact_name=form.emergency_contact_name.data,
            emergency_contact_phone=form.emergency_contact_phone.data,
            date_of_joining=form.date_of_joining.data,
            department_id=form.department_id.data,
            designation=form.designation.data.strip(),
            reporting_manager_id=form.reporting_manager_id.data if form.reporting_manager_id.data else None,
            employment_type=form.employment_type.data,
            employment_status=form.employment_status.data,
            basic_salary=form.basic_salary.data,
            bank_name=form.bank_name.data,
            bank_account_number=form.bank_account_number.data,
            ifsc_code=form.ifsc_code.data.upper() if form.ifsc_code.data else None,
            pan_number=form.pan_number.data.upper() if form.pan_number.data else None,
            uan_number=form.uan_number.data,
            esi_number=form.esi_number.data,
        )
        db.session.add(emp)
        db.session.flush()

        db.session.add(
            EmployeeHistory(
                employee_id=emp.id,
                event_type="Joined",
                description=f"Appointed as {emp.designation} ({emp.employment_type})",
                effective_date=emp.date_of_joining,
                recorded_by_id=current_user.id,
            )
        )
        create_default_salary_structure(emp, user_id=current_user.id)
        initialize_leave_balances(emp)

        if form.create_user_account.data:
            pwd = form.initial_password.data or "Welcome@123"
            user = create_employee_user_account(emp, pwd)
            if not user:
                flash("Employee saved, but portal user could not be created (duplicate email).", "warning")

        log_audit(
            "EMPLOYEE_CREATED",
            "Employees",
            record_id=emp.id,
            details=f"Created employee {emp.employee_code} ({emp.full_name})",
        )
        db.session.commit()
        flash(f"Employee {emp.employee_code} registered successfully.", "success")
        return redirect(url_for("employees.employee_detail", employee_id=emp.id))

    return render_template("employees/form.html", form=form, title="Register New Employee")


@employees_bp.route("/convert/<int:candidate_id>", methods=["GET", "POST"])
@hr_required
def convert_candidate(candidate_id: int):
    candidate = Candidate.query.get_or_404(candidate_id)
    if candidate.status != Candidate.STATUS_SELECTED:
        flash("Only Head HR-selected candidates can be converted to employees.", "danger")
        return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))

    if candidate.converted_employee:
        flash("This candidate has already been converted into an employee.", "warning")
        return redirect(url_for("employees.employee_detail", employee_id=candidate.converted_employee.id))

    if Employee.query.filter_by(email=candidate.email.strip().lower()).first():
        flash("An employee with this candidate's email already exists.", "danger")
        return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))

    form = EmployeeForm()
    _populate_employee_form_choices(form)

    if request.method == "GET":
        form.full_name.data = candidate.full_name
        form.email.data = candidate.email
        form.phone.data = candidate.mobile
        form.gender.data = candidate.gender or ""
        form.date_of_birth.data = candidate.date_of_birth
        form.designation.data = candidate.applied_position
        if candidate.job_opening and candidate.job_opening.department_id:
            form.department_id.data = candidate.job_opening.department_id
        if candidate.expected_salary:
            form.basic_salary.data = candidate.expected_salary
        form.employment_status.data = Employee.STATUS_ACTIVE
        form.create_user_account.data = True

    if form.validate_on_submit():
        code = generate_sequential_code(Employee, "employee_code", "YULA-EMP-")
        emp = Employee(
            employee_code=code,
            candidate_id=candidate.id,
            full_name=form.full_name.data.strip(),
            email=form.email.data.strip().lower(),
            phone=form.phone.data.strip(),
            date_of_birth=form.date_of_birth.data,
            gender=form.gender.data or None,
            address=form.address.data,
            emergency_contact_name=form.emergency_contact_name.data,
            emergency_contact_phone=form.emergency_contact_phone.data,
            date_of_joining=form.date_of_joining.data,
            department_id=form.department_id.data,
            designation=form.designation.data.strip(),
            reporting_manager_id=form.reporting_manager_id.data if form.reporting_manager_id.data else None,
            employment_type=form.employment_type.data,
            employment_status=form.employment_status.data,
            basic_salary=form.basic_salary.data,
            bank_name=form.bank_name.data,
            bank_account_number=form.bank_account_number.data,
            ifsc_code=form.ifsc_code.data.upper() if form.ifsc_code.data else None,
            pan_number=form.pan_number.data.upper() if form.pan_number.data else None,
            uan_number=form.uan_number.data,
            esi_number=form.esi_number.data,
        )
        db.session.add(emp)
        db.session.flush()

        db.session.add(
            EmployeeHistory(
                employee_id=emp.id,
                event_type="Converted from Candidate",
                description=f"Converted from {candidate.candidate_code} to {emp.designation}",
                effective_date=emp.date_of_joining,
                recorded_by_id=current_user.id,
            )
        )
        create_default_salary_structure(emp, user_id=current_user.id)
        initialize_leave_balances(emp)

        if form.create_user_account.data:
            pwd = form.initial_password.data or "Welcome@123"
            create_employee_user_account(emp, pwd)

        log_audit(
            "CANDIDATE_CONVERTED_TO_EMPLOYEE",
            "Employees",
            record_id=emp.id,
            details=f"Converted {candidate.candidate_code} -> {emp.employee_code}",
        )
        db.session.commit()
        flash(f"Candidate converted to Employee {emp.employee_code}.", "success")
        return redirect(url_for("employees.employee_detail", employee_id=emp.id))

    return render_template(
        "employees/form.html",
        form=form,
        title=f"Convert Candidate {candidate.candidate_code} to Employee",
        candidate=candidate,
    )


@employees_bp.route("/<int:employee_id>")
@hr_required
def employee_detail(employee_id: int):
    employee = Employee.query.get_or_404(employee_id)
    documents = employee.documents.order_by(EmployeeDocument.uploaded_at.desc()).all()
    history = employee.history.order_by(EmployeeHistory.effective_date.desc()).all()
    salary_structures = employee.salary_structures.order_by(
        SalaryStructure.effective_from.desc()
    ).all()
    return render_template(
        "employees/detail.html",
        employee=employee,
        documents=documents,
        history=history,
        salary_structures=salary_structures,
        is_self_view=False,
    )


@employees_bp.route("/my-profile")
@login_required
def my_profile():
    employee = current_user.employee
    if not employee:
        flash("No employee profile is linked to your account yet.", "warning")
        return redirect(url_for("dashboard.index"))
    documents = employee.documents.order_by(EmployeeDocument.uploaded_at.desc()).all()
    history = employee.history.order_by(EmployeeHistory.effective_date.desc()).all()
    salary_structures = employee.salary_structures.order_by(
        SalaryStructure.effective_from.desc()
    ).all()
    return render_template(
        "employees/detail.html",
        employee=employee,
        documents=documents,
        history=history,
        salary_structures=salary_structures,
        is_self_view=True,
    )


@employees_bp.route("/<int:employee_id>/edit", methods=["GET", "POST"])
@hr_required
def employee_edit(employee_id: int):
    employee = Employee.query.get_or_404(employee_id)
    form = EmployeeForm(obj=employee)
    _populate_employee_form_choices(form, exclude_id=employee.id)

    if request.method == "GET" and employee.reporting_manager_id is None:
        form.reporting_manager_id.data = 0

    if form.validate_on_submit():
        old_designation = employee.designation
        old_dept_id = employee.department_id
        old_basic = employee.basic_salary

        employee.full_name = form.full_name.data.strip()
        employee.email = form.email.data.strip().lower()
        employee.phone = form.phone.data.strip()
        employee.date_of_birth = form.date_of_birth.data
        employee.gender = form.gender.data or None
        employee.address = form.address.data
        employee.emergency_contact_name = form.emergency_contact_name.data
        employee.emergency_contact_phone = form.emergency_contact_phone.data
        employee.date_of_joining = form.date_of_joining.data
        employee.department_id = form.department_id.data
        employee.designation = form.designation.data.strip()
        employee.reporting_manager_id = form.reporting_manager_id.data if form.reporting_manager_id.data else None
        employee.employment_type = form.employment_type.data
        employee.employment_status = form.employment_status.data
        employee.basic_salary = form.basic_salary.data
        employee.bank_name = form.bank_name.data
        employee.bank_account_number = form.bank_account_number.data
        employee.ifsc_code = form.ifsc_code.data.upper() if form.ifsc_code.data else None
        employee.pan_number = form.pan_number.data.upper() if form.pan_number.data else None
        employee.uan_number = form.uan_number.data
        employee.esi_number = form.esi_number.data

        changes = []
        if old_designation != employee.designation:
            changes.append(f"Designation: {old_designation} -> {employee.designation}")
        if old_dept_id != employee.department_id:
            changes.append("Department transferred")
        if old_basic != employee.basic_salary:
            changes.append(f"Basic Salary: {old_basic} -> {employee.basic_salary}")

        if changes:
            db.session.add(
                EmployeeHistory(
                    employee_id=employee.id,
                    event_type="Profile Updated",
                    description="; ".join(changes),
                    effective_date=date.today(),
                    recorded_by_id=current_user.id,
                )
            )

        if form.create_user_account.data and not employee.user_id:
            pwd = form.initial_password.data or "Welcome@123"
            create_employee_user_account(employee, pwd)

        log_audit(
            "EMPLOYEE_UPDATED",
            "Employees",
            record_id=employee.id,
            details=f"Updated {employee.employee_code}. {'; '.join(changes)}".strip(),
        )
        db.session.commit()
        flash("Employee profile updated.", "success")
        return redirect(url_for("employees.employee_detail", employee_id=employee.id))

    return render_template(
        "employees/form.html",
        form=form,
        title=f"Edit Employee {employee.employee_code}",
        employee=employee,
    )


@employees_bp.route("/<int:employee_id>/deactivate", methods=["POST"])
@hr_required
def employee_deactivate(employee_id: int):
    employee = Employee.query.get_or_404(employee_id)
    reason = request.form.get("reason", "Deactivated by HR").strip()
    new_status = request.form.get("status", Employee.STATUS_INACTIVE)
    if new_status not in {Employee.STATUS_INACTIVE, Employee.STATUS_RESIGNED, Employee.STATUS_TERMINATED}:
        new_status = Employee.STATUS_INACTIVE

    employee.employment_status = new_status
    employee.deactivation_reason = reason
    employee.deactivated_at = datetime.now(timezone.utc)
    if employee.user:
        employee.user.is_active = False

    db.session.add(
        EmployeeHistory(
            employee_id=employee.id,
            event_type=f"Status: {new_status}",
            description=reason,
            effective_date=date.today(),
            recorded_by_id=current_user.id,
        )
    )
    log_audit(
        "EMPLOYEE_DEACTIVATED",
        "Employees",
        record_id=employee.id,
        details=f"Deactivated {employee.employee_code} ({new_status}): {reason}",
    )
    db.session.commit()
    flash(f"Employee {employee.employee_code} marked as {new_status}.", "info")
    return redirect(url_for("employees.employee_detail", employee_id=employee.id))


@employees_bp.route("/<int:employee_id>/reactivate", methods=["POST"])
@hr_required
def employee_reactivate(employee_id: int):
    if not current_user.is_head_hr:
        abort(403)
    employee = Employee.query.get_or_404(employee_id)
    employee.employment_status = Employee.STATUS_ACTIVE
    employee.deactivation_reason = None
    employee.deactivated_at = None
    if employee.user:
        employee.user.is_active = True

    db.session.add(
        EmployeeHistory(
            employee_id=employee.id,
            event_type="Reactivated",
            description="Employee reactivated by Head HR",
            effective_date=date.today(),
            recorded_by_id=current_user.id,
        )
    )
    log_audit(
        "EMPLOYEE_REACTIVATED",
        "Employees",
        record_id=employee.id,
        details=f"Reactivated {employee.employee_code}",
    )
    db.session.commit()
    flash(f"Employee {employee.employee_code} reactivated.", "success")
    return redirect(url_for("employees.employee_detail", employee_id=employee.id))


@employees_bp.route("/<int:employee_id>/documents/upload", methods=["POST"])
@hr_required
def upload_document(employee_id: int):
    employee = Employee.query.get_or_404(employee_id)
    doc_type = request.form.get("document_type", "ID Proof").strip()
    title = request.form.get("title", "").strip()
    file_storage = request.files.get("document_file")

    if not file_storage or not file_storage.filename or not title:
        flash("Document title and file are required.", "warning")
        return redirect(url_for("employees.employee_detail", employee_id=employee.id))

    ok, res = validate_file_magic(file_storage, current_app.config["ALLOWED_DOCUMENT_EXTENSIONS"])
    if not ok:
        flash(res, "danger")
        return redirect(url_for("employees.employee_detail", employee_id=employee.id))

    original_name, stored_name, size = save_uploaded_file(
        file_storage, current_app.config["DOCUMENT_UPLOAD_FOLDER"], prefix="empdoc"
    )
    doc = EmployeeDocument(
        employee_id=employee.id,
        document_type=doc_type,
        title=title,
        original_filename=original_name,
        stored_filename=stored_name,
        file_size=size,
        mime_type=file_storage.mimetype,
        uploaded_by_id=current_user.id,
    )
    db.session.add(doc)
    log_audit(
        "EMPLOYEE_DOCUMENT_UPLOADED",
        "Employees",
        record_id=employee.id,
        details=f"Uploaded document '{title}' for {employee.employee_code}",
    )
    db.session.commit()
    flash("Document uploaded securely.", "success")
    return redirect(url_for("employees.employee_detail", employee_id=employee.id))


@employees_bp.route("/documents/<int:doc_id>/download")
@login_required
def download_document(doc_id: int):
    doc = EmployeeDocument.query.get_or_404(doc_id)
    if not current_user.is_hr:
        if not current_user.employee or current_user.employee.id != doc.employee_id:
            abort(403)
    try:
        full_path = safe_join_path(current_app.config["DOCUMENT_UPLOAD_FOLDER"], doc.stored_filename)
    except ValueError:
        abort(403)
    if not os.path.exists(full_path):
        abort(404)
    return send_from_directory(
        current_app.config["DOCUMENT_UPLOAD_FOLDER"],
        os.path.basename(full_path),
        as_attachment=True,
        download_name=doc.original_filename,
    )


@employees_bp.route("/import", methods=["GET", "POST"])
@hr_required
def import_employees():
    summary = None
    if request.method == "POST":
        excel_file = request.files.get("excel_file")
        if not excel_file or not excel_file.filename:
            flash("Please choose an Excel (.xlsx) file.", "warning")
        else:
            summary = import_employees_from_excel(excel_file, current_user)
            if summary["imported"] > 0:
                flash(f"Successfully imported {summary['imported']} employee(s).", "success")
            elif summary["errors"]:
                flash("Import failed validation. Check error details below.", "danger")
    return render_template("employees/import.html", summary=summary)


@employees_bp.route("/template")
@hr_required
def employee_template():
    return send_file(
        generate_employee_template_excel(),
        as_attachment=True,
        download_name="yula_employees_template.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@employees_bp.route("/export")
@hr_required
def export_employees():
    employees = Employee.query.order_by(Employee.employee_code).all()
    buf = export_employees_excel(employees)
    log_audit("EMPLOYEES_EXPORTED", "Employees", details=f"Exported {len(employees)} employees")
    db.session.commit()
    return send_file(
        buf,
        as_attachment=True,
        download_name="yula_employees_export.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
