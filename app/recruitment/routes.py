import os
from datetime import date, datetime, timezone
from decimal import Decimal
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
from flask_login import current_user
from app.extensions import db
from app.models.candidate import (
    Candidate,
    CandidateFollowup,
    CandidateResume,
    CandidateStatusHistory,
)
from app.models.employee import Department
from app.models.interview import Interview, InterviewFeedback, RecruitmentApproval
from app.models.job import JobOpening
from app.models.settings import SystemSetting
from app.models.user import Role, User
from app.notifications.services import notify_roles
from app.recruitment import recruitment_bp
from app.recruitment.forms import (
    CandidateForm,
    InterviewFeedbackForm,
    InterviewForm,
    JobOpeningForm,
)
from app.recruitment.services import (
    change_candidate_status,
    export_candidates_excel,
    extract_resume_info,
    find_duplicate_candidates,
    generate_candidate_template_excel,
    import_candidates_from_excel,
)
from app.utils.audit_service import log_audit
from app.utils.decorators import head_hr_required, hr_required
from app.utils.file_security import safe_join_path, save_uploaded_file, validate_file_magic
from app.utils.id_generator import generate_sequential_code


def _populate_candidate_form_choices(form: CandidateForm) -> None:
    open_jobs = JobOpening.query.order_by(JobOpening.title).all()
    form.job_opening_id.choices = [(0, "-- Manual / General Position --")] + [
        (j.id, f"{j.job_code} - {j.title} ({j.status})") for j in open_jobs
    ]
    sources_raw = SystemSetting.get_value("recruitment_sources")
    sources = [s.strip() for s in sources_raw.split(",") if s.strip()] if sources_raw else Candidate.SOURCES
    form.recruitment_source.choices = [(s, s) for s in sources]

    hr_users = (
        User.query.join(Role)
        .filter(Role.name.in_([Role.HEAD_HR, Role.EXECUTIVE_HR]), User.is_active.is_(True))
        .order_by(User.full_name)
        .all()
    )
    form.assigned_hr_id.choices = [(u.id, f"{u.full_name} ({u.role_display})") for u in hr_users]


def _save_resume_for_candidate(candidate: Candidate, file_storage, user) -> tuple[bool, str]:
    ok, msg = validate_file_magic(file_storage, current_app.config["ALLOWED_RESUME_EXTENSIONS"])
    if not ok:
        return False, msg

    original_name, stored_name, size = save_uploaded_file(
        file_storage, current_app.config["RESUME_UPLOAD_FOLDER"], prefix="resume"
    )
    full_path = safe_join_path(current_app.config["RESUME_UPLOAD_FOLDER"], stored_name)
    parsed = extract_resume_info(full_path)

    # Mark older resumes non-primary
    CandidateResume.query.filter_by(candidate_id=candidate.id).update({"is_primary": False})
    resume = CandidateResume(
        candidate_id=candidate.id,
        original_filename=original_name,
        stored_filename=stored_name,
        file_size=size,
        extracted_text=parsed.get("text", ""),
        extracted_data_json=parsed,
        is_primary=True,
        uploaded_by_id=user.id,
    )
    db.session.add(resume)
    return True, "Resume uploaded."


# ---------------- CANDIDATES ----------------


