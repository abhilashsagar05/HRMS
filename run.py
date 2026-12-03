import os
from app import create_app
from app.extensions import db
from app.models.user import Role

app = create_app(os.environ.get("FLASK_CONFIG", "default"))


@app.cli.command("init-roles")
def init_roles_command():
    """Initialize default roles and system settings."""
    roles_data = [
        (Role.HEAD_HR, "Head HR", "Highest-level HR & Payroll Administrator"),
        (Role.EXECUTIVE_HR, "Executive HR", "HR Operations & Recruitment Executive"),
        (Role.EMPLOYEE, "Employee", "Employee Self-Service Portal User"),
    ]
    for name, display_name, desc in roles_data:
        if not Role.query.filter_by(name=name).first():
            db.session.add(Role(name=name, display_name=display_name, description=desc))
    db.session.commit()
    print("Roles initialized.")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
