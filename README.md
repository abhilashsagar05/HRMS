# YULA HRMS – Human Resource & Payroll Management System

**Company:** YULA CONSTRUCTIONS  
**Stack:** Python 3, Flask, PostgreSQL, SQLAlchemy, Bootstrap 5, Chart.js, PyMuPDF, ReportLab, Pandas, OpenPyXL, Docker, Gunicorn

---

## 1. Project Overview

YULA HRMS is a full-stack, modular Human Resource and Payroll Management System built specifically for **YULA CONSTRUCTIONS** (a growing construction company with fewer than 50 employees, 1 Executive HR, and 1 Head HR). It replaces scattered Excel sheets for recruitment tracking, interview management, employee records, attendance, leave management, and monthly payroll with a single centralized, role-secured web application.

## 2. Project Objectives

- Centralize candidate tracking, resume PDF storage/text extraction, and recruitment workflows.
- Manage job openings, interview scheduling, multi-interviewer feedback, and Head HR final approvals.
- Maintain a centralized employee database with candidate-to-employee conversion and document storage.
- Automate decimal-safe monthly payroll calculations integrated with attendance and approved unpaid leaves.
- Enforce Executive HR preparation + Head HR approval separation of duties.
- Generate professional PDF payslips and provide an isolated Employee Self-Service Portal.
- Provide dynamic real-time dashboards, Excel import/export, PDF/Excel reports, notifications, and immutable audit logs.

## 3. Features

- **Role-Based Access Control (RBAC):** `Head HR`, `Executive HR`, and `Employee` roles with strict route-level and record-level authorization.
- **Role-Specific Dashboards:** Dynamic PostgreSQL/SQLAlchemy KPIs and Chart.js visualizations.
- **Recruitment (ATS):** Candidate registration (`YULA-CAN-0001`), PyMuPDF PDF resume text extraction with human verification, duplicate email/phone detection, 11-stage Kanban pipeline, follow-ups, and Head HR final decision workflow.
- **Job Openings & Interviews:** Vacancy tracking (`YULA-JOB-0001`), interview scheduling (`YULA-INT-0001`), 1–5 rating feedback forms, rescheduling, and approval queue.
- **Employee Management:** Sequential IDs (`YULA-EMP-0001`), candidate conversion, document vault, employment history, deactivation/reactivation, and masked banking/PAN displays.
- **Attendance & Leave:** Manual & Excel-imported attendance, duplicate prevention, overlapping leave checks, leave balances, and payroll integration.
- **Payroll & Payslips:** Configurable per-employee salary structures, decimal-safe backend calculations, draft/submit/approve/reject/paid workflow, locked approved payroll with Head HR audited adjustments, and ReportLab PDF payslips.
- **Reports & Settings:** Recruitment, Employee, and Payroll analytics with Excel & PDF exports; configurable company profile, departments, leave types, and payroll rules; immutable audit logs.

## 4. Technology Stack

- **Frontend:** HTML5, CSS3, Bootstrap 5.3, Bootstrap Icons, JavaScript, Jinja2, Chart.js 4
- **Backend:** Python 3, Flask 3, Flask-SQLAlchemy, Flask-Migrate (Alembic), Flask-Login, Flask-WTF / WTForms
- **Database:** PostgreSQL 16 (with SQLite fallback for isolated local testing)
- **PDF & Excel:** PyMuPDF (`pymupdf`), ReportLab, Pandas, OpenPyXL
- **Deployment:** Docker, Docker Compose, Gunicorn

## 5. Architecture

