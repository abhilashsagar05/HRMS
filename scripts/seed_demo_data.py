"""Repeatable, idempotent demo data seeder for YULA HRMS (YULA CONSTRUCTIONS)."""
import calendar
import os
import sys
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app import create_app
from app.extensions import db
from app.models.attendance import Attendance
from app.models.candidate import Candidate, CandidateFollowup, CandidateStatusHistory
from app.models.employee import Department, Employee, EmployeeHistory
from app.models.interview import Interview, InterviewFeedback, RecruitmentApproval
from app.models.job import JobOpening
from app.models.leave import LeaveBalance, LeaveRequest, LeaveType
from app.models.notification import Notification
from app.models.payroll import (
    Payroll,
    PayrollItem,
    Payslip,
    SalaryComponent,
    SalaryStructure,
)
from app.models.settings import SystemSetting
from app.models.user import Role, User
from app.payroll.services import (
    calculate_payroll_item_amounts,
    generate_payslip_pdf,
    recompute_payroll_totals,
)
from app.utils.audit_service import log_audit


FICTIONAL_EMPLOYEES = [
    ("Arvind Deshmukh", "MGT", "Head HR", "Full-Time", 75000, True, False),
    ("Sneha Kulkarni", "HR", "HR Executive", "Full-Time", 36000, True, False),
    ("Rajeshwar Shinde", "MGT", "Project Manager", "Full-Time", 82000, True, False),
    ("Prakash Sawant", "CON", "Project Manager", "Full-Time", 78000, True, False),
    ("Mahesh Gaikwad", "ENG", "Senior Civil Engineer", "Full-Time", 56000, True, False),
    ("Nitin Pawar", "ENG", "Civil Engineer", "Full-Time", 44000, True, False),
    ("Sandeep Jadhav", "ENG", "Civil Engineer", "Full-Time", 42000, True, False),
    ("Kiran More", "ENG", "Electrical Engineer", "Full-Time", 45000, True, False),
    ("Rohan Patil", "CON", "Site Engineer", "Full-Time", 34000, True, False),
    ("Vikram Joshi", "CON", "Site Engineer", "Full-Time", 33000, True, False),
    ("Amol Chavan", "CON", "Site Engineer", "Full-Time", 31000, True, False),
    ("Ganesh Bhosale", "CON", "Site Supervisor", "Site Staff", 24000, True, True),
    ("DineshMane", "CON", "Site Supervisor", "Site Staff", 23500, True, True),
    ("Sunil Kamble", "CON", "Site Supervisor", "Site Staff", 22000, True, True),
    ("Ramesh Salunkhe", "CON", "Safety Officer", "Full-Time", 32000, True, False),
    ("Yogesh Thorat", "CON", "Safety Officer", "Full-Time", 30000, True, False),
    ("Priya Gokhale", "FIN", "Senior Accountant", "Full-Time", 48000, True, False),
    ("Pallavi Joshi", "FIN", "Accountant", "Full-Time", 32000, True, False),
    ("Aniket Kulkarni", "FIN", "Accounts Assistant", "Full-Time", 21000, True, True),
    ("Tushar Deshpande", "ENG", "Quantity Surveyor", "Full-Time", 41000, True, False),
    ("Vaishali Kale", "ADM", "Office Administrator", "Full-Time", 28000, True, False),
    ("Sagar Kadam", "ADM", "Store Keeper", "Site Staff", 19500, True, True),
    ("Milind Gokhale", "CON", "Site Supervisor", "Site Staff", 23000, True, True),
    ("Omkar Phadke", "ENG", "Civil Engineer", "Full-Time", 39000, True, False),
    ("Harshad Sathe", "ENG", "Electrical Engineer", "Full-Time", 40000, True, False),
    ("Deepak Rane", "CON", "Site Engineer", "Full-Time", 32000, True, False),
    ("Shubham Wagh", "CON", "Site Engineer", "Probation", 26000, False, True),
    ("Komal Nimbalkar", "HR", "HR Coordinator", "Full-Time", 27000, True, False),
    ("Ashish Patwardhan", "FIN", "Billing Engineer", "Full-Time", 38000, True, False),
    ("Swapnil Naik", "CON", "Store Keeper", "Site Staff", 18500, True, True),
    ("Chetan Suryawanshi", "ADM", "Logistics Coordinator", "Full-Time", 25000, True, False),
    ("Manoj Bhor", "CON", "Foreman", "Site Staff", 20500, True, True),
    ("Vinod Ingale", "CON", "Foreman", "Site Staff", 19800, True, True),
    ("Rituja Marathe", "ENG", "CAD Draftsman", "Full-Time", 29000, True, False),
    ("Akshay Karve", "MGT", "Operations Coordinator", "Contract", 35000, False, False),
]

