from datetime import datetime, timezone
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class LeaveType(db.Model):
    __tablename__ = "leave_types"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    code = db.Column(db.String(20), unique=True, nullable=False)
    default_annual_quota = db.Column(db.Numeric(5, 1), default=12, nullable=False)
    is_paid = db.Column(db.Boolean, default=True, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    description = db.Column(db.String(255), nullable=True)

    balances = db.relationship("LeaveBalance", back_populates="leave_type", lazy="dynamic")
    requests = db.relationship("LeaveRequest", back_populates="leave_type", lazy="dynamic")


class LeaveBalance(db.Model):
    __tablename__ = "leave_balances"
    __table_args__ = (
        db.UniqueConstraint(
            "employee_id", "leave_type_id", "year", name="uq_leave_balance_emp_type_yr"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=False, index=True
    )
    leave_type_id = db.Column(
        db.Integer, db.ForeignKey("leave_types.id"), nullable=False, index=True
    )
    year = db.Column(db.Integer, nullable=False, index=True)
    allocated = db.Column(db.Numeric(5, 1), default=0, nullable=False)
    used = db.Column(db.Numeric(5, 1), default=0, nullable=False)
    pending = db.Column(db.Numeric(5, 1), default=0, nullable=False)

    employee = db.relationship("Employee", back_populates="leave_balances")
    leave_type = db.relationship("LeaveType", back_populates="balances")

    @property
    def remaining(self) -> float:
        return float((self.allocated or 0) - (self.used or 0))


class LeaveRequest(db.Model):
    __tablename__ = "leave_requests"

    STATUS_PENDING = "Pending"
    STATUS_APPROVED = "Approved"
    STATUS_REJECTED = "Rejected"
    STATUS_CANCELLED = "Cancelled"
    STATUSES = [STATUS_PENDING, STATUS_APPROVED, STATUS_REJECTED, STATUS_CANCELLED]

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=False, index=True
    )
    leave_type_id = db.Column(
        db.Integer, db.ForeignKey("leave_types.id"), nullable=False, index=True
    )
    start_date = db.Column(db.Date, nullable=False, index=True)
    end_date = db.Column(db.Date, nullable=False, index=True)
    total_days = db.Column(db.Numeric(5, 1), nullable=False)
    is_unpaid = db.Column(db.Boolean, default=False, nullable=False)
    reason = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(30), default=STATUS_PENDING, nullable=False, index=True)

    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    review_remarks = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    employee = db.relationship("Employee", back_populates="leave_requests")
    leave_type = db.relationship("LeaveType", back_populates="requests")
    reviewed_by = db.relationship("User")
