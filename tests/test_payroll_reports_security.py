from decimal import Decimal
from app import create_app
from app.models.attendance import Attendance
from app.models.payroll import Payroll, Payslip
from app.payroll.services import calculate_payroll_item_amounts
from tests.conftest import login_as


def test_decimal_salary_calculation_logic(app):
    with app.app_context():
        from app.models.payroll import SalaryStructure

        ss = SalaryStructure.query.filter_by(employee_id=1, is_active=True).first()
        # Base gross = 30000 + 12000 + 2000 + 6000 = 50000
        # PF = 12% of 30000 = 3600; PT = 200; ESI = 0 (not applicable)
        # Unpaid leave 2 days out of 26 = (50000 / 26) * 2 = 3846.15
        # Overtime 4 hrs * 250 = 1000
        res = calculate_payroll_item_amounts(
            structure=ss,
            basic_fallback=Decimal("30000"),
            total_working_days=Decimal("26"),
            present_days=Decimal("24"),
            paid_leave_days=Decimal("0"),
            unpaid_leave_days=Decimal("2"),
            overtime_hours=Decimal("4"),
        )
        assert res["gross_salary"] == Decimal("51000.00")
        assert res["pf_deduction"] == Decimal("3600.00")
        assert res["esi_deduction"] == Decimal("0.00")
        assert res["professional_tax"] == Decimal("200.00")
        assert res["unpaid_leave_deduction"] == Decimal("3846.15")
        assert res["total_deductions"] == Decimal("7646.15")
        assert res["net_salary"] == Decimal("43353.85")


def test_payroll_workflow_locking_payslips_and_isolation(client, app):
    # Record 1 unpaid leave attendance day for emp001 in Nov 2026
    login_as(client, "exechr", "ExecHR@123")
    client.post(
        "/attendance/",
        data={
            "action": "single",
            "employee_id": "1",
            "date": "2026-11-15",
            "status": "Unpaid Leave",
            "overtime_hours": "0",
        },
        follow_redirects=True,
    )

    # Create Nov 2026 payroll draft
    resp = client.post(
        "/payroll/create",
        data={"month": "11", "year": "2026"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"YULA-PAY-202611" in resp.data

    with app.app_context():
        pr = Payroll.query.filter_by(month=11, year=2026).first()
        assert pr is not None
        pr_id = pr.id
        item1 = pr.items.filter_by(employee_id=1).first()
        assert item1.unpaid_leave_days == Decimal("1.0")
        assert item1.unpaid_leave_deduction > Decimal("0")
        item1_id = item1.id

    # Duplicate payroll prevented
    dup = client.post(
        "/payroll/create",
        data={"month": "11", "year": "2026"},
        follow_redirects=True,
    )
    assert b"already exists" in dup.data

    # Executive HR submits payroll
    sub = client.post(f"/payroll/{pr_id}/submit", follow_redirects=True)
    assert sub.status_code == 200
    assert b"Submitted" in sub.data

    # Executive HR CANNOT approve payroll (403)
    forbid = client.post(
        f"/payroll/{pr_id}/decision",
        data={"decision": "Approved", "approval_remarks": "Unauthorized"},
    )
    assert forbid.status_code == 403

    # Head HR approves payroll -> locks items & generates PDF payslips
    client.get("/auth/logout")
    login_as(client, "headhr", "HeadHR@123")
    app_resp = client.post(
        f"/payroll/{pr_id}/decision",
        data={"decision": "Approved", "approval_remarks": "Verified & Approved"},
        follow_redirects=True,
    )
    assert app_resp.status_code == 200
    assert b"Locked" in app_resp.data

    # Locked payroll item cannot be edited via normal update route
    lock_resp = client.post(
        f"/payroll/items/{item1_id}/update",
        data={"present_days": "26", "unpaid_leave_days": "0", "overtime_hours": "0"},
        follow_redirects=True,
    )
    assert b"locked and cannot be edited" in lock_resp.data

    with app.app_context():
        slip1 = Payslip.query.filter_by(employee_id=1, month=11, year=2026).first()
        slip2 = Payslip.query.filter_by(employee_id=2, month=11, year=2026).first()
        assert slip1 is not None and slip2 is not None
        slip1_id, slip2_id = slip1.id, slip2.id

    # Employee 1 can download own payslip, receives 403 on Employee 2's payslip
    client.get("/auth/logout")
    login_as(client, "emp001", "Emp@1234")
    own_pdf = client.get(f"/payroll/payslips/{slip1_id}/download")
    assert own_pdf.status_code == 200
    assert own_pdf.data.startswith(b"%PDF-")

    other_pdf = client.get(f"/payroll/payslips/{slip2_id}/download")
    assert other_pdf.status_code == 403

    # Employee cannot access HR Reports
    assert client.get("/reports/").status_code == 403


def test_reports_exports_and_security(client):
    login_as(client, "headhr", "HeadHR@123")
    assert client.get("/reports/").status_code == 200
    assert client.get("/reports/export/recruitment/xlsx").status_code == 200
    pdf_rep = client.get("/reports/export/payroll/pdf")
    assert pdf_rep.status_code == 200
    assert pdf_rep.data.startswith(b"%PDF-")

    # SQL injection attempt in search is safely parameterized
    sqli = client.get("/employees/?q=' OR 1=1 --")
    assert sqli.status_code == 200


def test_csrf_enforced_when_enabled():
    app = create_app("testing")
    app.config["WTF_CSRF_ENABLED"] = True
    c = app.test_client()
    resp = c.post("/auth/login", data={"username": "headhr", "password": "HeadHR@123"})
    assert resp.status_code == 400