YULA HRMS follows a modular Flask Application Factory (`create_app`) pattern with separated blueprints:
- `auth` — Authentication, account lockout, password management, Head HR user administration
- `dashboard` — Role-specific dashboards and Chart.js data aggregation
- `recruitment` — Candidates, PyMuPDF resume extraction, Kanban pipeline, follow-ups, job openings, interviews, approvals
- `employees` — Employee directory, candidate conversion, documents, history, Excel I/O
- `attendance` — Daily attendance, duplicate protection, monthly summary service, Excel I/O
- `leave` — Leave types, balances, overlapping leave validation, approvals
- `payroll` — Salary structures, decimal calculation engine, monthly payroll workflow, ReportLab payslips
- `reports` — Recruitment, employee, and payroll analytics + Excel/PDF exports
- `notifications` — In-app notification center
- `settings` — System settings, departments, leave types, salary components, audit log viewer

## 6. Project Folder Structure

```text
HRMS/
├── app/
│   ├── __init__.py
│   ├── extensions.py
│   ├── models/           # SQLAlchemy models (26 normalized tables)
│   ├── auth/             # Login, lockout, user management
│   ├── dashboard/        # Head HR, Executive HR, Employee dashboards
│   ├── recruitment/      # ATS, PyMuPDF parser, jobs, interviews
│   ├── employees/        # Employee directory, conversion, documents
│   ├── attendance/       # Attendance tracking & monthly summary
│   ├── leave/            # Leave balances, requests, approvals
│   ├── payroll/          # Decimal payroll engine & ReportLab payslips
│   ├── reports/          # Analytics & PDF/Excel exports
│   ├── notifications/    # In-app notifications
│   ├── settings/         # System configuration & audit logs
│   ├── errors/           # 400, 403, 404, 500 handlers
│   ├── utils/            # RBAC decorators, audit, file security, IDs
│   ├── templates/        # Jinja2 Bootstrap 5 templates
│   └── static/           # CSS, JS, SVG logo
├── migrations/           # Alembic database migrations
├── scripts/
│   ├── seed_demo_data.py # Idempotent fictional demo dataset seeder
│   ├── entrypoint.sh     # Docker container startup script
│   └── backup.sh         # PostgreSQL + uploads backup script
├── tests/                # Pytest automated test suite
├── uploads/              # Persistent resumes, documents, payslips, logos
├── config.py
├── gunicorn.conf.py
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
├── run.py
└── README.md
```

## 7. Database Design

Normalized relational schema managed by Flask-Migrate / Alembic:
`roles`, `users`, `departments`, `employees`, `employee_documents`, `employee_history`, `job_openings`, `candidates`, `candidate_resumes`, `candidate_status_history`, `candidate_followups`, `interviews`, `interview_feedback`, `recruitment_approvals`, `salary_components`, `salary_structures`, `payroll`, `payroll_items`, `payroll_adjustments`, `payslips`, `attendance`, `leave_types`, `leave_balances`, `leave_requests`, `notifications`, `audit_logs`, `system_settings`.

## 8. Installation Instructions (Local)

```bash
git clone <your-repo-url>
cd HRMS
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
```

## 9. Environment Configuration

Copy `.env.example` to `.env` and update secrets before running:

```bash
cp .env.example .env
```

Key variables:
- `SECRET_KEY`: Long random cryptographic string (mandatory in production)
- `DATABASE_URL`: `postgresql+psycopg://yula_user:yula_pass@localhost:5432/yula_hrms`
- `FLASK_CONFIG`: `development` or `production`
- `SESSION_COOKIE_SECURE`: `True` when served over HTTPS

## 10. Database Setup (PostgreSQL)

Create the database and user in PostgreSQL:

```sql
CREATE USER yula_user WITH PASSWORD 'your_strong_password';
CREATE DATABASE yula_hrms OWNER yula_user;
```

Set `DATABASE_URL=postgresql+psycopg://yula_user:your_strong_password@localhost:5432/yula_hrms` in `.env`.

## 11. Migration Commands

```bash
# Set FLASK_APP=run.py (Windows PowerShell: $env:FLASK_APP="run.py")
flask db upgrade

# When creating new schema changes:
flask db migrate -m "Describe change"
flask db upgrade
```

## 12. Demo Data Seeding

Run the idempotent demo seeding script (creates fictional YULA CONSTRUCTIONS data without duplicating records if run again):

