import calendar
from collections import defaultdict
from datetime import date, datetime
from flask import render_template
from flask_login import current_user, login_required
from sqlalchemy import func
from app.dashboard import dashboard_bp
from app.extensions import db
from app.models.audit import AuditLog
from app.models.candidate import Candidate, CandidateFollowup
from app.models.employee import Department, Employee
from app.models.interview import Interview, RecruitmentApproval
from app.models.job import JobOpening
from app.models.leave import LeaveBalance, LeaveRequest
from app.models.notification import Notification
from app.models.payroll import Payroll, Payslip, SalaryStructure


def _last_n_months(n: int = 6) -> list[tuple[int, int, str]]:
    today = date.today()
    months = []
    year, month = today.year, today.month
    for _ in range(n):
        months.append((year, month, f"{calendar.month_abbr[month]} {year}"))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return list(reversed(months))


@dashboard_bp.route("/")
@login_required
def index():
    today = date.today()

    if current_user.is_head_hr:
        total_employees = Employee.query.count()
        active_employees = Employee.query.filter_by(employment_status=Employee.STATUS_ACTIVE).count()
        active_jobs = JobOpening.query.filter_by(status=JobOpening.STATUS_OPEN).count()
        total_candidates = Candidate.query.count()
        shortlisted_candidates = Candidate.query.filter_by(
            status=Candidate.STATUS_SHORTLISTED
        ).count()
        upcoming_interviews_q = Interview.query.filter(
            Interview.interview_date >= today,
            Interview.status.in_([Interview.STATUS_SCHEDULED, Interview.STATUS_RESCHEDULED]),
        ).order_by(Interview.interview_date.asc(), Interview.interview_time.asc())
        upcoming_interviews_count = upcoming_interviews_q.count()

        pending_approvals_q = RecruitmentApproval.query.filter_by(
            decision=RecruitmentApproval.DECISION_PENDING
        ).order_by(RecruitmentApproval.submitted_at.desc())
        pending_recruitment_approvals = pending_approvals_q.count()

        latest_approved_payroll = (
            Payroll.query.filter(
                Payroll.status.in_([Payroll.STATUS_APPROVED, Payroll.STATUS_PAID])
            )
            .order_by(Payroll.year.desc(), Payroll.month.desc())
            .first()
        )
        monthly_payroll_expenditure = (
            float(latest_approved_payroll.total_net) if latest_approved_payroll else 0.0
        )

        pending_payroll_q = Payroll.query.filter_by(status=Payroll.STATUS_SUBMITTED).order_by(
            Payroll.year.desc(), Payroll.month.desc()
        )
        pending_payroll_count = pending_payroll_q.count()

        # Chart 1: Monthly Recruitment Trends (last 6 months)
        months_window = _last_n_months(6)
        cand_by_month = defaultdict(int)
        for c in Candidate.query.with_entities(Candidate.registration_date).all():
            if c.registration_date:
                cand_by_month[(c.registration_date.year, c.registration_date.month)] += 1
        recruitment_trend_labels = [m[2] for m in months_window]
        recruitment_trend_data = [cand_by_month[(m[0], m[1])] for m in months_window]

        # Chart 2: Candidate Status Distribution
        status_rows = (
            db.session.query(Candidate.status, func.count(Candidate.id))
            .group_by(Candidate.status)
            .all()
        )
        status_labels = [r[0] for r in status_rows]
        status_counts = [r[1] for r in status_rows]

        # Chart 3: Department-wise Employee Distribution
        dept_rows = (
            db.session.query(Department.name, func.count(Employee.id))
            .outerjoin(Employee, Employee.department_id == Department.id)
            .group_by(Department.id, Department.name)
            .order_by(Department.name)
            .all()
        )
        dept_labels = [r[0] for r in dept_rows]
        dept_counts = [r[1] for r in dept_rows]

        # Chart 4: Recruitment Source Distribution
        src_rows = (
            db.session.query(Candidate.recruitment_source, func.count(Candidate.id))
            .group_by(Candidate.recruitment_source)
            .all()
        )
        source_labels = [r[0] for r in src_rows]
        source_counts = [r[1] for r in src_rows]

        # Chart 5: Monthly Payroll Expenditure (last 6 payroll periods)
        payroll_rows = (
            Payroll.query.filter(
                Payroll.status.in_([Payroll.STATUS_APPROVED, Payroll.STATUS_PAID, Payroll.STATUS_SUBMITTED])
            )
            .order_by(Payroll.year.asc(), Payroll.month.asc())
            .limit(6)
            .all()
        )
        payroll_labels = [p.period_label for p in payroll_rows]
        payroll_net_data = [float(p.total_net or 0) for p in payroll_rows]

        # Chart 6: Employee Joining Trends (last 6 months)
        join_by_month = defaultdict(int)
        for e in Employee.query.with_entities(Employee.date_of_joining).all():
            if e.date_of_joining:
                join_by_month[(e.date_of_joining.year, e.date_of_joining.month)] += 1
        joining_labels = [m[2] for m in months_window]
        joining_data = [join_by_month[(m[0], m[1])] for m in months_window]

        recent_candidates = Candidate.query.order_by(Candidate.created_at.desc()).limit(6).all()
        upcoming_interviews = upcoming_interviews_q.limit(6).all()
        pending_approvals = pending_approvals_q.limit(6).all()
        pending_payrolls = pending_payroll_q.limit(5).all()
        recent_activities = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(8).all()

        return render_template(
            "dashboard/head_hr.html",
            kpis={
                "total_employees": total_employees,
                "active_employees": active_employees,
                "active_jobs": active_jobs,
                "total_candidates": total_candidates,
                "shortlisted_candidates": shortlisted_candidates,
                "upcoming_interviews": upcoming_interviews_count,
                "pending_recruitment_approvals": pending_recruitment_approvals,
                "monthly_payroll_expenditure": monthly_payroll_expenditure,
                "pending_payroll_approvals": pending_payroll_count,
            },
            charts={
                "recruitment_trend": {"labels": recruitment_trend_labels, "data": recruitment_trend_data},
                "status_dist": {"labels": status_labels, "data": status_counts},
                "dept_dist": {"labels": dept_labels, "data": dept_counts},
                "source_dist": {"labels": source_labels, "data": source_counts},
                "payroll_trend": {"labels": payroll_labels, "data": payroll_net_data},
                "joining_trend": {"labels": joining_labels, "data": joining_data},
            },
            recent_candidates=recent_candidates,
            upcoming_interviews=upcoming_interviews,
            pending_approvals=pending_approvals,
            pending_payrolls=pending_payrolls,
            recent_activities=recent_activities,
        )

    if current_user.is_executive_hr:
        total_candidates = Candidate.query.count()
        new_candidates = Candidate.query.filter_by(status=Candidate.STATUS_NEW).count()
        contacted_candidates = Candidate.query.filter_by(status=Candidate.STATUS_CONTACTED).count()
        interested_candidates = Candidate.query.filter_by(status=Candidate.STATUS_INTERESTED).count()
        shortlisted_candidates = Candidate.query.filter_by(status=Candidate.STATUS_SHORTLISTED).count()
        awaiting_approval = Candidate.query.filter_by(
            status=Candidate.STATUS_AWAITING_APPROVAL
        ).count()
        active_vacancies = JobOpening.query.filter_by(status=JobOpening.STATUS_OPEN).count()

        upcoming_interviews_q = Interview.query.filter(
            Interview.interview_date >= today,
            Interview.status.in_([Interview.STATUS_SCHEDULED, Interview.STATUS_RESCHEDULED]),
        ).order_by(Interview.interview_date.asc(), Interview.interview_time.asc())
        upcoming_interviews_count = upcoming_interviews_q.count()

        latest_payroll = Payroll.query.order_by(Payroll.year.desc(), Payroll.month.desc()).first()
        payroll_draft_status = (
            f"{latest_payroll.period_label}: {latest_payroll.status}"
            if latest_payroll
            else "No Payroll Created"
        )

        recent_candidates = Candidate.query.order_by(Candidate.created_at.desc()).limit(6).all()
        upcoming_interviews = upcoming_interviews_q.limit(6).all()
        pending_followups = (
            CandidateFollowup.query.filter(
                CandidateFollowup.next_followup_date.isnot(None),
                CandidateFollowup.next_followup_date <= today,
                CandidateFollowup.status != "Completed",
            )
            .order_by(CandidateFollowup.next_followup_date.asc())
            .limit(8)
            .all()
        )
        # Also include upcoming/open follow-ups if none overdue
        if not pending_followups:
            pending_followups = (
                CandidateFollowup.query.filter(CandidateFollowup.next_followup_date >= today)
                .order_by(CandidateFollowup.next_followup_date.asc())
                .limit(6)
                .all()
            )
        recent_activities = (
            AuditLog.query.filter(AuditLog.module.in_(["Recruitment", "Interviews", "Jobs"]))
            .order_by(AuditLog.created_at.desc())
            .limit(8)
            .all()
        )

        return render_template(
            "dashboard/executive_hr.html",
            kpis={
                "total_candidates": total_candidates,
                "new_candidates": new_candidates,
                "contacted_candidates": contacted_candidates,
                "interested_candidates": interested_candidates,
                "shortlisted_candidates": shortlisted_candidates,
                "upcoming_interviews": upcoming_interviews_count,
                "awaiting_approval": awaiting_approval,
                "active_vacancies": active_vacancies,
                "payroll_draft_status": payroll_draft_status,
            },
            recent_candidates=recent_candidates,
            upcoming_interviews=upcoming_interviews,
            pending_followups=pending_followups,
            recent_activities=recent_activities,
            today=today,
        )

    # Employee Dashboard (strictly scoped to current_user.employee)
    employee = current_user.employee
    latest_payslip = None
    salary_structure = None
    leave_balances = []
    recent_leaves = []

    if employee:
        latest_payslip = (
            Payslip.query.filter_by(employee_id=employee.id)
            .order_by(Payslip.year.desc(), Payslip.month.desc())
            .first()
        )
        salary_structure = (
            SalaryStructure.query.filter_by(employee_id=employee.id, is_active=True)
            .order_by(SalaryStructure.effective_from.desc())
            .first()
        )
        leave_balances = LeaveBalance.query.filter_by(
            employee_id=employee.id, year=today.year
        ).all()
        recent_leaves = (
            LeaveRequest.query.filter_by(employee_id=employee.id)
            .order_by(LeaveRequest.created_at.desc())
            .limit(5)
            .all()
        )

    recent_notifications = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(6)
        .all()
    )

    return render_template(
        "dashboard/employee.html",
        employee=employee,
        latest_payslip=latest_payslip,
        salary_structure=salary_structure,
        leave_balances=leave_balances,
        recent_leaves=recent_leaves,
        recent_notifications=recent_notifications,
    )
