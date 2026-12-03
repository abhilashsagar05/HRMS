from datetime import datetime, timezone
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class Attendance(db.Model):
    __tablename__ = "attendance"
    __table_args__ = (
        db.UniqueConstraint("employee_id", "date", name="uq_attendance_emp_date"),
    )

    STATUS_PRESENT = "Present"
    STATUS_ABSENT = "Absent"
    STATUS_HALF_DAY = "Half Day"
    STATUS_PAID_LEAVE = "Paid Leave"
    STATUS_UNPAID_LEAVE = "Unpaid Leave"
    STATUS_HOLIDAY = "Holiday"
    STATUS_WEEKLY_OFF = "Weekly Off"

    STATUSES = [
        STATUS_PRESENT,
        STATUS_ABSENT,
        STATUS_HALF_DAY,
        STATUS_PAID_LEAVE,
        STATUS_UNPAID_LEAVE,
        STATUS_HOLIDAY,
        STATUS_WEEKLY_OFF,
    ]

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=False, index=True
    )
    date = db.Column(db.Date, nullable=False, index=True)
    status = db.Column(db.String(30), default=STATUS_PRESENT, nullable=False)
    check_in = db.Column(db.Time, nullable=True)
    check_out = db.Column(db.Time, nullable=True)
    overtime_hours = db.Column(db.Numeric(5, 2), default=0, nullable=False)
    remarks = db.Column(db.String(255), nullable=True)
    recorded_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    employee = db.relationship("Employee", back_populates="attendance_records")
    recorded_by = db.relationship("User")

    def __repr__(self) -> str:
        return f"<Attendance emp={self.employee_id} date={self.date} {self.status}>"
