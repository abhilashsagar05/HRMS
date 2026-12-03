from datetime import date, datetime, timezone
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class Candidate(db.Model):
    __tablename__ = "candidates"

    STATUS_NEW = "New Application"
    STATUS_CONTACTED = "Contacted"
    STATUS_INTERESTED = "Interested"
    STATUS_NOT_INTERESTED = "Not Interested"
    STATUS_SHORTLISTED = "Shortlisted"
    STATUS_INTERVIEW_SCHEDULED = "Interview Scheduled"
    STATUS_INTERVIEW_COMPLETED = "Interview Completed"
    STATUS_AWAITING_APPROVAL = "Awaiting Head HR Approval"
    STATUS_SELECTED = "Selected"
    STATUS_REJECTED = "Rejected"
    STATUS_ON_HOLD = "On Hold"

    STATUSES = [
        STATUS_NEW,
        STATUS_CONTACTED,
        STATUS_INTERESTED,
        STATUS_NOT_INTERESTED,
        STATUS_SHORTLISTED,
        STATUS_INTERVIEW_SCHEDULED,
        STATUS_INTERVIEW_COMPLETED,
        STATUS_AWAITING_APPROVAL,
        STATUS_SELECTED,
        STATUS_REJECTED,
        STATUS_ON_HOLD,
    ]

    HEAD_HR_ONLY_STATUSES = {STATUS_SELECTED, STATUS_REJECTED}

    SOURCES = [
        "LinkedIn",
        "Naukri",
        "Indeed",
        "WhatsApp",
        "Facebook",
        "Instagram",
        "Employee Referral",
        "Direct Application",
        "Other Job Portals",
        "Other",
    ]

    id = db.Column(db.Integer, primary_key=True)
    candidate_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(120), nullable=False, index=True)
    mobile = db.Column(db.String(20), nullable=False, index=True)
    email = db.Column(db.String(120), nullable=False, index=True)
    gender = db.Column(db.String(20), nullable=True)
    date_of_birth = db.Column(db.Date, nullable=True)

    qualification = db.Column(db.String(150), nullable=True)
    specialization = db.Column(db.String(150), nullable=True)
    total_experience = db.Column(db.Numeric(4, 1), default=0, nullable=False)
    current_company = db.Column(db.String(150), nullable=True)
    current_designation = db.Column(db.String(120), nullable=True)
    current_salary = db.Column(db.Numeric(12, 2), nullable=True)
    expected_salary = db.Column(db.Numeric(12, 2), nullable=True)
    notice_period = db.Column(db.String(60), nullable=True)

    applied_position = db.Column(db.String(150), nullable=False, index=True)
    job_opening_id = db.Column(
        db.Integer, db.ForeignKey("job_openings.id"), nullable=True, index=True
    )
    recruitment_source = db.Column(db.String(80), nullable=False, index=True)
    source_details = db.Column(db.String(150), nullable=True)
    registration_date = db.Column(db.Date, default=date.today, nullable=False)
    status = db.Column(db.String(50), default=STATUS_NEW, nullable=False, index=True)
    assigned_hr_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    remarks = db.Column(db.Text, nullable=True)

    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    job_opening = db.relationship("JobOpening", back_populates="candidates")
    assigned_hr = db.relationship("User", foreign_keys=[assigned_hr_id])
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    resumes = db.relationship(
        "CandidateResume", back_populates="candidate", lazy="dynamic", cascade="all, delete-orphan"
    )
    status_history = db.relationship(
        "CandidateStatusHistory",
        back_populates="candidate",
        lazy="dynamic",
        cascade="all, delete-orphan",
        order_by="CandidateStatusHistory.changed_at.desc()",
    )
    followups = db.relationship(
        "CandidateFollowup",
        back_populates="candidate",
        lazy="dynamic",
        cascade="all, delete-orphan",
        order_by="CandidateFollowup.followup_date.desc()",
    )
    interviews = db.relationship(
        "Interview", back_populates="candidate", lazy="dynamic", cascade="all, delete-orphan"
    )
    approvals = db.relationship(
        "RecruitmentApproval",
        back_populates="candidate",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )
    converted_employee = db.relationship(
        "Employee", back_populates="candidate", uselist=False
    )

    @property
    def primary_resume(self):
        resume = self.resumes.filter_by(is_primary=True).first()
        if not resume:
            resume = self.resumes.order_by(CandidateResume.uploaded_at.desc()).first()
        return resume

    def __repr__(self) -> str:
        return f"<Candidate {self.candidate_code} - {self.full_name}>"


class CandidateResume(db.Model):
    __tablename__ = "candidate_resumes"

    id = db.Column(db.Integer, primary_key=True)
    candidate_id = db.Column(
        db.Integer, db.ForeignKey("candidates.id"), nullable=False, index=True
    )
    original_filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False, unique=True)
    file_size = db.Column(db.Integer, nullable=False)
    extracted_text = db.Column(db.Text, nullable=True)
    extracted_data_json = db.Column(db.JSON, nullable=True)
    is_primary = db.Column(db.Boolean, default=True, nullable=False)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    uploaded_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    candidate = db.relationship("Candidate", back_populates="resumes")
    uploaded_by = db.relationship("User")


class CandidateStatusHistory(db.Model):
    __tablename__ = "candidate_status_history"

    id = db.Column(db.Integer, primary_key=True)
    candidate_id = db.Column(
        db.Integer, db.ForeignKey("candidates.id"), nullable=False, index=True
    )
    previous_status = db.Column(db.String(50), nullable=True)
    new_status = db.Column(db.String(50), nullable=False)
    changed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    changed_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    remarks = db.Column(db.Text, nullable=True)

    candidate = db.relationship("Candidate", back_populates="status_history")
    changed_by = db.relationship("User")


class CandidateFollowup(db.Model):
    __tablename__ = "candidate_followups"

    METHODS = ["Phone Call", "WhatsApp", "Email", "In Person", "LinkedIn", "Other"]
    STATUSES = ["Pending", "Completed", "Rescheduled", "No Response"]

    id = db.Column(db.Integer, primary_key=True)
    candidate_id = db.Column(
        db.Integer, db.ForeignKey("candidates.id"), nullable=False, index=True
    )
    followup_date = db.Column(db.Date, nullable=False)
    contact_method = db.Column(db.String(50), nullable=False)
    remarks = db.Column(db.Text, nullable=False)
    next_followup_date = db.Column(db.Date, nullable=True, index=True)
    status = db.Column(db.String(30), default="Completed", nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    candidate = db.relationship("Candidate", back_populates="followups")
    created_by = db.relationship("User")
