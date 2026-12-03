from datetime import datetime, timezone
from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class SystemSetting(db.Model):
    __tablename__ = "system_settings"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False, index=True)
    value = db.Column(db.Text, nullable=True)
    category = db.Column(db.String(50), default="General", nullable=False)
    description = db.Column(db.String(255), nullable=True)
    updated_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    updated_at = db.Column(
        db.DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    updated_by = db.relationship("User")

    DEFAULTS = {
        "company_name": ("YULA CONSTRUCTIONS", "Company", "Legal company name"),
        "company_tagline": ("Building Excellence, Managing People", "Company", "Company tagline"),
        "company_address": (
            "Plot 42, Sector 18, Infrastructure Hub, Pune, Maharashtra - 411001",
            "Company",
            "Registered office address",
        ),
        "company_phone": ("+91 20 2555 0140", "Company", "Company phone number"),
        "company_email": ("hr@yulaconstructions.com", "Company", "HR contact email"),
        "company_logo": ("", "Company", "Uploaded custom company logo filename"),
        "designations": (
            "Project Manager,Civil Engineer,Site Engineer,Site Supervisor,Safety Officer,"
            "Electrical Engineer,Quantity Surveyor,Accountant,HR Executive,Head HR,"
            "Office Administrator,Store Keeper",
            "HR",
            "Comma-separated list of designations",
        ),
        "recruitment_sources": (
            "LinkedIn,Naukri,Indeed,WhatsApp,Facebook,Instagram,"
            "Employee Referral,Direct Application,Other Job Portals,Other",
            "Recruitment",
            "Comma-separated list of recruitment sources",
        ),
        "working_days_per_month": ("26", "Payroll", "Standard monthly working days"),
        "salary_calculation_method": (
            "prorated_working_days",
            "Payroll",
            "prorated_working_days or calendar_days",
        ),
        "salary_payment_date": ("7", "Payroll", "Monthly salary disbursement day"),
        "financial_year": ("2026-2027", "Payroll", "Active financial year"),
        "default_pf_rate": ("12.00", "Payroll", "Default PF percentage on Basic"),
        "default_esi_rate": ("0.75", "Payroll", "Default ESI percentage on Gross"),
        "default_pt_amount": ("200.00", "Payroll", "Default monthly Professional Tax (INR)"),
        "overtime_multiplier": ("1.5", "Payroll", "Overtime hourly multiplier"),
        "exec_hr_can_create_jobs": ("true", "Permissions", "Allow Executive HR to create job openings"),
    }

    @classmethod
    def get_value(cls, key: str, default: str | None = None) -> str:
        row = cls.query.filter_by(key=key).first()
        if row and row.value is not None:
            return row.value
        if key in cls.DEFAULTS:
            return cls.DEFAULTS[key][0]
        return default or ""

    @classmethod
    def get_all_dict(cls) -> dict[str, str]:
        result = {k: v[0] for k, v in cls.DEFAULTS.items()}
        for row in cls.query.all():
            result[row.key] = row.value or ""
        return result

    @classmethod
    def set_value(cls, key: str, value: str, user_id: int | None = None) -> "SystemSetting":
        row = cls.query.filter_by(key=key).first()
        if not row:
            meta = cls.DEFAULTS.get(key, ("", "General", ""))
            row = cls(key=key, category=meta[1], description=meta[2])
            db.session.add(row)
        row.value = str(value)
        row.updated_by_id = user_id
        return row