@recruitment_bp.route("/candidates")
@hr_required
def candidate_list():
    page = max(1, request.args.get("page", 1, type=int))
    q = request.args.get("q", "").strip()
    status_filter = request.args.get("status", "").strip()
    source_filter = request.args.get("source", "").strip()
    job_id = request.args.get("job_id", type=int)

    query = Candidate.query
    if q:
        like = f"%{q}%"
        query = query.filter(
            (Candidate.full_name.ilike(like))
            | (Candidate.candidate_code.ilike(like))
            | (Candidate.email.ilike(like))
            | (Candidate.mobile.ilike(like))
            | (Candidate.applied_position.ilike(like))
        )
    if status_filter:
        query = query.filter(Candidate.status == status_filter)
    if source_filter:
        query = query.filter(Candidate.recruitment_source == source_filter)
    if job_id:
        query = query.filter(Candidate.job_opening_id == job_id)

    pagination = query.order_by(Candidate.created_at.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    jobs = JobOpening.query.order_by(JobOpening.title).all()
    return render_template(
        "recruitment/candidates_list.html",
        pagination=pagination,
        statuses=Candidate.STATUSES,
        sources=Candidate.SOURCES,
        jobs=jobs,
        q=q,
        status_filter=status_filter,
        source_filter=source_filter,
        selected_job_id=job_id,
    )


@recruitment_bp.route("/candidates/parse-resume", methods=["POST"])
@hr_required
def parse_resume_prefill():
    """Upload a PDF temporarily to extract fields with PyMuPDF for HR review before saving."""
    form = CandidateForm()
    _populate_candidate_form_choices(form)

    pdf_file = request.files.get("resume_pdf")
    if not pdf_file or not pdf_file.filename:
        flash("Please choose a PDF resume to parse.", "warning")
        return redirect(url_for("recruitment.candidate_create"))

    ok, msg = validate_file_magic(pdf_file, {"pdf"})
    if not ok:
        flash(msg, "danger")
        return redirect(url_for("recruitment.candidate_create"))

    original_name, stored_name, _ = save_uploaded_file(
        pdf_file, current_app.config["RESUME_UPLOAD_FOLDER"], prefix="staged"
    )
    full_path = safe_join_path(current_app.config["RESUME_UPLOAD_FOLDER"], stored_name)
    parsed = extract_resume_info(full_path)

    if parsed.get("full_name"):
        form.full_name.data = parsed["full_name"]
    if parsed.get("email"):
        form.email.data = parsed["email"]
    if parsed.get("mobile"):
        form.mobile.data = parsed["mobile"]
    if parsed.get("qualification"):
        form.qualification.data = parsed["qualification"]
    if parsed.get("current_company"):
        form.current_company.data = parsed["current_company"]
    if parsed.get("total_experience"):
        try:
            form.total_experience.data = Decimal(parsed["total_experience"])
        except Exception:
            pass

    if parsed.get("is_scanned"):
        flash(
            "Scanned or image-based PDF detected — automatic text extraction was limited. "
            "Please review and enter candidate details manually.",
            "warning",
        )
    else:
        flash(
            "Resume text extracted via PyMuPDF. Please review and verify all fields before saving.",
            "info",
        )

    return render_template(
        "recruitment/candidate_form.html",
        form=form,
        title="Register Candidate (Review Extracted Resume)",
        staged_resume=stored_name,
        staged_resume_original=original_name,
        extracted_preview=parsed.get("text", "")[:1200],
        duplicates=[],
    )


@recruitment_bp.route("/candidates/new", methods=["GET", "POST"])
@hr_required
def candidate_create():
    form = CandidateForm()
    _populate_candidate_form_choices(form)
    duplicates = []

    if request.method == "GET":
        form.assigned_hr_id.data = current_user.id
        job_id = request.args.get("job_id", type=int)
        if job_id:
            job = db.session.get(JobOpening, job_id)
            if job:
                form.job_opening_id.data = job.id
                form.applied_position.data = job.title

    staged_resume = request.form.get("staged_resume", "").strip()
    staged_resume_original = request.form.get("staged_resume_original", "").strip()

    if form.validate_on_submit():
        email_clean = form.email.data.strip().lower()
        mobile_clean = form.mobile.data.strip()

        duplicates = find_duplicate_candidates(email_clean, mobile_clean)
        if duplicates and not form.allow_duplicate.data:
            flash(
                "Potential duplicate candidate(s) found matching this email or mobile number. "
                "Review below or check 'Confirm save even if potential duplicate exists' to proceed.",
                "warning",
            )
            return render_template(
                "recruitment/candidate_form.html",
                form=form,
                title="Register New Candidate",
                staged_resume=staged_resume,
                staged_resume_original=staged_resume_original,
                duplicates=duplicates,
            )

        job_id_val = form.job_opening_id.data if form.job_opening_id.data else None
        if job_id_val == 0:
            job_id_val = None

        code = generate_sequential_code(Candidate, "candidate_code", "YULA-CAN-")
        candidate = Candidate(
            candidate_code=code,
            full_name=form.full_name.data.strip(),
            mobile=mobile_clean,
            email=email_clean,
            gender=form.gender.data or None,
            date_of_birth=form.date_of_birth.data,
            qualification=form.qualification.data.strip() if form.qualification.data else None,
            specialization=form.specialization.data.strip() if form.specialization.data else None,
            total_experience=form.total_experience.data or Decimal("0"),
            current_company=form.current_company.data.strip() if form.current_company.data else None,
            current_designation=form.current_designation.data.strip() if form.current_designation.data else None,
            current_salary=form.current_salary.data,
            expected_salary=form.expected_salary.data,
            notice_period=form.notice_period.data.strip() if form.notice_period.data else None,
            job_opening_id=job_id_val,
            applied_position=form.applied_position.data.strip(),
            recruitment_source=form.recruitment_source.data,
            source_details=form.source_details.data.strip() if form.source_details.data else None,
            registration_date=form.registration_date.data,
            status=Candidate.STATUS_NEW,
            assigned_hr_id=form.assigned_hr_id.data or current_user.id,
            remarks=form.remarks.data.strip() if form.remarks.data else None,
            created_by_id=current_user.id,
        )
        db.session.add(candidate)
        db.session.flush()

        db.session.add(
            CandidateStatusHistory(
                candidate_id=candidate.id,
                previous_status=None,
                new_status=Candidate.STATUS_NEW,
                changed_by_id=current_user.id,
                remarks="Candidate registered",
            )
        )

        # Handle direct resume upload or staged parsed resume
        if form.resume_file.data and form.resume_file.data.filename:
            ok, msg = _save_resume_for_candidate(candidate, form.resume_file.data, current_user)
            if not ok:
                db.session.rollback()
                flash(msg, "danger")
                return render_template(
                    "recruitment/candidate_form.html",
                    form=form,
                    title="Register New Candidate",
                    duplicates=[],
                )
        elif staged_resume:
            try:
                staged_path = safe_join_path(current_app.config["RESUME_UPLOAD_FOLDER"], staged_resume)
                if os.path.exists(staged_path):
                    parsed = extract_resume_info(staged_path)
                    db.session.add(
                        CandidateResume(
                            candidate_id=candidate.id,
                            original_filename=staged_resume_original or staged_resume,
                            stored_filename=os.path.basename(staged_path),
                            file_size=os.path.getsize(staged_path),
                            extracted_text=parsed.get("text", ""),
                            extracted_data_json=parsed,
                            is_primary=True,
                            uploaded_by_id=current_user.id,
                        )
                    )
            except ValueError:
                pass

        log_audit(
            "CANDIDATE_CREATED",
            "Recruitment",
            record_id=candidate.id,
            details=f"Registered candidate {candidate.candidate_code} ({candidate.full_name})",
        )
        notify_roles(
            [Role.HEAD_HR, Role.EXECUTIVE_HR],
            f"New Candidate: {candidate.full_name}",
            f"Registered for {candidate.applied_position} via {candidate.recruitment_source}.",
            category="Recruitment",
            link_url=f"/recruitment/candidates/{candidate.id}",
            exclude_user_id=current_user.id,
        )
        db.session.commit()
        flash(f"Candidate {candidate.candidate_code} registered successfully.", "success")
        return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))

    return render_template(
        "recruitment/candidate_form.html",
        form=form,
        title="Register New Candidate",
        staged_resume=staged_resume,
        staged_resume_original=staged_resume_original,
        duplicates=duplicates,
    )


