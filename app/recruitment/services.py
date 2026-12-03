import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import pymupdf  # PyMuPDF
import pandas as pd
from app.extensions import db
from app.models.candidate import Candidate, CandidateStatusHistory
from app.models.user import Role
from app.notifications.services import notify_roles
from app.utils.audit_service import log_audit
from app.utils.id_generator import generate_sequential_code


def normalize_phone(phone: str | None) -> str:
    if not phone:
        return ""
    digits = re.sub(r"\D", "", phone)
    return digits[-10:] if len(digits) >= 10 else digits


def find_duplicate_candidates(
    email: str | None, mobile: str | None, exclude_id: int | None = None
) -> list[Candidate]:
    email_clean = (email or "").strip().lower()
    phone_norm = normalize_phone(mobile)

    query = Candidate.query
    if exclude_id:
        query = query.filter(Candidate.id != exclude_id)

    matches = []
    for cand in query.all():
        if email_clean and cand.email.strip().lower() == email_clean:
            matches.append(cand)
        elif phone_norm and normalize_phone(cand.mobile) == phone_norm:
            matches.append(cand)
    return matches


def extract_resume_info(pdf_path: str) -> dict:
    """Extract text and best-effort candidate metadata from a PDF using PyMuPDF."""
    result = {
        "text": "",
        "is_scanned": False,
        "full_name": "",
        "email": "",
        "mobile": "",
        "qualification": "",
        "total_experience": "",
        "current_company": "",
    }
    try:
        with pymupdf.open(pdf_path) as doc:
            pages_text = [page.get_text("text") or "" for page in doc]
        raw_text = "\n".join(pages_text).strip()
    except Exception:
        result["is_scanned"] = True
        return result

    if len(raw_text) < 25:
        result["is_scanned"] = True
        result["text"] = raw_text
        return result

    result["text"] = raw_text[:25000]

    # Email
    email_match = re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", raw_text)
    if email_match:
        result["email"] = email_match.group(0).lower()

    # Indian / international mobile
    phone_match = re.search(r"(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}", raw_text)
    if phone_match:
        result["mobile"] = re.sub(r"\s+", "", phone_match.group(0))

    # Name heuristic: first non-empty line without digits/email/resume header words
    for line in raw_text.splitlines():
        clean = line.strip()
        if not clean or len(clean) < 3 or len(clean) > 60:
            continue
        lower = clean.lower()
        if any(w in lower for w in ("resume", "curriculum vitae", "cv", "email", "phone", "mobile", "@")):
            continue
        if re.search(r"\d", clean):
            continue
        if len(clean.split()) in {2, 3, 4}:
            result["full_name"] = clean.title()
            break

    # Qualification heuristic
    qual_match = re.search(
        r"\b(B\.?E\.?|B\.?Tech|M\.?Tech|M\.?E\.?|Diploma|B\.?Sc|M\.?Sc|MBA|B\.?Com|M\.?Com|ITI|Ph\.?D)\b[^\n,]*",
        raw_text,
        re.IGNORECASE,
    )
    if qual_match:
        result["qualification"] = qual_match.group(0).strip()[:120]

    # Experience heuristic
    exp_match = re.search(
        r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s*(?:of\s+)?(?:experience|exp)?",
        raw_text,
        re.IGNORECASE,
    )
    if exp_match:
        result["total_experience"] = exp_match.group(1)

    # Company heuristic
    comp_match = re.search(
        r"(?:Current\s+Company|Company|Employer|Organization)\s*[:\-]\s*([^\n]{2,80})",
        raw_text,
        re.IGNORECASE,
    )
    if comp_match:
        result["current_company"] = comp_match.group(1).strip()

    return result