```bash
python scripts/seed_demo_data.py
```

## 13. Running Locally

```bash
# Development server (local testing only)
python run.py
```

Open `http://localhost:5000` in your browser. Health check endpoint: `http://localhost:5000/health`.

## 14. Running Through Docker

1. Copy `.env.example` to `.env` and set strong `SECRET_KEY` and `POSTGRES_PASSWORD`.
2. Start PostgreSQL and Gunicorn Flask app:

```bash
docker compose up -d --build
```

3. Seed fictional demo data inside the running web container:

```bash
docker compose exec web python scripts/seed_demo_data.py
```

4. Check container health:

```bash
docker compose ps
curl http://localhost:8000/health
```

> **Security Note:** `docker-compose.yml` binds the web port to `127.0.0.1:8000` for reverse-proxy termination (Nginx/Caddy/Traefik) and never exposes PostgreSQL port `5432` to the public internet.

## 15. Demo Login Credentials

> All seeded accounts use fictional data for demonstration only. Change passwords before production use.

| Role | Username | Password | Scope |
|------|----------|----------|-------|
| **Head HR** | `headhr` | `HeadHR@2026` | Full admin, final candidate approval, payroll approval, audit logs, settings |
| **Executive HR** | `exechr` | `ExecHR@2026` | Recruitment, interviews, employees, attendance, leave, payroll drafts |
| **Employee** | `emp0003` (through `emp0035`) | `Employee@2026` | Personal profile, salary structure, PDF payslips, leave requests |

## 16. Running Automated Tests

```bash
pytest -v
```

Test suites cover authentication, account lockout, RBAC, recruitment lifecycle, PyMuPDF resume extraction, invalid file rejection, duplicate detection, employee conversion, cross-employee isolation, attendance & leave validation, decimal payroll math, payroll locking, PDF payslip generation, exports, SQL injection safety, and CSRF enforcement.

## 17. Production Deployment

1. Provision a cloud VM (e.g., AWS EC2, DigitalOcean Droplet, Azure VM, or Railway/Render/Fly.io).
2. Configure managed PostgreSQL or Docker Compose PostgreSQL on a private network (never expose port `5432`).
3. Set `FLASK_CONFIG=production`, `SESSION_COOKIE_SECURE=True`, strong `SECRET_KEY`, and `DATABASE_URL` in environment variables.
4. Put **Nginx** or **Caddy** in front of `127.0.0.1:8000` with Let's Encrypt TLS/HTTPS certificates (`client_max_body_size 12M;`).
5. Never use `python run.py` in production; use Gunicorn (`gunicorn -c gunicorn.conf.py run:app`).

## 18. Backup and Restore

Docker volumes alone do **not** protect against accidental deletion or host failure. Always store backups off-server (S3, Backblaze B2, or encrypted remote storage).

### Create Backup
```bash
./scripts/backup.sh
```
Or manually:
```bash
docker compose exec -T db pg_dump -U yula_user yula_hrms > yula_hrms_backup.sql
tar -czf yula_uploads_backup.tar.gz uploads/
```

### Restore Backup
```bash
# Restore PostgreSQL
cat yula_hrms_backup.sql | docker compose exec -T db psql -U yula_user -d yula_hrms

# Restore uploaded resumes, documents, and payslips
tar -xzf yula_uploads_backup.tar.gz -C .
```

## 19. Troubleshooting

- **Database connection refused:** Ensure PostgreSQL is running (`docker compose ps`) and `DATABASE_URL` credentials match `.env`.
- **CSRF 400 Bad Request:** Ensure cookies are enabled and `SESSION_COOKIE_SECURE` matches whether you are using `http://` (`False`) or `https://` (`True`).
- **Account locked after 5 failed attempts:** Wait 15 minutes or log in as Head HR and click **Unlock** under **User Management**.
- **Scanned PDF resumes:** PyMuPDF safely detects scanned/image-only PDFs and displays a warning so HR can enter candidate details manually.