@recruitment_bp.route("/candidates/<int:candidate_id>")
@hr_required
def candidate_detail(candidate_id: int):
    candidate = Candidate.query.get_or_404(candidate_id)
    resumes = candidate.resumes.order_by(CandidateResume.uploaded_at.desc()).all()
    history = candidate.status_history.all()
    followups = candidate.followups.all()
    interviews = candidate.interviews.order_by(Interview.interview_date.desc()).all()
    approvals = candidate.approvals.order_by(RecruitmentApproval.submitted_at.desc()).all()

    allowed_statuses = [
        s
        for s in Candidate.STATUSES
        if current_user.is_head_hr or s not in Candidate.HEAD_HR_ONLY_STATUSES
    ]

    return render_template(
        "recruitment/candidate_detail.html",
        candidate=candidate,
        resumes=resumes,
        history=history,
        followups=followups,
        interviews=interviews,
        approvals=approvals,
        allowed_statuses=allowed_statuses,
        followup_methods=CandidateFollowup.METHODS,
        followup_statuses=CandidateFollowup.STATUSES,
    )


@recruitment_bp.route("/candidates/<int:candidate_id>/edit", methods=["GET", "POST"])
@hr_required
def candidate_edit(candidate_id: int):
    candidate = Candidate.query.get_or_404(candidate_id)
    form = CandidateForm(obj=candidate)
    _populate_candidate_form_choices(form)

    if request.method == "GET" and candidate.job_opening_id is None:
        form.job_opening_id.data = 0

    if form.validate_on_submit():
        email_clean = form.email.data.strip().lower()
        mobile_clean = form.mobile.data.strip()
        duplicates = find_duplicate_candidates(email_clean, mobile_clean, exclude_id=candidate.id)
        if duplicates and not form.allow_duplicate.data:
            flash(
                "Another candidate already uses this email or mobile number. "
                "Check duplicate confirmation to save anyway.",
                "warning",
            )
            return render_template(
                "recruitment/candidate_form.html",
                form=form,
                title=f"Edit Candidate {candidate.candidate_code}",
                candidate=candidate,
                duplicates=duplicates,
            )

        candidate.full_name = form.full_name.data.strip()
        candidate.mobile = mobile_clean
        candidate.email = email_clean
        candidate.gender = form.gender.data or None
        candidate.date_of_birth = form.date_of_birth.data
        candidate.qualification = form.qualification.data.strip() if form.qualification.data else None
        candidate.specialization = form.specialization.data.strip() if form.specialization.data else None
        candidate.total_experience = form.total_experience.data or Decimal("0")
        candidate.current_company = form.current_company.data.strip() if form.current_company.data else None
        candidate.current_designation = form.current_designation.data.strip() if form.current_designation.data else None
        candidate.current_salary = form.current_salary.data
        candidate.expected_salary = form.expected_salary.data
        candidate.notice_period = form.notice_period.data.strip() if form.notice_period.data else None
        candidate.job_opening_id = form.job_opening_id.data if form.job_opening_id.data else None
        candidate.applied_position = form.applied_position.data.strip()
        candidate.recruitment_source = form.recruitment_source.data
        candidate.source_details = form.source_details.data.strip() if form.source_details.data else None
        candidate.registration_date = form.registration_date.data
        candidate.assigned_hr_id = form.assigned_hr_id.data or candidate.assigned_hr_id
        candidate.remarks = form.remarks.data.strip() if form.remarks.data else None

        if form.resume_file.data and form.resume_file.data.filename:
            ok, msg = _save_resume_for_candidate(candidate, form.resume_file.data, current_user)
            if not ok:
                flash(msg, "danger")
                return render_template(
                    "recruitment/candidate_form.html",
                    form=form,
                    title=f"Edit Candidate {candidate.candidate_code}",
                    candidate=candidate,
                    duplicates=[],
                )

        log_audit(
            "CANDIDATE_UPDATED",
            "Recruitment",
            record_id=candidate.id,
            details=f"Updated candidate {candidate.candidate_code}",
        )
        db.session.commit()
        flash("Candidate details updated.", "success")
        return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))

    return render_template(
        "recruitment/candidate_form.html",
        form=form,
        title=f"Edit Candidate {candidate.candidate_code}",
        candidate=candidate,
        duplicates=[],
    )


