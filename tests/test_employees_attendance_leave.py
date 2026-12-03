import io
from datetime import date, timedelta
import pandas as pd
from app.models.attendance import Attendance
from app.models.candidate import Candidate
from app.models.employee import Employee, EmployeeDocument
from app.models.leave import LeaveBalance, LeaveRequest
from tests.conftest import login_as


def test_employee_creation_conversion_and_isolation(client, app):
    login_as(client, "headhr", "HeadHR@123")

    # Create employee directly
    resp = client.post(
        "/employees/new",
        data={
            "full_name": "Kiran Deshpande",
            "email": "kiran.d@yulaconstructions.com",
            "phone": "9822099887",
            "date_of_joining": "2026-01-10",
            "department_id": "1",
            "designation": "Safety Officer",
            "employment_type": "Full-Time",
            "employment_status": "Active",
            "basic_salary": "32000",
            "create_user_account": "y",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"YULA-EMP-0003" in resp.data

    # Upload employee document for emp 1 and verify emp 2 cannot download it
    resp = client.post(
        "/employees/1/documents/upload",
        data={
            "document_type": "ID Proof",
            "title": "Aadhaar Copy",
            "document_file": (io.BytesIO(b"%PDF-1.4 sample doc"), "aadhaar.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Aadhaar Copy" in resp.data

    with app.app_context():
        doc = EmployeeDocument.query.filter_by(employee_id=1).first()
        doc_id = doc.id

        # Create a Selected candidate and convert to Employee
        cand = Candidate(
            candidate_code="YULA-CAN-0099",
            full_name="Meera Joshi",
            mobile="9822077665",
            email="meera.joshi@example.com",
            applied_position="Accountant",
            recruitment_source="Naukri",
            registration_date=date(2026, 11, 1),
            status=Candidate.STATUS_SELECTED,
            expected_salary=35000,
        )
        from app.extensions import db

        db.session.add(cand)
        db.session.commit()
        cand_id = cand.id

    conv = client.post(
        f"/employees/convert/{cand_id}",
        data={
            "full_name": "Meera Joshi",
            "email": "meera.joshi@example.com",
            "phone": "9822077665",
            "date_of_joining": "2026-12-01",
            "department_id": "1",
            "designation": "Accountant",
            "employment_type": "Full-Time",
            "employment_status": "Active",
            "basic_salary": "35000",
        },
        follow_redirects=True,
    )
    assert conv.status_code == 200
    assert b"Meera Joshi" in conv.data

    # Duplicate conversion prevented
    conv_dup = client.get(f"/employees/convert/{cand_id}", follow_redirects=True)
    assert b"already been converted" in conv_dup.data

    # Cross-employee document isolation check
    client.get("/auth/logout")
    login_as(client, "emp002", "Emp@1234")
    assert client.get(f"/employees/documents/{doc_id}/download").status_code == 403
    assert client.get("/employees/1").status_code == 403


def test_attendance_duplicate_and_excel_import(client, app):
    login_as(client, "exechr", "ExecHR@123")

    # Manual attendance
    r1 = client.post(
        "/attendance/",
        data={
            "action": "single",
            "employee_id": "1",
            "date": "2026-11-10",
            "status": "Present",
            "check_in": "09:00",
            "check_out": "18:00",
            "overtime_hours": "2",
        },
        follow_redirects=True,
    )
    assert r1.status_code == 200
    assert b"Attendance recorded" in r1.data

    # Duplicate attendance blocked
    r2 = client.post(
        "/attendance/",
        data={
            "action": "single",
            "employee_id": "1",
            "date": "2026-11-10",
            "status": "Absent",
        },
        follow_redirects=True,
    )
    assert b"Duplicate attendance entry blocked" in r2.data

    # Excel import
    df = pd.DataFrame(
        [
            {
                "employee_code": "YULA-EMP-0002",
                "date": "2026-11-10",
                "status": "Present",
                "check_in": "09:15",
                "check_out": "18:00",
                "overtime_hours": 1.5,
                "remarks": "Site duty",
            }
        ]
    )
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        df.to_excel(w, index=False)
    buf.seek(0)

    imp = client.post(
        "/attendance/import",
        data={"excel_file": (buf, "attendance.xlsx")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert imp.status_code == 200
    assert b"Imported 1 attendance record" in imp.data


def test_leave_submission_overlap_and_approval(client, app):
    login_as(client, "emp001", "Emp@1234")
    today = date.today()
    s_date = (today + timedelta(days=5)).isoformat()
    e_date = (today + timedelta(days=6)).isoformat()

    # Submit 2-day Casual Leave
    resp = client.post(
        "/leave/",
        data={
            "action": "submit_leave",
            "leave_type_id": "1",
            "start_date": s_date,
            "end_date": e_date,
            "reason": "Family event",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Leave request submitted successfully" in resp.data

    # Overlapping leave blocked
    overlap = client.post(
        "/leave/",
        data={
            "action": "submit_leave",
            "leave_type_id": "1",
            "start_date": s_date,
            "end_date": e_date,
            "reason": "Overlap attempt",
        },
        follow_redirects=True,
    )
    assert b"Overlapping leave request exists" in overlap.data

    with app.app_context():
        lr = LeaveRequest.query.filter_by(employee_id=1).first()
        lr_id = lr.id

    # Approve by HR and check balance updates
    client.get("/auth/logout")
    login_as(client, "exechr", "ExecHR@123")
    dec = client.post(
        f"/leave/{lr_id}/decision",
        data={"decision": "Approved", "review_remarks": "Approved"},
        follow_redirects=True,
    )
    assert dec.status_code == 200
    assert b"Leave request approved" in dec.data

    with app.app_context():
        bal = LeaveBalance.query.filter_by(employee_id=1, leave_type_id=1, year=today.year).first()
        assert float(bal.used) == 2.0
        assert bal.remaining == 10.0
