import io
import pymupdf
from app.models.candidate import Candidate, CandidateResume
from app.models.interview import Interview
from app.models.job import JobOpening
from tests.conftest import login_as


def _make_sample_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def test_candidate_lifecycle_resume_and_approvals(client, app):
    login_as(client, "exechr", "ExecHR@123")

    # 1. Create a job opening
    resp = client.post(
        "/recruitment/jobs/new",
        data={
            "title": "Site Engineer",
            "department_id": "2",
            "vacancies": "2",
            "required_qualification": "B.E. Civil",
            "required_experience": "3 Years",
            "employment_type": "Full-Time",
            "opening_date": "2026-12-01",
            "location": "Pune Site",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"YULA-JOB-0001" in resp.data

    # 2. Register a candidate with a valid PDF resume
    pdf_bytes = _make_sample_pdf(
        "Amitabh Shinde\namitabh.shinde@example.com\n+91 9823012345\nB.E. Civil\n4 years experience"
    )
    resp = client.post(
        "/recruitment/candidates/new",
        data={
            "full_name": "Amitabh Shinde",
            "mobile": "9823012345",
            "email": "amitabh.shinde@example.com",
            "qualification": "B.E. Civil",
            "total_experience": "4.0",
            "job_opening_id": "1",
            "applied_position": "Site Engineer",
            "recruitment_source": "LinkedIn",
            "registration_date": "2026-12-02",
            "resume_file": (io.BytesIO(pdf_bytes), "amitabh_resume.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"YULA-CAN-0001" in resp.data
    assert b"Amitabh Shinde" in resp.data

    # 3. Verify PyMuPDF extracted text & resume download
    with app.app_context():
        cand = Candidate.query.filter_by(candidate_code="YULA-CAN-0001").first()
        assert cand is not None
        resume = cand.primary_resume
        assert resume is not None
        assert "Amitabh Shinde" in (resume.extracted_text or "")
        resume_id = resume.id
        cand_id = cand.id

    dl = client.get(f"/recruitment/resumes/{resume_id}/download")
    assert dl.status_code == 200
    assert dl.data.startswith(b"%PDF-")

    # 4. Reject invalid (non-PDF) resume file upload
    bad_upload = client.post(
        f"/recruitment/candidates/{cand_id}/upload-resume",
        data={"resume_file": (io.BytesIO(b"NOT_A_PDF_EXECUTABLE"), "malicious.pdf")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert bad_upload.status_code == 200
    assert b"not a valid PDF" in bad_upload.data

    # 5. Duplicate detection
    dup_resp = client.post(
        "/recruitment/candidates/new",
        data={
            "full_name": "Amitabh Duplicate",
            "mobile": "9823012345",
            "email": "amitabh.shinde@example.com",
            "applied_position": "Site Engineer",
            "recruitment_source": "Naukri",
            "registration_date": "2026-12-02",
        },
        follow_redirects=True,
    )
    assert b"Potential Duplicate Candidates Detected" in dup_resp.data

    # 6. Executive HR cannot mark Selected directly (403)
    forbidden = client.post(
        f"/recruitment/candidates/{cand_id}/status",
        data={"status": "Selected", "remarks": "Trying self-approval"},
    )
    assert forbidden.status_code == 403

    # 7. Schedule interview & submit feedback
    iv_resp = client.post(
        "/recruitment/interviews/schedule",
        data={
            "candidate_id": str(cand_id),
            "job_opening_id": "1",
            "interview_date": "2026-12-10",
            "interview_time": "11:00",
            "mode": "In Person",
            "location": "YULA Head Office",
            "interviewers": "Executive HR & Head HR",
        },
        follow_redirects=True,
    )
    assert iv_resp.status_code == 200
    assert b"YULA-INT-0001" in iv_resp.data

    with app.app_context():
        iv = Interview.query.filter_by(interview_code="YULA-INT-0001").first()
        iv_id = iv.id

    fb_resp = client.post(
        f"/recruitment/interviews/{iv_id}",
        data={
            "technical_knowledge": "5",
            "communication_skills": "4",
            "relevant_experience": "5",
            "problem_solving": "4",
            "overall_rating": "5",
            "recommendation": "Recommend Selection",
            "remarks": "Strong site execution background.",
        },
        follow_redirects=True,
    )
    assert fb_resp.status_code == 200
    assert b"Strong site execution background." in fb_resp.data

    # Submit for Head HR approval
    sub_resp = client.post(
        f"/recruitment/candidates/{cand_id}/submit-approval",
        data={"submission_remarks": "Recommended after interview."},
        follow_redirects=True,
    )
    assert sub_resp.status_code == 200
    assert b"Awaiting Head HR Approval" in sub_resp.data

    # 8. Head HR approves final selection
    client.get("/auth/logout")
    login_as(client, "headhr", "HeadHR@123")
    dec_resp = client.post(
        f"/recruitment/candidates/{cand_id}/final-decision",
        data={"decision": "Approved", "decision_remarks": "Approved for Site Engineer role."},
        follow_redirects=True,
    )
    assert dec_resp.status_code == 200
    assert b"Selected" in dec_resp.data
    assert b"Approved for Site Engineer role." in dec_resp.data
