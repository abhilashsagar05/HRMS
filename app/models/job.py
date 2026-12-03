from datetime import datetime, timezone
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class JobOpening(db.Model):
    __tablename__ = "job_openings"

    STATUS_OPEN = "Open"
    STATUS_CLOSED = "Closed"
    STATUS_ON_HOLD = "On Hold"
    STATUSES = [STATUS_OPEN, STATUS_CLOSED, STATUS_ON_HOLD]

    id = db.Column(db.Integer, primary_key=True)
    job_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    title = db.Column(db.String(150), nullable=False, index=True)
    department_id = db.Column(
        db.Integer, db.ForeignKey("departments.id"), nullable=False, index=True
    )
    vacancies = db.Column(db.Integer, default=1, nullable=False)
    required_qualification = db.Column(db.String(150), nullable=True)
    required_experience = db.Column(db.String(100), nullable=True)
    required_skills = db.Column(db.Text, nullable=True)
    description = db.Column(db.Text, nullable=True)
    salary_min = db.Column(db.Numeric(12, 2), nullable=True)
    salary_max = db.Column(db.Numeric(12, 2), nullable=True)
    location = db.Column(db.String(120), nullable=True)
    employment_type = db.Column(db.String(50), default="Full-Time", nullable=False)
    opening_date = db.Column(db.Date, nullable=False)
    closing_date = db.Column(db.Date, nullable=True)
    status = db.Column(db.String(30), default=STATUS_OPEN, nullable=False, index=True)

    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    department = db.relationship("Department", back_populates="job_openings")
    created_by = db.relationship("User")
    candidates = db.relationship("Candidate", back_populates="job_opening", lazy="dynamic")
    interviews = db.relationship("Interview", back_populates="job_opening", lazy="dynamic")

    @property
    def salary_range_display(self) -> str:
        if self.salary_min and self.salary_max:
            return f"INR {self.salary_min:,.0f} - {self.salary_max:,.0f}"
        if self.salary_min:
            return f"From INR {self.salary_min:,.0f}"
        if self.salary_max:
            return f"Up to INR {self.salary_max:,.0f}"
        return "Negotiable"

    def __repr__(self) -> str:
        return f"<JobOpening {self.job_code} - {self.title}>"