@recruitment_bp.route("/candidates/<int:candidate_id>/upload-resume", methods=["POST"])
@hr_required
def upload_resume(candidate_id: int):
    candidate = Candidate.query.get_or_404(candidate_id)
    file_storage = request.files.get("resume_file")
    if not file_storage or not file_storage.filename:
        flash("No resume file selected.", "warning")
        return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))

    ok, msg = _save_resume_for_candidate(candidate, file_storage, current_user)
    if not ok:
        flash(msg, "danger")
        return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))

    log_audit(
        "RESUME_UPLOADED",
        "Recruitment",
        record_id=candidate.id,
        details=f"Uploaded resume for {candidate.candidate_code}",
    )
    db.session.commit()
    flash("Resume uploaded and parsed successfully.", "success")
    return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))


@recruitment_bp.route("/resumes/<int:resume_id>/download")
@hr_required
def download_resume(resume_id: int):
    resume = CandidateResume.query.get_or_404(resume_id)
    as_attachment = request.args.get("preview", "0") != "1"
    try:
        full_path = safe_join_path(
            current_app.config["RESUME_UPLOAD_FOLDER"], resume.stored_filename
        )
    except ValueError:
        abort(403)
    if not os.path.exists(full_path):
        abort(404)
    return send_from_directory(
        current_app.config["RESUME_UPLOAD_FOLDER"],
        os.path.basename(full_path),
        as_attachment=as_attachment,
        download_name=resume.original_filename,
        mimetype="application/pdf",
    )


@recruitment_bp.route("/candidates/<int:candidate_id>/status", methods=["POST"])
@hr_required
def update_candidate_status(candidate_id: int):
    candidate = Candidate.query.get_or_404(candidate_id)
    new_status = request.form.get("status", "").strip()
    remarks = request.form.get("remarks", "").strip()

    if new_status in Candidate.HEAD_HR_ONLY_STATUSES and not current_user.is_head_hr:
        abort(403)

    ok, msg = change_candidate_status(candidate, new_status, current_user, remarks=remarks)
    if not ok:
        flash(msg, "danger")
    else:
        db.session.commit()
        flash(msg, "success")

    next_view = request.form.get("next", "")
    if next_view == "pipeline":
        return redirect(url_for("recruitment.pipeline"))
    return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))


@recruitment_bp.route("/candidates/<int:candidate_id>/followups", methods=["POST"])
@hr_required
def add_followup(candidate_id: int):
    candidate = Candidate.query.get_or_404(candidate_id)
    followup_date_str = request.form.get("followup_date", "").strip()
    next_date_str = request.form.get("next_followup_date", "").strip()
    method = request.form.get("contact_method", "Phone Call").strip()
    status = request.form.get("status", "Completed").strip()
    remarks = request.form.get("remarks", "").strip()

    if not remarks:
        flash("Follow-up remarks are required.", "danger")
        return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))

    try:
        f_date = date.fromisoformat(followup_date_str) if followup_date_str else date.today()
        n_date = date.fromisoformat(next_date_str) if next_date_str else None
    except ValueError:
        flash("Invalid follow-up date format.", "danger")
        return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))

    fu = CandidateFollowup(
        candidate_id=candidate.id,
        followup_date=f_date,
        contact_method=method,
        remarks=remarks,
        next_followup_date=n_date,
        status=status,
        created_by_id=current_user.id,
    )
    db.session.add(fu)
    log_audit(
        "CANDIDATE_FOLLOWUP_ADDED",
        "Recruitment",
        record_id=candidate.id,
        details=f"Follow-up via {method} for {candidate.candidate_code}",
    )
    db.session.commit()
    flash("Follow-up recorded.", "success")
    return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))


