from datetime import datetime, timezone
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class Interview(db.Model):
    __tablename__ = "interviews"

    MODES = ["In Person", "Online", "Telephone"]

    STATUS_SCHEDULED = "Scheduled"
    STATUS_RESCHEDULED = "Rescheduled"
    STATUS_COMPLETED = "Completed"
    STATUS_CANCELLED = "Cancelled"
    STATUS_NO_SHOW = "No Show"
    STATUSES = [
        STATUS_SCHEDULED,
        STATUS_RESCHEDULED,
        STATUS_COMPLETED,
        STATUS_CANCELLED,
        STATUS_NO_SHOW,
    ]

    id = db.Column(db.Integer, primary_key=True)
    interview_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    candidate_id = db.Column(
        db.Integer, db.ForeignKey("candidates.id"), nullable=False, index=True
    )
    job_opening_id = db.Column(
        db.Integer, db.ForeignKey("job_openings.id"), nullable=True, index=True
    )
    interview_date = db.Column(db.Date, nullable=False, index=True)
    interview_time = db.Column(db.Time, nullable=False)
    mode = db.Column(db.String(30), default="In Person", nullable=False)
    location = db.Column(db.String(200), nullable=True)
    meeting_link = db.Column(db.String(255), nullable=True)
    interviewers = db.Column(db.String(255), nullable=False)
    notes = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(30), default=STATUS_SCHEDULED, nullable=False, index=True)
    outcome = db.Column(db.String(100), nullable=True)

    scheduled_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    candidate = db.relationship("Candidate", back_populates="interviews")
    job_opening = db.relationship("JobOpening", back_populates="interviews")
    scheduled_by = db.relationship("User")
    feedbacks = db.relationship(
        "InterviewFeedback",
        back_populates="interview",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    @property
    def average_rating(self) -> float | None:
        items = self.feedbacks.all()
        if not items:
            return None
        return round(sum(f.overall_rating for f in items) / len(items), 2)

    def __repr__(self) -> str:
        return f"<Interview {self.interview_code}>"


class InterviewFeedback(db.Model):
    __tablename__ = "interview_feedback"

    id = db.Column(db.Integer, primary_key=True)
    interview_id = db.Column(
        db.Integer, db.ForeignKey("interviews.id"), nullable=False, index=True
    )
    reviewer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

    technical_knowledge = db.Column(db.Integer, nullable=False)
    communication_skills = db.Column(db.Integer, nullable=False)
    relevant_experience = db.Column(db.Integer, nullable=False)
    problem_solving = db.Column(db.Integer, nullable=False)
    overall_rating = db.Column(db.Integer, nullable=False)

    strengths = db.Column(db.Text, nullable=True)
    weaknesses = db.Column(db.Text, nullable=True)
    remarks = db.Column(db.Text, nullable=False)
    recommendation = db.Column(db.String(50), nullable=True)
    submitted_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    interview = db.relationship("Interview", back_populates="feedbacks")
    reviewer = db.relationship("User")


class RecruitmentApproval(db.Model):
    __tablename__ = "recruitment_approvals"

    DECISION_PENDING = "Pending"
    DECISION_APPROVED = "Approved"
    DECISION_REJECTED = "Rejected"
    DECISION_ON_HOLD = "On Hold"
    DECISION_REINTERVIEW = "Another Interview Requested"
    DECISIONS = [
        DECISION_PENDING,
        DECISION_APPROVED,
        DECISION_REJECTED,
        DECISION_ON_HOLD,
        DECISION_REINTERVIEW,
    ]

    id = db.Column(db.Integer, primary_key=True)
    candidate_id = db.Column(
        db.Integer, db.ForeignKey("candidates.id"), nullable=False, index=True
    )
    interview_id = db.Column(
        db.Integer, db.ForeignKey("interviews.id"), nullable=True
    )
    submitted_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    submitted_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    submission_remarks = db.Column(db.Text, nullable=True)

    decision = db.Column(db.String(50), default=DECISION_PENDING, nullable=False, index=True)
    decided_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    decided_at = db.Column(db.DateTime(timezone=True), nullable=True)
    decision_remarks = db.Column(db.Text, nullable=True)

    candidate = db.relationship("Candidate", back_populates="approvals")
    interview = db.relationship("Interview")
    submitted_by = db.relationship("User", foreign_keys=[submitted_by_id])
    decided_by = db.relationship("User", foreign_keys=[decided_by_id])