def change_candidate_status(
    candidate: Candidate, new_status: str, user, remarks: str = ""
) -> tuple[bool, str]:
    if new_status not in Candidate.STATUSES:
        return False, "Invalid recruitment status."

    if new_status in Candidate.HEAD_HR_ONLY_STATUSES and not user.is_head_hr:
        return False, "Only Head HR can mark a candidate as Selected or Rejected."

    prev_status = candidate.status
    if prev_status == new_status and not remarks:
        return True, "Status unchanged."

    candidate.status = new_status
    history = CandidateStatusHistory(
        candidate_id=candidate.id,
        previous_status=prev_status,
        new_status=new_status,
        changed_by_id=user.id,
        remarks=remarks or None,
    )
    db.session.add(history)
    log_audit(
        "CANDIDATE_STATUS_CHANGED",
        "Recruitment",
        record_id=candidate.id,
        details=f"{candidate.candidate_code}: {prev_status} -> {new_status}. {remarks}".strip(),
        user_id=user.id,
    )

    if new_status == Candidate.STATUS_SHORTLISTED:
        notify_roles(
            [Role.HEAD_HR, Role.EXECUTIVE_HR],
            f"Candidate Shortlisted: {candidate.full_name}",
            f"{candidate.full_name} ({candidate.applied_position}) was shortlisted.",
            category="Recruitment",
            link_url=f"/recruitment/candidates/{candidate.id}",
            exclude_user_id=user.id,
        )
    elif new_status == Candidate.STATUS_AWAITING_APPROVAL:
        notify_roles(
            [Role.HEAD_HR],
            f"Approval Needed: {candidate.full_name}",
            f"{candidate.full_name} is awaiting Head HR final decision for {candidate.applied_position}.",
            category="Recruitment",
            link_url=f"/recruitment/candidates/{candidate.id}",
        )
    elif new_status in {Candidate.STATUS_SELECTED, Candidate.STATUS_REJECTED}:
        notify_roles(
            [Role.EXECUTIVE_HR],
            f"Candidate {new_status}: {candidate.full_name}",
            f"Head HR marked {candidate.full_name} as {new_status}.",
            category="Recruitment",
            link_url=f"/recruitment/candidates/{candidate.id}",
        )

    return True, f"Status updated to {new_status}."


def generate_candidate_template_excel() -> io.BytesIO:
    columns = [
        "full_name",
        "mobile",
        "email",
        "applied_position",
        "recruitment_source",
        "qualification",
        "specialization",
        "total_experience",
        "current_company",
        "current_designation",
        "current_salary",
        "expected_salary",
        "notice_period",
        "registration_date",
        "remarks",
    ]
    sample = [
        {
            "full_name": "Suresh Kale",
            "mobile": "9822011223",
            "email": "suresh.kale@example.com",
            "applied_position": "Civil Engineer",
            "recruitment_source": "LinkedIn",
            "qualification": "B.E. Civil",
            "specialization": "Structural Engineering",
            "total_experience": 4.5,
            "current_company": "Apex Infra Pvt Ltd",
            "current_designation": "Site Engineer",
            "current_salary": 42000,
            "expected_salary": 52000,
            "notice_period": "30 Days",
            "registration_date": date.today().isoformat(),
            "remarks": "Experienced in commercial building projects",
        }
    ]
    df = pd.DataFrame(sample, columns=columns)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Candidates")
    buf.seek(0)
    return buf


def export_candidates_excel(candidates: list[Candidate]) -> io.BytesIO:
    rows = [
        {
            "Candidate ID": c.candidate_code,
            "Full Name": c.full_name,
            "Mobile": c.mobile,
            "Email": c.email,
            "Applied Position": c.applied_position,
            "Qualification": c.qualification or "",
            "Experience (Yrs)": float(c.total_experience or 0),
            "Current Company": c.current_company or "",
            "Current Salary": float(c.current_salary or 0) if c.current_salary else "",
            "Expected Salary": float(c.expected_salary or 0) if c.expected_salary else "",
            "Recruitment Source": c.recruitment_source,
            "Registration Date": c.registration_date.isoformat() if c.registration_date else "",
            "Status": c.status,
            "Remarks": c.remarks or "",
        }
        for c in candidates
    ]
    df = pd.DataFrame(rows)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Candidates")
    buf.seek(0)
    return buf