@recruitment_bp.route("/candidates/<int:candidate_id>/delete", methods=["POST"])
@head_hr_required
def delete_candidate(candidate_id: int):
    candidate = Candidate.query.get_or_404(candidate_id)
    if candidate.converted_employee:
        flash("Cannot delete a candidate already converted into an employee.", "danger")
        return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))

    code = candidate.candidate_code
    db.session.delete(candidate)
    log_audit("CANDIDATE_DELETED", "Recruitment", record_id=candidate_id, details=f"Deleted {code}")
    db.session.commit()
    flash(f"Candidate {code} deleted.", "info")
    return redirect(url_for("recruitment.candidate_list"))


@recruitment_bp.route("/pipeline")
@hr_required
def pipeline():
    stages = Candidate.STATUSES
    grouped = {stage: [] for stage in stages}
    candidates = Candidate.query.order_by(Candidate.updated_at.desc()).all()
    for c in candidates:
        grouped.setdefault(c.status, []).append(c)

    allowed_targets = [
        s
        for s in Candidate.STATUSES
        if current_user.is_head_hr or s not in Candidate.HEAD_HR_ONLY_STATUSES
    ]
    return render_template(
        "recruitment/pipeline.html",
        stages=stages,
        grouped=grouped,
        allowed_targets=allowed_targets,
    )


@recruitment_bp.route("/candidates/import", methods=["GET", "POST"])
@hr_required
def import_candidates():
    summary = None
    if request.method == "POST":
        excel_file = request.files.get("excel_file")
        if not excel_file or not excel_file.filename:
            flash("Please choose an Excel (.xlsx) file.", "warning")
        else:
            summary = import_candidates_from_excel(excel_file, current_user)
            if summary["imported"] > 0:
                flash(f"Successfully imported {summary['imported']} candidate(s).", "success")
            elif summary["errors"]:
                flash("Import validation failed. Review the error summary below.", "danger")
    return render_template("recruitment/import_candidates.html", summary=summary)


