from datetime import date, datetime, timezone
from decimal import Decimal
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class SalaryComponent(db.Model):
    __tablename__ = "salary_components"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    code = db.Column(db.String(40), unique=True, nullable=False)
    component_type = db.Column(db.String(20), nullable=False)  # Earning / Deduction
    calculation_type = db.Column(db.String(20), default="Fixed", nullable=False)  # Fixed / Percentage
    default_value = db.Column(db.Numeric(10, 2), default=0, nullable=False)
    percentage_of = db.Column(db.String(30), nullable=True)  # Basic / Gross
    is_statutory = db.Column(db.Boolean, default=False, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    description = db.Column(db.String(255), nullable=True)


class SalaryStructure(db.Model):
    __tablename__ = "salary_structures"

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=False, index=True
    )
    effective_from = db.Column(db.Date, default=date.today, nullable=False)
    effective_to = db.Column(db.Date, nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False, index=True)

    # Earnings (monthly fixed rates)
    basic_salary = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    hra = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    conveyance_allowance = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    special_allowance = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    other_allowances = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    overtime_hourly_rate = db.Column(db.Numeric(10, 2), default=0, nullable=False)

    # Deduction configuration per employee
    pf_applicable = db.Column(db.Boolean, default=False, nullable=False)
    pf_rate = db.Column(db.Numeric(5, 2), default=Decimal("12.00"), nullable=False)
    esi_applicable = db.Column(db.Boolean, default=False, nullable=False)
    esi_rate = db.Column(db.Numeric(5, 2), default=Decimal("0.75"), nullable=False)
    pt_applicable = db.Column(db.Boolean, default=False, nullable=False)
    pt_amount = db.Column(db.Numeric(10, 2), default=Decimal("200.00"), nullable=False)
    other_deductions_default = db.Column(db.Numeric(10, 2), default=0, nullable=False)

    notes = db.Column(db.String(255), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    employee = db.relationship("Employee", back_populates="salary_structures")
    created_by = db.relationship("User")

    @property
    def monthly_gross_base(self) -> Decimal:
        return (
            Decimal(self.basic_salary or 0)
            + Decimal(self.hra or 0)
            + Decimal(self.conveyance_allowance or 0)
            + Decimal(self.special_allowance or 0)
            + Decimal(self.other_allowances or 0)
        )


class Payroll(db.Model):
    __tablename__ = "payroll"
    __table_args__ = (db.UniqueConstraint("month", "year", name="uq_payroll_month_year"),)

    STATUS_DRAFT = "Draft"
    STATUS_SUBMITTED = "Submitted"
    STATUS_APPROVED = "Approved"
    STATUS_REJECTED = "Rejected"
    STATUS_PAID = "Paid"
    STATUSES = [
        STATUS_DRAFT,
        STATUS_SUBMITTED,
        STATUS_APPROVED,
        STATUS_REJECTED,
        STATUS_PAID,
    ]

    id = db.Column(db.Integer, primary_key=True)
    payroll_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    month = db.Column(db.Integer, nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    status = db.Column(db.String(30), default=STATUS_DRAFT, nullable=False, index=True)
    total_working_days = db.Column(db.Integer, default=26, nullable=False)
    calculation_method = db.Column(
        db.String(40), default="prorated_working_days", nullable=False
    )

    prepared_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    prepared_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    submitted_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    submitted_at = db.Column(db.DateTime(timezone=True), nullable=True)
    approved_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    approval_remarks = db.Column(db.Text, nullable=True)
    paid_at = db.Column(db.DateTime(timezone=True), nullable=True)

    total_gross = db.Column(db.Numeric(14, 2), default=0, nullable=False)
    total_deductions = db.Column(db.Numeric(14, 2), default=0, nullable=False)
    total_net = db.Column(db.Numeric(14, 2), default=0, nullable=False)

    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    prepared_by = db.relationship("User", foreign_keys=[prepared_by_id])
    submitted_by = db.relationship("User", foreign_keys=[submitted_by_id])
    approved_by = db.relationship("User", foreign_keys=[approved_by_id])
    items = db.relationship(
        "PayrollItem", back_populates="payroll", lazy="dynamic", cascade="all, delete-orphan"
    )

    @property
    def is_locked(self) -> bool:
        return self.status in {self.STATUS_APPROVED, self.STATUS_PAID}

    @property
    def period_label(self) -> str:
        import calendar

        return f"{calendar.month_name[self.month]} {self.year}"


class PayrollItem(db.Model):
    __tablename__ = "payroll_items"
    __table_args__ = (
        db.UniqueConstraint("payroll_id", "employee_id", name="uq_payroll_item_emp"),
    )

    id = db.Column(db.Integer, primary_key=True)
    payroll_id = db.Column(
        db.Integer, db.ForeignKey("payroll.id"), nullable=False, index=True
    )
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=False, index=True
    )
    salary_structure_id = db.Column(
        db.Integer, db.ForeignKey("salary_structures.id"), nullable=True
    )

    total_working_days = db.Column(db.Numeric(5, 1), default=26, nullable=False)
    present_days = db.Column(db.Numeric(5, 1), default=26, nullable=False)
    paid_leave_days = db.Column(db.Numeric(5, 1), default=0, nullable=False)
    unpaid_leave_days = db.Column(db.Numeric(5, 1), default=0, nullable=False)
    overtime_hours = db.Column(db.Numeric(6, 2), default=0, nullable=False)
    overtime_amount = db.Column(db.Numeric(12, 2), default=0, nullable=False)

    basic_salary = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    hra = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    conveyance_allowance = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    special_allowance = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    other_allowances = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    gross_salary = db.Column(db.Numeric(12, 2), default=0, nullable=False)

    pf_deduction = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    esi_deduction = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    professional_tax = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    unpaid_leave_deduction = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    other_deductions = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    total_deductions = db.Column(db.Numeric(12, 2), default=0, nullable=False)

    net_salary = db.Column(db.Numeric(12, 2), default=0, nullable=False)
    remarks = db.Column(db.String(255), nullable=True)
    is_locked = db.Column(db.Boolean, default=False, nullable=False)

    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    payroll = db.relationship("Payroll", back_populates="items")
    employee = db.relationship("Employee", back_populates="payroll_items")
    salary_structure = db.relationship("SalaryStructure")
    payslip = db.relationship("Payslip", back_populates="payroll_item", uselist=False)
    adjustments = db.relationship(
        "PayrollAdjustment",
        back_populates="payroll_item",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )


class PayrollAdjustment(db.Model):
    __tablename__ = "payroll_adjustments"

    id = db.Column(db.Integer, primary_key=True)
    payroll_item_id = db.Column(
        db.Integer, db.ForeignKey("payroll_items.id"), nullable=False, index=True
    )
    adjustment_type = db.Column(db.String(30), nullable=False)  # Addition / Deduction / Reversal
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    reason = db.Column(db.Text, nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    approved_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    payroll_item = db.relationship("PayrollItem", back_populates="adjustments")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    approved_by = db.relationship("User", foreign_keys=[approved_by_id])


class Payslip(db.Model):
    __tablename__ = "payslips"
    __table_args__ = (
        db.UniqueConstraint("employee_id", "month", "year", name="uq_payslip_emp_period"),
    )

    id = db.Column(db.Integer, primary_key=True)
    payslip_number = db.Column(db.String(40), unique=True, nullable=False, index=True)
    payroll_item_id = db.Column(
        db.Integer, db.ForeignKey("payroll_items.id"), unique=True, nullable=False
    )
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=False, index=True
    )
    month = db.Column(db.Integer, nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    pdf_filename = db.Column(db.String(255), nullable=False)
    generated_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    generated_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    payroll_item = db.relationship("PayrollItem", back_populates="payslip")
    employee = db.relationship("Employee", back_populates="payslips")
    generated_by = db.relationship("User")

    @property
    def period_label(self) -> str:
        import calendar

        return f"{calendar.month_name[self.month]} {self.year}"