FICTIONAL_CANDIDATES = [
    ("Siddharth Mane", "9811001001", "siddharth.mane@example.com", "B.E. Civil", 5.5, "Civil Engineer", "LinkedIn", 48000, Candidate.STATUS_NEW),
    ("Pooja Bhave", "9811001002", "pooja.bhave@example.com", "B.Tech Civil", 3.0, "Site Engineer", "Naukri", 34000, Candidate.STATUS_CONTACTED),
    ("Abhijit Kumbhar", "9811001003", "abhijit.kumbhar@example.com", "Diploma Civil", 4.0, "Site Supervisor", "WhatsApp", 25000, Candidate.STATUS_INTERESTED),
    ("Neha Ranade", "9811001004", "neha.ranade@example.com", "M.Com", 4.5, "Accountant", "Indeed", 35000, Candidate.STATUS_SHORTLISTED),
    ("Kunal Bendre", "9811001005", "kunal.bendre@example.com", "B.E. Electrical", 3.5, "Electrical Engineer", "LinkedIn", 42000, Candidate.STATUS_INTERVIEW_SCHEDULED),
    ("Prashant Shelar", "9811001006", "prashant.shelar@example.com", "ADIS Safety", 6.0, "Safety Officer", "Naukri", 36000, Candidate.STATUS_AWAITING_APPROVAL),
    ("Tejaswini Gadgil", "9811001007", "tejaswini.gadgil@example.com", "MBA HR", 2.5, "HR Executive", "Employee Referral", 32000, Candidate.STATUS_AWAITING_APPROVAL),
    ("Nikhil Chincholkar", "9811001008", "nikhil.c@example.com", "M.Tech Structural", 9.0, "Project Manager", "LinkedIn", 78000, Candidate.STATUS_SELECTED),
    ("Rutuja Oak", "9811001009", "rutuja.oak@example.com", "B.E. Civil", 2.0, "Site Engineer", "Facebook", 29000, Candidate.STATUS_REJECTED),
    ("Sameer Lokhande", "9811001010", "sameer.l@example.com", "Diploma Civil", 3.0, "Site Supervisor", "Direct Application", 24000, Candidate.STATUS_ON_HOLD),
    ("Varun Kulkarni", "9811001011", "varun.k@example.com", "B.E. Civil", 4.0, "Civil Engineer", "Naukri", 44000, Candidate.STATUS_INTERVIEW_COMPLETED),
    ("Manasi Chitale", "9811001012", "manasi.c@example.com", "B.Com", 2.0, "Accountant", "Indeed", 26000, Candidate.STATUS_NOT_INTERESTED),
    ("Saurabh Dixit", "9811001013", "saurabh.d@example.com", "B.E. Civil", 6.5, "Civil Engineer", "LinkedIn", 52000, Candidate.STATUS_SHORTLISTED),
    ("Gauri Patankar", "9811001014", "gauri.p@example.com", "MBA HR", 3.0, "HR Executive", "Instagram", 33000, Candidate.STATUS_CONTACTED),
    ("Omprakash Zade", "9811001015", "omprakash.z@example.com", "Diploma Electrical", 5.0, "Electrical Engineer", "Other Job Portals", 38000, Candidate.STATUS_INTERVIEW_SCHEDULED),
    ("Pankaj Tawde", "9811001016", "pankaj.t@example.com", "B.Sc Safety", 4.0, "Safety Officer", "WhatsApp", 31000, Candidate.STATUS_NEW),
    ("Anjali Phansalkar", "9811001017", "anjali.p@example.com", "B.E. Civil", 7.0, "Project Manager", "LinkedIn", 72000, Candidate.STATUS_INTERESTED),
    ("Hemant Kulkarni", "9811001018", "hemant.k@example.com", "Diploma Civil", 6.0, "Site Supervisor", "Employee Referral", 27000, Candidate.STATUS_SHORTLISTED),
    ("Rohan Gokhale", "9811001019", "rohan.g@example.com", "B.Tech Civil", 1.5, "Site Engineer", "Direct Application", 25000, Candidate.STATUS_NEW),
    ("Sheetal Paranjape", "9811001020", "sheetal.p@example.com", "M.Com", 5.0, "Accountant", "Naukri", 36000, Candidate.STATUS_INTERVIEW_COMPLETED),
]


