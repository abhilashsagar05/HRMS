from datetime import datetime, timezone
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class Department(db.Model):
    __tablename__ = "departments"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False, index=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    description = db.Column(db.String(255))
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    employees = db.relationship("Employee", back_populates="department", lazy="dynamic")
    job_openings = db.relationship("JobOpening", back_populates="department", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<Department {self.name}>"


class Employee(db.Model):
    __tablename__ = "employees"

    STATUS_ACTIVE = "Active"
    STATUS_ON_LEAVE = "On Leave"
    STATUS_INACTIVE = "Inactive"
    STATUS_RESIGNED = "Resigned"
    STATUS_TERMINATED = "Terminated"

    STATUSES = [
        STATUS_ACTIVE,
        STATUS_ON_LEAVE,
        STATUS_INACTIVE,
        STATUS_RESIGNED,
        STATUS_TERMINATED,
    ]

    EMPLOYMENT_TYPES = ["Full-Time", "Contract", "Site Staff", "Probation"]

    id = db.Column(db.Integer, primary_key=True)
    employee_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=True)
    candidate_id = db.Column(
        db.Integer, db.ForeignKey("candidates.id"), unique=True, nullable=True
    )

    full_name = db.Column(db.String(120), nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    phone = db.Column(db.String(20), nullable=False, index=True)
    date_of_birth = db.Column(db.Date, nullable=True)
    gender = db.Column(db.String(20), nullable=True)
    address = db.Column(db.Text, nullable=True)
    emergency_contact_name = db.Column(db.String(120), nullable=True)
    emergency_contact_phone = db.Column(db.String(20), nullable=True)

    date_of_joining = db.Column(db.Date, nullable=False)
    department_id = db.Column(
        db.Integer, db.ForeignKey("departments.id"), nullable=False, index=True
    )
    designation = db.Column(db.String(100), nullable=False, index=True)
    reporting_manager_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=True
    )
    employment_type = db.Column(db.String(50), default="Full-Time", nullable=False)
    employment_status = db.Column(
        db.String(30), default=STATUS_ACTIVE, nullable=False, index=True
    )

    basic_salary = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    bank_name = db.Column(db.String(100), nullable=True)
    bank_account_number = db.Column(db.String(50), nullable=True)
    ifsc_code = db.Column(db.String(20), nullable=True)
    pan_number = db.Column(db.String(20), nullable=True)
    uan_number = db.Column(db.String(30), nullable=True)
    esi_number = db.Column(db.String(30), nullable=True)

    deactivation_reason = db.Column(db.String(255), nullable=True)
    deactivated_at = db.Column(db.DateTime(timezone=True), nullable=True)

    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    user = db.relationship("User", back_populates="employee")
    department = db.relationship("Department", back_populates="employees")
    candidate = db.relationship("Candidate", back_populates="converted_employee")
    reporting_manager = db.relationship(
        "Employee", remote_side=[id], backref="direct_reports"
    )
    documents = db.relationship(
        "EmployeeDocument", back_populates="employee", lazy="dynamic", cascade="all, delete-orphan"
    )
    history = db.relationship(
        "EmployeeHistory", back_populates="employee", lazy="dynamic", cascade="all, delete-orphan"
    )
    salary_structures = db.relationship(
        "SalaryStructure", back_populates="employee", lazy="dynamic"
    )
    payroll_items = db.relationship(
        "PayrollItem", back_populates="employee", lazy="dynamic"
    )
    attendance_records = db.relationship(
        "Attendance", back_populates="employee", lazy="dynamic"
    )
    leave_requests = db.relationship(
        "LeaveRequest", back_populates="employee", lazy="dynamic"
    )
    leave_balances = db.relationship(
        "LeaveBalance", back_populates="employee", lazy="dynamic"
    )
    payslips = db.relationship(
        "Payslip", back_populates="employee", lazy="dynamic"
    )

    @property
    def is_active(self) -> bool:
        return self.employment_status == self.STATUS_ACTIVE

    @property
    def masked_bank_account(self) -> str:
        if not self.bank_account_number:
            return "N/A"
        acct = self.bank_account_number.strip()
        if len(acct) <= 4:
            return "X" * len(acct)
        return "X" * (len(acct) - 4) + acct[-4:]

    @property
    def masked_pan(self) -> str:
        if not self.pan_number:
            return "N/A"
        pan = self.pan_number.strip()
        if len(pan) <= 4:
            return pan
        return pan[:2] + "XXXXX" + pan[-3:]

    def __repr__(self) -> str:
        return f"<Employee {self.employee_code} - {self.full_name}>"


class EmployeeDocument(db.Model):
    __tablename__ = "employee_documents"

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=False, index=True
    )
    document_type = db.Column(db.String(60), nullable=False)
    title = db.Column(db.String(150), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False, unique=True)
    file_size = db.Column(db.Integer, nullable=False)
    mime_type = db.Column(db.String(100), nullable=True)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    uploaded_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    employee = db.relationship("Employee", back_populates="documents")
    uploaded_by = db.relationship("User")


class EmployeeHistory(db.Model):
    __tablename__ = "employee_history"

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=False, index=True
    )
    event_type = db.Column(db.String(60), nullable=False)
    description = db.Column(db.Text, nullable=False)
    effective_date = db.Column(db.Date, nullable=False)
    recorded_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    employee = db.relationship("Employee", back_populates="history")
    recorded_by = db.relationship("User")
