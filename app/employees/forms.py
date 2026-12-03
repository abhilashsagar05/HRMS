from datetime import date
from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateField,
    DecimalField,
    PasswordField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Email, Length, NumberRange, Optional
from app.models.employee import Employee


class EmployeeForm(FlaskForm):
    full_name = StringField("Full Name", validators=[DataRequired(), Length(max=120)])
    email = StringField("Email Address", validators=[DataRequired(), Email(), Length(max=120)])
    phone = StringField("Phone Number", validators=[DataRequired(), Length(min=10, max=20)])
    date_of_birth = DateField("Date of Birth", validators=[Optional()])
    gender = SelectField(
        "Gender",
        choices=[("", "-- Select --"), ("Male", "Male"), ("Female", "Female"), ("Other", "Other")],
        validators=[Optional()],
    )
    address = TextAreaField("Address", validators=[Optional()])
    emergency_contact_name = StringField("Emergency Contact Name", validators=[Optional(), Length(max=120)])
    emergency_contact_phone = StringField("Emergency Contact Phone", validators=[Optional(), Length(max=20)])

    date_of_joining = DateField("Date of Joining", default=date.today, validators=[DataRequired()])
    department_id = SelectField("Department", coerce=int, validators=[DataRequired()])
    designation = StringField("Designation", validators=[DataRequired(), Length(max=100)])
    reporting_manager_id = SelectField("Reporting Manager", coerce=int, validators=[Optional()])
    employment_type = SelectField(
        "Employment Type",
        choices=[(t, t) for t in Employee.EMPLOYMENT_TYPES],
        validators=[DataRequired()],
    )
    employment_status = SelectField(
        "Employment Status",
        choices=[(s, s) for s in Employee.STATUSES],
        validators=[DataRequired()],
    )

    basic_salary = DecimalField("Basic Salary (INR/month)", places=2, validators=[DataRequired(), NumberRange(min=0)])
    bank_name = StringField("Bank Name", validators=[Optional(), Length(max=100)])
    bank_account_number = StringField("Bank Account Number", validators=[Optional(), Length(max=50)])
    ifsc_code = StringField("IFSC Code", validators=[Optional(), Length(max=20)])
    pan_number = StringField("PAN Number", validators=[Optional(), Length(max=20)])
    uan_number = StringField("UAN Number (Optional)", validators=[Optional(), Length(max=30)])
    esi_number = StringField("ESI Number (Optional)", validators=[Optional(), Length(max=30)])

    create_user_account = BooleanField("Create Employee Portal Login Account")
    initial_password = PasswordField("Initial Portal Password", validators=[Optional(), Length(min=8, max=128)])
    submit = SubmitField("Save Employee")
