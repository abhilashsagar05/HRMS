from datetime import date
import pytest
from app import create_app
from app.extensions import db
from app.models.employee import Department, Employee
from app.models.leave import LeaveBalance, LeaveType
from app.models.payroll import SalaryStructure
from app.models.user import Role, User


@pytest.fixture
def app():
    app = create_app("testing")
    with app.app_context():
        db.create_all()
        _seed_base_fixtures()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def _seed_base_fixtures():
    roles = {
        Role.HEAD_HR: Role(name=Role.HEAD_HR, display_name="Head HR", description="Admin"),
        Role.EXECUTIVE_HR: Role(
            name=Role.EXECUTIVE_HR, display_name="Executive HR", description="HR Exec"
        ),
        Role.EMPLOYEE: Role(name=Role.EMPLOYEE, display_name="Employee", description="Staff"),
    }
    db.session.add_all(roles.values())
    db.session.flush()

    head_hr = User(
        username="headhr",
        email="headhr@yulaconstructions.com",
        full_name="Arvind Deshmukh",
        role_id=roles[Role.HEAD_HR].id,
        is_active=True,
    )
    head_hr.set_password("HeadHR@123")

    exec_hr = User(
        username="exechr",
        email="exechr@yulaconstructions.com",
        full_name="Sneha Kulkarni",
        role_id=roles[Role.EXECUTIVE_HR].id,
        is_active=True,
    )
    exec_hr.set_password("ExecHR@123")

    emp_user1 = User(
        username="emp001",
        email="emp001@yulaconstructions.com",
        full_name="Rohan Patil",
        role_id=roles[Role.EMPLOYEE].id,
        is_active=True,
    )
    emp_user1.set_password("Emp@1234")

    emp_user2 = User(
        username="emp002",
        email="emp002@yulaconstructions.com",
        full_name="Vikram Joshi",
        role_id=roles[Role.EMPLOYEE].id,
        is_active=True,
    )
    emp_user2.set_password("Emp@1234")

    db.session.add_all([head_hr, exec_hr, emp_user1, emp_user2])

    dept_eng = Department(name="Engineering", code="ENG", description="Civil & Site Engineering")
    dept_const = Department(name="Construction", code="CON", description="Site Operations")
    db.session.add_all([dept_eng, dept_const])
    db.session.flush()

    emp1 = Employee(
        employee_code="YULA-EMP-0001",
        user_id=emp_user1.id,
        full_name="Rohan Patil",
        email="emp001@yulaconstructions.com",
        phone="9876543210",
        date_of_joining=date(2024, 1, 15),
        department_id=dept_eng.id,
        designation="Civil Engineer",
        employment_type="Full-Time",
        employment_status=Employee.STATUS_ACTIVE,
        basic_salary=30000,
    )
    emp2 = Employee(
        employee_code="YULA-EMP-0002",
        user_id=emp_user2.id,
        full_name="Vikram Joshi",
        email="emp002@yulaconstructions.com",
        phone="9876543211",
        date_of_joining=date(2024, 3, 1),
        department_id=dept_const.id,
        designation="Site Supervisor",
        employment_type="Full-Time",
        employment_status=Employee.STATUS_ACTIVE,
        basic_salary=22000,
    )
    db.session.add_all([emp1, emp2])
    db.session.flush()

    ss1 = SalaryStructure(
        employee_id=emp1.id,
        effective_from=date(2024, 1, 15),
        is_active=True,
        basic_salary=30000,
        hra=12000,
        conveyance_allowance=2000,
        special_allowance=6000,
        other_allowances=0,
        overtime_hourly_rate=250,
        pf_applicable=True,
        pf_rate=12,
        esi_applicable=False,
        pt_applicable=True,
        pt_amount=200,
    )
    ss2 = SalaryStructure(
        employee_id=emp2.id,
        effective_from=date(2024, 3, 1),
        is_active=True,
        basic_salary=22000,
        hra=8800,
        conveyance_allowance=1600,
        special_allowance=2600,
        other_allowances=0,
        overtime_hourly_rate=180,
        pf_applicable=True,
        pf_rate=12,
        esi_applicable=False,
        pt_applicable=True,
        pt_amount=200,
    )
    db.session.add_all([ss1, ss2])

    lt_cl = LeaveType(name="Casual Leave", code="CL", default_annual_quota=12, is_paid=True)
    lt_sl = LeaveType(name="Sick Leave", code="SL", default_annual_quota=8, is_paid=True)
    lt_ul = LeaveType(name="Unpaid Leave", code="LWP", default_annual_quota=30, is_paid=False)
    db.session.add_all([lt_cl, lt_sl, lt_ul])
    db.session.flush()

    year = date.today().year
    for emp in (emp1, emp2):
        for lt in (lt_cl, lt_sl, lt_ul):
            db.session.add(
                LeaveBalance(
                    employee_id=emp.id,
                    leave_type_id=lt.id,
                    year=year,
                    allocated=lt.default_annual_quota,
                    used=0,
                    pending=0,
                )
            )
    db.session.commit()


def login_as(client, username: str, password: str):
    return client.post(
        "/auth/login",
        data={"username": username, "password": password},
        follow_redirects=True,
    )