@recruitment_bp.route("/candidates/template")
@hr_required
def candidate_template():
    buf = generate_candidate_template_excel()
    return send_file(
        buf,
        as_attachment=True,
        download_name="yula_candidates_template.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@recruitment_bp.route("/candidates/export")
@hr_required
def export_candidates():
    candidates = Candidate.query.order_by(Candidate.created_at.desc()).all()
    buf = export_candidates_excel(candidates)
    log_audit("CANDIDATES_EXPORTED", "Recruitment", details=f"Exported {len(candidates)} candidates")
    db.session.commit()
    return send_file(
        buf,
        as_attachment=True,
        download_name="yula_candidates_export.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


# ---------------- JOB OPENINGS ----------------


def _can_manage_jobs() -> bool:
    if current_user.is_head_hr:
        return True
    if current_user.is_executive_hr:
        return SystemSetting.get_value("exec_hr_can_create_jobs", "true") == "true"
    return False


@recruitment_bp.route("/jobs")
@hr_required
def job_list():
    status_filter = request.args.get("status", "").strip()
    query = JobOpening.query
    if status_filter:
        query = query.filter_by(status=status_filter)
    jobs = query.order_by(JobOpening.created_at.desc()).all()
    return render_template(
        "recruitment/jobs_list.html",
        jobs=jobs,
        status_filter=status_filter,
        can_manage_jobs=_can_manage_jobs(),
    )


@recruitment_bp.route("/jobs/new", methods=["GET", "POST"])
@hr_required
def job_create():
    if not _can_manage_jobs():
        abort(403)
    form = JobOpeningForm()
    form.department_id.choices = [
        (d.id, d.name) for d in Department.query.filter_by(is_active=True).order_by(Department.name).all()
    ]
    if form.validate_on_submit():
        job_code = generate_sequential_code(JobOpening, "job_code", "YULA-JOB-")
        job = JobOpening(
            job_code=job_code,
            title=form.title.data.strip(),
            department_id=form.department_id.data,
            vacancies=form.vacancies.data,
            required_qualification=form.required_qualification.data,
            required_experience=form.required_experience.data,
            required_skills=form.required_skills.data,
            description=form.description.data,
            salary_min=form.salary_min.data,
            salary_max=form.salary_max.data,
            location=form.location.data,
            employment_type=form.employment_type.data,
            opening_date=form.opening_date.data,
            closing_date=form.closing_date.data,
            status=JobOpening.STATUS_OPEN,
            created_by_id=current_user.id,
        )
        db.session.add(job)
        db.session.flush()
        log_audit("JOB_CREATED", "Jobs", record_id=job.id, details=f"Created vacancy {job.job_code}: {job.title}")
        db.session.commit()
        flash(f"Job opening {job.job_code} created.", "success")
        return redirect(url_for("recruitment.job_detail", job_id=job.id))
    return render_template("recruitment/job_form.html", form=form, title="Create Job Opening")


@recruitment_bp.route("/jobs/<int:job_id>")
@hr_required
def job_detail(job_id: int):
    job = JobOpening.query.get_or_404(job_id)
    applicants = job.candidates.order_by(Candidate.created_at.desc()).all()
    shortlisted = [c for c in applicants if c.status == Candidate.STATUS_SHORTLISTED]
    selected = [c for c in applicants if c.status == Candidate.STATUS_SELECTED]
    return render_template(
        "recruitment/job_detail.html",
        job=job,
        applicants=applicants,
        shortlisted=shortlisted,
        selected=selected,
        can_manage_jobs=_can_manage_jobs(),
    )


@recruitment_bp.route("/jobs/<int:job_id>/edit", methods=["GET", "POST"])
@hr_required
def job_edit(job_id: int):
    if not _can_manage_jobs():
        abort(403)
    job = JobOpening.query.get_or_404(job_id)
    form = JobOpeningForm(obj=job)
    form.department_id.choices = [
        (d.id, d.name) for d in Department.query.filter_by(is_active=True).order_by(Department.name).all()
    ]
    if form.validate_on_submit():
        form.populate_obj(job)
        log_audit("JOB_UPDATED", "Jobs", record_id=job.id, details=f"Updated {job.job_code}")
        db.session.commit()
        flash("Job opening updated.", "success")
        return redirect(url_for("recruitment.job_detail", job_id=job.id))
    return render_template("recruitment/job_form.html", form=form, title=f"Edit {job.job_code}", job=job)


@recruitment_bp.route("/jobs/<int:job_id>/status", methods=["POST"])
@hr_required
def job_change_status(job_id: int):
    if not _can_manage_jobs():
        abort(403)
    job = JobOpening.query.get_or_404(job_id)
    new_status = request.form.get("status", "").strip()
    if new_status in JobOpening.STATUSES:
        job.status = new_status
        log_audit("JOB_STATUS_CHANGED", "Jobs", record_id=job.id, details=f"{job.job_code} -> {new_status}")
        db.session.commit()
        flash(f"Job {job.job_code} marked as {new_status}.", "success")
    return redirect(url_for("recruitment.job_detail", job_id=job.id))


# ---------------- INTERVIEWS & APPROVALS ----------------


@recruitment_bp.route("/interviews")
@hr_required
def interview_list():
    today = date.today()
    upcoming = (
        Interview.query.filter(
            Interview.interview_date >= today,
            Interview.status.in_([Interview.STATUS_SCHEDULED, Interview.STATUS_RESCHEDULED]),
        )
        .order_by(Interview.interview_date.asc(), Interview.interview_time.asc())
        .all()
    )
    past = (
        Interview.query.filter(
            (Interview.interview_date < today)
            | (Interview.status.in_([Interview.STATUS_COMPLETED, Interview.STATUS_CANCELLED, Interview.STATUS_NO_SHOW]))
        )
        .order_by(Interview.interview_date.desc(), Interview.interview_time.desc())
        .limit(50)
        .all()
    )
    return render_template("recruitment/interviews_list.html", upcoming=upcoming, past=past)


@recruitment_bp.route("/interviews/schedule", methods=["GET", "POST"])
@hr_required
def interview_schedule():
    form = InterviewForm()
    candidates = Candidate.query.order_by(Candidate.full_name).all()
    form.candidate_id.choices = [(c.id, f"{c.candidate_code} - {c.full_name} ({c.applied_position})") for c in candidates]
    jobs = JobOpening.query.order_by(JobOpening.title).all()
    form.job_opening_id.choices = [(0, "-- Same as Candidate --")] + [(j.id, f"{j.job_code} - {j.title}") for j in jobs]

    if request.method == "GET":
        cid = request.args.get("candidate_id", type=int)
        if cid:
            form.candidate_id.data = cid
            cand = db.session.get(Candidate, cid)
            if cand and cand.job_opening_id:
                form.job_opening_id.data = cand.job_opening_id
        form.interviewers.data = "Executive HR & Head HR"

    if form.validate_on_submit():
        candidate = Candidate.query.get_or_404(form.candidate_id.data)
        job_id_val = form.job_opening_id.data if form.job_opening_id.data else candidate.job_opening_id
        if job_id_val == 0:
            job_id_val = None

        code = generate_sequential_code(Interview, "interview_code", "YULA-INT-")
        interview = Interview(
            interview_code=code,
            candidate_id=candidate.id,
            job_opening_id=job_id_val,
            interview_date=form.interview_date.data,
            interview_time=form.interview_time.data,
            mode=form.mode.data,
            location=form.location.data,
            meeting_link=form.meeting_link.data,
            interviewers=form.interviewers.data.strip(),
            notes=form.notes.data,
            status=Interview.STATUS_SCHEDULED,
            scheduled_by_id=current_user.id,
        )
        db.session.add(interview)
        db.session.flush()

        if candidate.status not in {Candidate.STATUS_SELECTED, Candidate.STATUS_REJECTED}:
            change_candidate_status(
                candidate,
                Candidate.STATUS_INTERVIEW_SCHEDULED,
                current_user,
                remarks=f"Interview {code} scheduled for {form.interview_date.data}",
            )

        log_audit(
            "INTERVIEW_SCHEDULED",
            "Interviews",
            record_id=interview.id,
            details=f"Scheduled {code} for {candidate.full_name} on {form.interview_date.data}",
        )
        notify_roles(
            [Role.HEAD_HR, Role.EXECUTIVE_HR],
            f"Interview Scheduled: {candidate.full_name}",
            f"{code} on {form.interview_date.data.strftime('%d %b %Y')} at {form.interview_time.data.strftime('%H:%M')} ({form.mode}).",
            category="Recruitment",
            link_url=f"/recruitment/interviews/{interview.id}",
            exclude_user_id=current_user.id,
        )
        db.session.commit()
        flash(f"Interview {code} scheduled successfully.", "success")
        return redirect(url_for("recruitment.interview_detail", interview_id=interview.id))

    return render_template("recruitment/interview_form.html", form=form, title="Schedule Interview")


@recruitment_bp.route("/interviews/<int:interview_id>", methods=["GET", "POST"])
@hr_required
def interview_detail(interview_id: int):
    interview = Interview.query.get_or_404(interview_id)
    feedback_form = InterviewFeedbackForm()

    if feedback_form.validate_on_submit():
        fb = InterviewFeedback(
            interview_id=interview.id,
            reviewer_id=current_user.id,
            technical_knowledge=feedback_form.technical_knowledge.data,
            communication_skills=feedback_form.communication_skills.data,
            relevant_experience=feedback_form.relevant_experience.data,
            problem_solving=feedback_form.problem_solving.data,
            overall_rating=feedback_form.overall_rating.data,
            recommendation=feedback_form.recommendation.data,
            strengths=feedback_form.strengths.data,
            weaknesses=feedback_form.weaknesses.data,
            remarks=feedback_form.remarks.data.strip(),
        )
        db.session.add(fb)
        if interview.status in {Interview.STATUS_SCHEDULED, Interview.STATUS_RESCHEDULED}:
            interview.status = Interview.STATUS_COMPLETED
            interview.outcome = feedback_form.recommendation.data
            if interview.candidate.status == Candidate.STATUS_INTERVIEW_SCHEDULED:
                change_candidate_status(
                    interview.candidate,
                    Candidate.STATUS_INTERVIEW_COMPLETED,
                    current_user,
                    remarks=f"Interview {interview.interview_code} completed.",
                )

        log_audit(
            "INTERVIEW_FEEDBACK_SUBMITTED",
            "Interviews",
            record_id=interview.id,
            details=f"{current_user.full_name} rated {interview.candidate.full_name}: {fb.overall_rating}/5",
        )
        notify_roles(
            [Role.HEAD_HR, Role.EXECUTIVE_HR],
            f"Interview Feedback: {interview.candidate.full_name}",
            f"{current_user.full_name} submitted feedback ({fb.overall_rating}/5) for {interview.interview_code}.",
            category="Recruitment",
            link_url=f"/recruitment/interviews/{interview.id}",
            exclude_user_id=current_user.id,
        )
        db.session.commit()
        flash("Interview feedback recorded.", "success")
        return redirect(url_for("recruitment.interview_detail", interview_id=interview.id))

    feedbacks = interview.feedbacks.order_by(InterviewFeedback.submitted_at.desc()).all()
    return render_template(
        "recruitment/interview_detail.html",
        interview=interview,
        feedbacks=feedbacks,
        feedback_form=feedback_form,
    )


@recruitment_bp.route("/interviews/<int:interview_id>/reschedule", methods=["POST"])
@hr_required
def interview_reschedule(interview_id: int):
    interview = Interview.query.get_or_404(interview_id)
    new_date_str = request.form.get("interview_date", "").strip()
    new_time_str = request.form.get("interview_time", "").strip()
    notes = request.form.get("notes", "").strip()

    try:
        interview.interview_date = date.fromisoformat(new_date_str)
        interview.interview_time = datetime.strptime(new_time_str, "%H:%M").time()
    except ValueError:
        flash("Invalid date or time for rescheduling.", "danger")
        return redirect(url_for("recruitment.interview_detail", interview_id=interview.id))

    interview.status = Interview.STATUS_RESCHEDULED
    if notes:
        interview.notes = notes
    log_audit(
        "INTERVIEW_RESCHEDULED",
        "Interviews",
        record_id=interview.id,
        details=f"Rescheduled {interview.interview_code} to {interview.interview_date} {interview.interview_time}",
    )
    notify_roles(
        [Role.HEAD_HR, Role.EXECUTIVE_HR],
        f"Interview Rescheduled: {interview.candidate.full_name}",
        f"{interview.interview_code} moved to {interview.interview_date.strftime('%d %b %Y')} {interview.interview_time.strftime('%H:%M')}.",
        category="Recruitment",
        link_url=f"/recruitment/interviews/{interview.id}",
        exclude_user_id=current_user.id,
    )
    db.session.commit()
    flash("Interview rescheduled.", "success")
    return redirect(url_for("recruitment.interview_detail", interview_id=interview.id))


@recruitment_bp.route("/interviews/<int:interview_id>/cancel", methods=["POST"])
@hr_required
def interview_cancel(interview_id: int):
    interview = Interview.query.get_or_404(interview_id)
    new_status = request.form.get("status", Interview.STATUS_CANCELLED)
    if new_status not in {Interview.STATUS_CANCELLED, Interview.STATUS_NO_SHOW, Interview.STATUS_COMPLETED}:
        new_status = Interview.STATUS_CANCELLED
    interview.status = new_status
    log_audit(
        "INTERVIEW_STATUS_UPDATED",
        "Interviews",
        record_id=interview.id,
        details=f"{interview.interview_code} marked as {new_status}",
    )
    db.session.commit()
    flash(f"Interview marked as {new_status}.", "info")
    return redirect(url_for("recruitment.interview_detail", interview_id=interview.id))


@recruitment_bp.route("/candidates/<int:candidate_id>/submit-approval", methods=["POST"])
@hr_required
def submit_for_approval(candidate_id: int):
    candidate = Candidate.query.get_or_404(candidate_id)
    remarks = request.form.get("submission_remarks", "").strip()
    interview_id = request.form.get("interview_id", type=int)

    approval = RecruitmentApproval(
        candidate_id=candidate.id,
        interview_id=interview_id,
        submitted_by_id=current_user.id,
        submission_remarks=remarks or "Submitted for Head HR final recruitment decision.",
        decision=RecruitmentApproval.DECISION_PENDING,
    )
    db.session.add(approval)
    change_candidate_status(
        candidate,
        Candidate.STATUS_AWAITING_APPROVAL,
        current_user,
        remarks=remarks or "Submitted for Head HR approval",
    )
    db.session.commit()
    flash("Candidate submitted for Head HR final approval.", "success")
    return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))