def seed():
    app = create_app()
    with app.app_context():
        db.create_all()

        # 1. Roles
        roles = {}
        for name, disp, desc in [
            (Role.HEAD_HR, "Head HR", "Highest-level HR & Payroll Administrator"),
            (Role.EXECUTIVE_HR, "Executive HR", "HR Operations & Recruitment Executive"),
            (Role.EMPLOYEE, "Employee", "Employee Self-Service Portal User"),
        ]:
            role = Role.query.filter_by(name=name).first()
            if not role:
                role = Role(name=name, display_name=disp, description=desc)
                db.session.add(role)
                db.session.flush()
            roles[name] = role

        # 2. System Settings defaults
        for k, (val, cat, desc) in SystemSetting.DEFAULTS.items():
            if not SystemSetting.query.filter_by(key=k).first():
                db.session.add(SystemSetting(key=k, value=val, category=cat, description=desc))

        # 3. Departments
        dept_defs = [
            ("Construction", "CON", "Site execution & civil works"),
            ("Engineering", "ENG", "Civil, electrical & structural engineering"),
            ("Finance", "FIN", "Accounts, billing & payroll finance"),
            ("Human Resources", "HR", "Recruitment & workforce management"),
            ("Administration", "ADM", "Office & site administration"),
            ("Management", "MGT", "Executive project & operations leadership"),
        ]
        depts = {}
        for name, code, desc in dept_defs:
            d = Department.query.filter_by(code=code).first()
            if not d:
                d = Department(name=name, code=code, description=desc)
                db.session.add(d)
                db.session.flush()
            depts[code] = d

        # 4. Leave Types & Salary Components
        leave_defs = [
            ("Casual Leave", "CL", Decimal("12.0"), True),
            ("Sick Leave", "SL", Decimal("8.0"), True),
            ("Earned Leave", "EL", Decimal("15.0"), True),
            ("Other Leave", "OL", Decimal("5.0"), True),
            ("Unpaid Leave", "LWP", Decimal("30.0"), False),
        ]
        leave_types = {}
        for name, code, quota, is_paid in leave_defs:
            lt = LeaveType.query.filter_by(code=code).first()
            if not lt:
                lt = LeaveType(name=name, code=code, default_annual_quota=quota, is_paid=is_paid)
                db.session.add(lt)
                db.session.flush()
            leave_types[code] = lt

        comp_defs = [
            ("Basic Salary", "BASIC", "Earning", "Fixed", 0, False),
            ("House Rent Allowance", "HRA", "Earning", "Percentage", 40, False),
            ("Conveyance Allowance", "CONV", "Earning", "Fixed", 1600, False),
            ("Special Allowance", "SPEC", "Earning", "Fixed", 0, False),
            ("Provident Fund", "PF", "Deduction", "Percentage", 12, True),
            ("Employee State Insurance", "ESI", "Deduction", "Percentage", 0.75, True),
            ("Professional Tax", "PT", "Deduction", "Fixed", 200, True),
        ]
        for name, code, ctype, calc, val, stat in comp_defs:
            if not SalaryComponent.query.filter_by(code=code).first():
                db.session.add(
                    SalaryComponent(
                        name=name,
                        code=code,
                        component_type=ctype,
                        calculation_type=calc,
                        default_value=val,
                        is_statutory=stat,
                    )
                )

        # 5. HR Accounts
        head_hr = User.query.filter_by(username="headhr").first()
        if not head_hr:
            head_hr = User(
                username="headhr",
                email="headhr@yulaconstructions.com",
                full_name="Arvind Deshmukh",
                role_id=roles[Role.HEAD_HR].id,
                is_active=True,
            )
            head_hr.set_password("HeadHR@2026")
            db.session.add(head_hr)

        exec_hr = User.query.filter_by(username="exechr").first()
        if not exec_hr:
            exec_hr = User(
                username="exechr",
                email="exechr@yulaconstructions.com",
                full_name="Sneha Kulkarni",
                role_id=roles[Role.EXECUTIVE_HR].id,
                is_active=True,
            )
            exec_hr.set_password("ExecHR@2026")
            db.session.add(exec_hr)
        db.session.flush()

        # 6. 35 Fictional Employees
        today = date.today()
        employees = []
        for idx, (raw_name, dcode, desig, etype, basic, pf_app, esi_app) in enumerate(
            FICTIONAL_EMPLOYEES, start=1
        ):
            name = "Dinesh Mane" if raw_name == "DineshMane" else raw_name
            emp_code = f"YULA-EMP-{idx:04d}"
            emp = Employee.query.filter_by(employee_code=emp_code).first()
            if not emp:
                email_slug = name.lower().replace(" ", ".")
                email = f"{email_slug}.{idx}@yulaconstructions.com"
                if idx == 1:
                    uid = head_hr.id
                elif idx == 2:
                    uid = exec_hr.id
                else:
                    uname = f"emp{idx:04d}"
                    u = User.query.filter_by(username=uname).first()
                    if not u:
                        u = User(
                            username=uname,
                            email=email,
                            full_name=name,
                            role_id=roles[Role.EMPLOYEE].id,
                            is_active=True,
                        )
                        u.set_password("Employee@2026")
                        db.session.add(u)
                        db.session.flush()
                    uid = u.id

                join_date = today - timedelta(days=90 + (idx * 25))
                emp = Employee(
                    employee_code=emp_code,
                    user_id=uid,
                    full_name=name,
                    email=email,
                    phone=f"98220{idx:05d}",
                    date_of_joining=join_date,
                    department_id=depts[dcode].id,
                    designation=desig,
                    employment_type=etype,
                    employment_status=Employee.STATUS_ACTIVE,
                    basic_salary=Decimal(str(basic)),
                    bank_name="State Bank of India" if idx % 2 == 0 else "HDFC Bank",
                    bank_account_number=f"30098765{idx:04d}",
                    ifsc_code="SBIN0001234" if idx % 2 == 0 else "HDFC0000412",
                    pan_number=f"ABCPY{1000+idx}F",
                    uan_number=f"10090011{idx:04d}" if pf_app else None,
                    esi_number=f"31001122{idx:04d}" if esi_app else None,
                )
                db.session.add(emp)
                db.session.flush()
                db.session.add(
                    EmployeeHistory(
                        employee_id=emp.id,
                        event_type="Joined",
                        description=f"Appointed as {desig} in {depts[dcode].name}",
                        effective_date=join_date,
                        recorded_by_id=head_hr.id,
                    )
                )

                b = Decimal(str(basic))
                db.session.add(
                    SalaryStructure(
                        employee_id=emp.id,
                        effective_from=join_date,
                        is_active=True,
                        basic_salary=b,
                        hra=(b * Decimal("0.40")).quantize(Decimal("0.01")),
                        conveyance_allowance=Decimal("1600.00"),
                        special_allowance=(b * Decimal("0.15")).quantize(Decimal("0.01")),
                        other_allowances=Decimal("0.00"),
                        overtime_hourly_rate=(b / Decimal("208")).quantize(Decimal("0.01")),
                        pf_applicable=pf_app,
                        esi_applicable=esi_app,
                        pt_applicable=(b >= Decimal("15000")),
                        created_by_id=head_hr.id,
                    )
                )
                for lt in leave_types.values():
                    db.session.add(
                        LeaveBalance(
                            employee_id=emp.id,
                            leave_type_id=lt.id,
                            year=today.year,
                            allocated=lt.default_annual_quota,
                            used=0,
                            pending=0,
                        )
                    )
            employees.append(emp)
        db.session.flush()

        # 7. 8 Job Openings
        job_defs = [
            ("Civil Engineer", "ENG", 2, "B.E. Civil", "3-6 Years", 40000, 58000, "Pune Commercial Site", JobOpening.STATUS_OPEN),
            ("Site Engineer", "CON", 3, "B.E. / Diploma Civil", "1-4 Years", 28000, 40000, "Pune / Pimpri Site", JobOpening.STATUS_OPEN),
            ("Site Supervisor", "CON", 2, "Diploma / ITI", "3-7 Years", 20000, 28000, "Hinjewadi Phase 2", JobOpening.STATUS_OPEN),
            ("Project Manager", "MGT", 1, "B.E. / M.Tech Civil", "8+ Years", 70000, 95000, "Head Office & Sites", JobOpening.STATUS_OPEN),
            ("Accountant", "FIN", 1, "B.Com / M.Com", "2-5 Years", 28000, 40000, "Pune Head Office", JobOpening.STATUS_OPEN),
            ("HR Executive", "HR", 1, "MBA HR", "2-4 Years", 28000, 38000, "Pune Head Office", JobOpening.STATUS_OPEN),
            ("Safety Officer", "CON", 2, "ADIS / Industrial Safety", "3-5 Years", 28000, 38000, "All Active Sites", JobOpening.STATUS_OPEN),
            ("Electrical Engineer", "ENG", 1, "B.E. Electrical", "2-5 Years", 35000, 48000, "Pune Commercial Site", JobOpening.STATUS_ON_HOLD),
        ]
        jobs_by_title = {}
        for idx, (title, dcode, vac, qual, exp, smin, smax, loc, st) in enumerate(job_defs, start=1):
            jcode = f"YULA-JOB-{idx:04d}"
            job = JobOpening.query.filter_by(job_code=jcode).first()
            if not job:
                job = JobOpening(
                    job_code=jcode,
                    title=title,
                    department_id=depts[dcode].id,
                    vacancies=vac,
                    required_qualification=qual,
                    required_experience=exp,
                    salary_min=smin,
                    salary_max=smax,
                    location=loc,
                    employment_type="Full-Time",
                    opening_date=today - timedelta(days=30),
                    status=st,
                    created_by_id=head_hr.id,
                )
                db.session.add(job)
                db.session.flush()
            jobs_by_title[title] = job

        # 8. 20 Fictional Candidates
        candidates = []
        for idx, (cname, mob, email, qual, exp, pos, src, exp_sal, status) in enumerate(
            FICTIONAL_CANDIDATES, start=1
        ):
            ccode = f"YULA-CAN-{idx:04d}"
            cand = Candidate.query.filter_by(candidate_code=ccode).first()
            if not cand:
                job = jobs_by_title.get(pos)
                cand = Candidate(
                    candidate_code=ccode,
                    full_name=cname,
                    mobile=mob,
                    email=email,
                    qualification=qual,
                    total_experience=Decimal(str(exp)),
                    applied_position=pos,
                    job_opening_id=job.id if job else None,
                    recruitment_source=src,
                    expected_salary=Decimal(str(exp_sal)),
                    current_salary=Decimal(str(int(exp_sal * 0.8))),
                    notice_period="30 Days",
                    registration_date=today - timedelta(days=max(1, 35 - idx)),
                    status=status,
                    assigned_hr_id=exec_hr.id,
                    created_by_id=exec_hr.id,
                    remarks="Fictional demo candidate record.",
                )
                db.session.add(cand)
                db.session.flush()
                db.session.add(
                    CandidateStatusHistory(
                        candidate_id=cand.id,
                        previous_status=None,
                        new_status=status,
                        changed_by_id=exec_hr.id,
                        remarks="Initial demo seed status",
                    )
                )
                db.session.add(
                    CandidateFollowup(
                        candidate_id=cand.id,
                        followup_date=today - timedelta(days=4),
                        contact_method="Phone Call",
                        remarks=f"Spoke with {cname} regarding {pos} opening.",
                        next_followup_date=today - timedelta(days=1) if idx % 3 == 0 else today + timedelta(days=2),
                        status="Pending" if idx % 3 == 0 else "Completed",
                        created_by_id=exec_hr.id,
                    )
                )
            candidates.append(cand)
        db.session.flush()

        # 9. Interviews & Approvals
        iv_configs = [
            (candidates[4], today + timedelta(days=2), time(11, 0), "In Person", Interview.STATUS_SCHEDULED),
            (candidates[14], today + timedelta(days=4), time(15, 30), "Online", Interview.STATUS_RESCHEDULED),
            (candidates[5], today - timedelta(days=3), time(11, 30), "In Person", Interview.STATUS_COMPLETED),
            (candidates[6], today - timedelta(days=2), time(14, 0), "Online", Interview.STATUS_COMPLETED),
            (candidates[7], today - timedelta(days=6), time(10, 30), "In Person", Interview.STATUS_COMPLETED),
            (candidates[10], today - timedelta(days=1), time(16, 0), "Telephone", Interview.STATUS_CANCELLED),
        ]
        for idx, (cand, idate, itime, mode, istatus) in enumerate(iv_configs, start=1):
            icode = f"YULA-INT-{idx:04d}"
            iv = Interview.query.filter_by(interview_code=icode).first()
            if not iv:
                iv = Interview(
                    interview_code=icode,
                    candidate_id=cand.id,
                    job_opening_id=cand.job_opening_id,
                    interview_date=idate,
                    interview_time=itime,
                    mode=mode,
                    location="YULA Head Office, Pune" if mode == "In Person" else None,
                    meeting_link="https://meet.example.com/yula-hr" if mode == "Online" else None,
                    interviewers="Sneha Kulkarni (Executive HR), Arvind Deshmukh (Head HR)",
                    status=istatus,
                    scheduled_by_id=exec_hr.id,
                )
                db.session.add(iv)
                db.session.flush()
                if istatus == Interview.STATUS_COMPLETED:
                    db.session.add(
                        InterviewFeedback(
                            interview_id=iv.id,
                            reviewer_id=exec_hr.id,
                            technical_knowledge=4,
                            communication_skills=4,
                            relevant_experience=5,
                            problem_solving=4,
                            overall_rating=4,
                            recommendation="Recommend Selection",
                            strengths="Strong construction domain knowledge",
                            remarks="Recommended for Head HR final review.",
                        )
                    )
                    if cand.status == Candidate.STATUS_AWAITING_APPROVAL:
                        db.session.add(
                            RecruitmentApproval(
                                candidate_id=cand.id,
                                interview_id=iv.id,
                                submitted_by_id=exec_hr.id,
                                submission_remarks="Completed main interview with positive rating.",
                                decision=RecruitmentApproval.DECISION_PENDING,
                            )
                        )

        # 10. Sample Attendance (last 5 working days) & Leave Requests
        for day_offset in range(1, 6):
            att_date = today - timedelta(days=day_offset)
            for idx, emp in enumerate(employees[:15]):
                if not Attendance.query.filter_by(employee_id=emp.id, date=att_date).first():
                    st = Attendance.STATUS_PRESENT
                    if idx == 10 and day_offset == 2:
                        st = Attendance.STATUS_UNPAID_LEAVE
                    db.session.add(
                        Attendance(
                            employee_id=emp.id,
                            date=att_date,
                            status=st,
                            check_in=time(9, 15),
                            check_out=time(18, 15),
                            overtime_hours=Decimal("1.5") if idx % 4 == 0 else Decimal("0"),
                            recorded_by_id=exec_hr.id,
                        )
                    )

        if LeaveRequest.query.count() == 0 and len(employees) >= 12:
            # One approved unpaid leave & one pending leave
            lr1 = LeaveRequest(
                employee_id=employees[8].id,
                leave_type_id=leave_types["LWP"].id,
                start_date=today - timedelta(days=10),
                end_date=today - timedelta(days=9),
                total_days=Decimal("2.0"),
                is_unpaid=True,
                reason="Personal family travel",
                status=LeaveRequest.STATUS_APPROVED,
                reviewed_by_id=exec_hr.id,
                reviewed_at=datetime.now(timezone.utc),
                review_remarks="Approved as LWP",
            )
            lr2 = LeaveRequest(
                employee_id=employees[9].id,
                leave_type_id=leave_types["CL"].id,
                start_date=today + timedelta(days=3),
                end_date=today + timedelta(days=4),
                total_days=Decimal("2.0"),
                is_unpaid=False,
                reason="Attending family function",
                status=LeaveRequest.STATUS_PENDING,
            )
            db.session.add_all([lr1, lr2])

        # 11. 3 Months Historical Approved/Paid Payroll + Current Month Submitted Payroll
        payslip_dir = app.config["PAYSLIP_UPLOAD_FOLDER"]
        for m_offset in [3, 2, 1]:
            m = today.month - m_offset
            y = today.year
            while m <= 0:
                m += 12
                y -= 1
            pcode = f"YULA-PAY-{y}{m:02d}"
            if not Payroll.query.filter_by(month=m, year=y).first():
                pr = Payroll(
                    payroll_code=pcode,
                    month=m,
                    year=y,
                    status=Payroll.STATUS_PAID,
                    total_working_days=26,
                    prepared_by_id=exec_hr.id,
                    submitted_by_id=exec_hr.id,
                    submitted_at=datetime.now(timezone.utc) - timedelta(days=m_offset * 28),
                    approved_by_id=head_hr.id,
                    approved_at=datetime.now(timezone.utc) - timedelta(days=m_offset * 27),
                    paid_at=datetime.now(timezone.utc) - timedelta(days=m_offset * 25),
                    approval_remarks="Approved for monthly disbursement",
                )
                db.session.add(pr)
                db.session.flush()
                for emp in employees:
                    ss = SalaryStructure.query.filter_by(employee_id=emp.id, is_active=True).first()
                    unpaid = Decimal("1.0") if (emp.id % 11 == 0 and m_offset == 1) else Decimal("0")
                    ot_hrs = Decimal("4.0") if emp.id % 5 == 0 else Decimal("0")
                    amounts = calculate_payroll_item_amounts(
                        structure=ss,
                        basic_fallback=Decimal(emp.basic_salary or 0),
                        total_working_days=Decimal("26"),
                        present_days=Decimal("26") - unpaid,
                        paid_leave_days=Decimal("0"),
                        unpaid_leave_days=unpaid,
                        overtime_hours=ot_hrs,
                    )
                    item = PayrollItem(
                        payroll_id=pr.id,
                        employee_id=emp.id,
                        salary_structure_id=ss.id if ss else None,
                        total_working_days=Decimal("26"),
                        present_days=Decimal("26") - unpaid,
                        paid_leave_days=Decimal("0"),
                        unpaid_leave_days=unpaid,
                        overtime_hours=ot_hrs,
                        is_locked=True,
                        **amounts,
                    )
                    db.session.add(item)
                    db.session.flush()
                    slip_num = f"YULA-SLP-{y}{m:02d}-{emp.employee_code.split('-')[-1]}"
                    slip = Payslip(
                        payslip_number=slip_num,
                        payroll_item_id=item.id,
                        employee_id=emp.id,
                        month=m,
                        year=y,
                        pdf_filename=f"{slip_num}.pdf",
                        generated_by_id=head_hr.id,
                    )
                    db.session.add(slip)
                    db.session.flush()
                    generate_payslip_pdf(slip, payslip_dir)
                recompute_payroll_totals(pr)

        # Current month submitted payroll awaiting Head HR approval
        if not Payroll.query.filter_by(month=today.month, year=today.year).first():
            cur_pr = Payroll(
                payroll_code=f"YULA-PAY-{today.year}{today.month:02d}",
                month=today.month,
                year=today.year,
                status=Payroll.STATUS_SUBMITTED,
                total_working_days=26,
                prepared_by_id=exec_hr.id,
                submitted_by_id=exec_hr.id,
                submitted_at=datetime.now(timezone.utc),
            )
            db.session.add(cur_pr)
            db.session.flush()
            for emp in employees:
                ss = SalaryStructure.query.filter_by(employee_id=emp.id, is_active=True).first()
                amounts = calculate_payroll_item_amounts(
                    structure=ss,
                    basic_fallback=Decimal(emp.basic_salary or 0),
                    total_working_days=Decimal("26"),
                    present_days=Decimal("26"),
                    paid_leave_days=Decimal("0"),
                    unpaid_leave_days=Decimal("0"),
                    overtime_hours=Decimal("0"),
                )
                db.session.add(
                    PayrollItem(
                        payroll_id=cur_pr.id,
                        employee_id=emp.id,
                        salary_structure_id=ss.id if ss else None,
                        total_working_days=Decimal("26"),
                        present_days=Decimal("26"),
                        paid_leave_days=Decimal("0"),
                        unpaid_leave_days=Decimal("0"),
                        overtime_hours=Decimal("0"),
                        **amounts,
                    )
                )
            db.session.flush()
            recompute_payroll_totals(cur_pr)

        if Notification.query.count() == 0:
            db.session.add(
                Notification(
                    user_id=head_hr.id,
                    title="Payroll Ready for Review",
                    message=f"Monthly payroll for {calendar.month_name[today.month]} {today.year} is awaiting Head HR approval.",
                    category="Payroll",
                    link_url="/payroll/",
                )
            )
            db.session.add(
                Notification(
                    user_id=exec_hr.id,
                    title="Upcoming Interviews",
                    message="You have upcoming candidate interviews scheduled this week.",
                    category="Recruitment",
                    link_url="/recruitment/interviews",
                )
            )

        log_audit("DEMO_DATA_SEEDED", "System", details="Executed repeatable demo data seeding script.", user_id=head_hr.id)
        db.session.commit()
        print("YULA HRMS demo dataset seeded successfully (idempotent).")


if __name__ == "__main__":
    seed()