def import_candidates_from_excel(file_storage, user) -> dict:
    summary = {
        "total": 0,
        "imported": 0,
        "failed": 0,
        "duplicates": 0,
        "errors": [],
    }
    try:
        df = pd.read_excel(file_storage)
    except Exception as exc:
        summary["errors"].append(f"Unable to read Excel file: {exc}")
        return summary

    df.columns = [str(c).strip().lower() for c in df.columns]
    required = {"full_name", "mobile", "email", "applied_position", "recruitment_source"}
    missing = required - set(df.columns)
    if missing:
        summary["errors"].append(f"Missing required columns: {', '.join(sorted(missing))}")
        return summary

    summary["total"] = len(df)
    staged_candidates = []
    seen_emails = set()
    seen_phones = set()

    for idx, row in df.iterrows():
        row_num = idx + 2
        full_name = str(row.get("full_name", "") or "").strip()
        mobile = str(row.get("mobile", "") or "").strip()
        if mobile.endswith(".0"):
            mobile = mobile[:-2]
        email = str(row.get("email", "") or "").strip().lower()
        position = str(row.get("applied_position", "") or "").strip()
        source = str(row.get("recruitment_source", "") or "").strip() or "Other"

        if not full_name or not mobile or not email or not position:
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Missing mandatory fields.")
            continue

        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Invalid email '{email}'.")
            continue

        phone_digits = normalize_phone(mobile)
        if len(phone_digits) < 10:
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Invalid phone number '{mobile}'.")
            continue

        if email in seen_emails or phone_digits in seen_phones or find_duplicate_candidates(email, mobile):
            summary["duplicates"] += 1
            summary["errors"].append(f"Row {row_num}: Duplicate candidate ({email} / {mobile}).")
            continue

        seen_emails.add(email)
        seen_phones.add(phone_digits)

        exp_val = Decimal("0")
        if pd.notna(row.get("total_experience")):
            try:
                exp_val = Decimal(str(row.get("total_experience")))
            except InvalidOperation:
                summary["failed"] += 1
                summary["errors"].append(f"Row {row_num}: Invalid experience value.")
                continue

        reg_date = date.today()
        if pd.notna(row.get("registration_date")):
            try:
                reg_date = pd.to_datetime(row.get("registration_date")).date()
            except Exception:
                summary["failed"] += 1
                summary["errors"].append(f"Row {row_num}: Invalid registration_date.")
                continue

        def _opt_dec(val):
            if pd.isna(val) or str(val).strip() == "":
                return None
            return Decimal(str(val))

        try:
            cur_sal = _opt_dec(row.get("current_salary"))
            exp_sal = _opt_dec(row.get("expected_salary"))
        except InvalidOperation:
            summary["failed"] += 1
            summary["errors"].append(f"Row {row_num}: Invalid salary numeric value.")
            continue

        staged_candidates.append(
            {
                "full_name": full_name,
                "mobile": mobile,
                "email": email,
                "applied_position": position,
                "recruitment_source": source if source in Candidate.SOURCES else "Other",
                "qualification": str(row.get("qualification", "") or "").strip() or None,
                "specialization": str(row.get("specialization", "") or "").strip() or None,
                "total_experience": exp_val,
                "current_company": str(row.get("current_company", "") or "").strip() or None,
                "current_designation": str(row.get("current_designation", "") or "").strip() or None,
                "current_salary": cur_sal,
                "expected_salary": exp_sal,
                "notice_period": str(row.get("notice_period", "") or "").strip() or None,
                "registration_date": reg_date,
                "remarks": str(row.get("remarks", "") or "").strip() or None,
            }
        )

    if summary["failed"] > 0:
        # Strict validation: do not partially import invalid rows silently
        return summary

    for item in staged_candidates:
        code = generate_sequential_code(Candidate, "candidate_code", "YULA-CAN-")
        cand = Candidate(
            candidate_code=code,
            assigned_hr_id=user.id,
            created_by_id=user.id,
            status=Candidate.STATUS_NEW,
            **item,
        )
        db.session.add(cand)
        db.session.flush()
        db.session.add(
            CandidateStatusHistory(
                candidate_id=cand.id,
                previous_status=None,
                new_status=Candidate.STATUS_NEW,
                changed_by_id=user.id,
                remarks="Imported via Excel",
            )
        )
        summary["imported"] += 1

    if summary["imported"] > 0:
        log_audit(
            "CANDIDATES_EXCEL_IMPORT",
            "Recruitment",
            details=f"Imported {summary['imported']} candidates from Excel.",
            user_id=user.id,
        )
        db.session.commit()

    return summary