@recruitment_bp.route("/candidates/<int:candidate_id>/final-decision", methods=["POST"])
@head_hr_required
def final_decision(candidate_id: int):
    candidate = Candidate.query.get_or_404(candidate_id)
    decision = request.form.get("decision", "").strip()
    remarks = request.form.get("decision_remarks", "").strip()

    if not remarks:
        flash("Remarks are mandatory for final recruitment decisions.", "danger")
        return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))

    if decision not in {
        RecruitmentApproval.DECISION_APPROVED,
        RecruitmentApproval.DECISION_REJECTED,
        RecruitmentApproval.DECISION_ON_HOLD,
        RecruitmentApproval.DECISION_REINTERVIEW,
    }:
        flash("Invalid decision selected.", "danger")
        return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))

    approval = (
        RecruitmentApproval.query.filter_by(
            candidate_id=candidate.id, decision=RecruitmentApproval.DECISION_PENDING
        )
        .order_by(RecruitmentApproval.submitted_at.desc())
        .first()
    )
    if not approval:
        approval = RecruitmentApproval(
            candidate_id=candidate.id,
            submitted_by_id=current_user.id,
            submission_remarks="Direct Head HR decision",
        )
        db.session.add(approval)

    approval.decision = decision
    approval.decided_by_id = current_user.id
    approval.decided_at = datetime.now(timezone.utc)
    approval.decision_remarks = remarks

    status_map = {
        RecruitmentApproval.DECISION_APPROVED: Candidate.STATUS_SELECTED,
        RecruitmentApproval.DECISION_REJECTED: Candidate.STATUS_REJECTED,
        RecruitmentApproval.DECISION_ON_HOLD: Candidate.STATUS_ON_HOLD,
        RecruitmentApproval.DECISION_REINTERVIEW: Candidate.STATUS_SHORTLISTED,
    }
    change_candidate_status(candidate, status_map[decision], current_user, remarks=remarks)

    audit_action = (
        "FINAL_SELECTION_APPROVED"
        if decision == RecruitmentApproval.DECISION_APPROVED
        else "FINAL_SELECTION_DECISION"
    )
    log_audit(
        audit_action,
        "Recruitment",
        record_id=candidate.id,
        details=f"Head HR decision for {candidate.candidate_code}: {decision}. Remarks: {remarks}",
    )
    db.session.commit()
    flash(f"Final decision recorded: {decision}.", "success")
    return redirect(url_for("recruitment.candidate_detail", candidate_id=candidate.id))
