from datetime import date
from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import (
    BooleanField,
    DateField,
    DecimalField,
    IntegerField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
    TimeField,
)
from wtforms.validators import DataRequired, Email, Length, NumberRange, Optional


class CandidateForm(FlaskForm):
    full_name = StringField("Full Name", validators=[DataRequired(), Length(max=120)])
    mobile = StringField("Mobile Number", validators=[DataRequired(), Length(min=10, max=20)])
    email = StringField("Email Address", validators=[DataRequired(), Email(), Length(max=120)])
    gender = SelectField(
        "Gender (Optional)",
        choices=[("", "-- Select --"), ("Male", "Male"), ("Female", "Female"), ("Other", "Other")],
        validators=[Optional()],
    )
    date_of_birth = DateField("Date of Birth (Optional)", validators=[Optional()])
    qualification = StringField("Qualification", validators=[Optional(), Length(max=150)])
    specialization = StringField("Specialization", validators=[Optional(), Length(max=150)])
    total_experience = DecimalField(
        "Total Experience (Years)", places=1, default=0, validators=[Optional(), NumberRange(min=0, max=60)]
    )
    current_company = StringField("Current Company", validators=[Optional(), Length(max=150)])
    current_designation = StringField("Current Designation", validators=[Optional(), Length(max=120)])
    current_salary = DecimalField("Current Salary (INR/month)", places=2, validators=[Optional(), NumberRange(min=0)])
    expected_salary = DecimalField("Expected Salary (INR/month)", places=2, validators=[Optional(), NumberRange(min=0)])
    notice_period = StringField("Notice Period", validators=[Optional(), Length(max=60)])
    job_opening_id = SelectField("Job Opening (Vacancy)", coerce=int, validators=[Optional()])
    applied_position = StringField("Applied Position", validators=[DataRequired(), Length(max=150)])
    recruitment_source = SelectField("Recruitment Source", validators=[DataRequired()])
    source_details = StringField("Source Details (Optional)", validators=[Optional(), Length(max=150)])
    registration_date = DateField("Registration Date", default=date.today, validators=[DataRequired()])
    assigned_hr_id = SelectField("Assigned HR", coerce=int, validators=[Optional()])
    resume_file = FileField(
        "Resume (PDF only)", validators=[Optional(), FileAllowed(["pdf"], "PDF files only.")]
    )
    remarks = TextAreaField("HR Remarks", validators=[Optional()])
    allow_duplicate = BooleanField("Confirm save even if potential duplicate exists")
    submit = SubmitField("Save Candidate")


class JobOpeningForm(FlaskForm):
    title = StringField("Job Title", validators=[DataRequired(), Length(max=150)])
    department_id = SelectField("Department", coerce=int, validators=[DataRequired()])
    vacancies = IntegerField("Number of Vacancies", default=1, validators=[DataRequired(), NumberRange(min=1, max=500)])
    required_qualification = StringField("Required Qualification", validators=[Optional(), Length(max=150)])
    required_experience = StringField("Required Experience", validators=[Optional(), Length(max=100)])
    required_skills = TextAreaField("Required Skills", validators=[Optional()])
    description = TextAreaField("Job Description", validators=[Optional()])
    salary_min = DecimalField("Minimum Monthly Salary (INR)", places=2, validators=[Optional(), NumberRange(min=0)])
    salary_max = DecimalField("Maximum Monthly Salary (INR)", places=2, validators=[Optional(), NumberRange(min=0)])
    location = StringField("Job Location", validators=[Optional(), Length(max=120)])
    employment_type = SelectField(
        "Employment Type",
        choices=[
            ("Full-Time", "Full-Time"),
            ("Contract", "Contract"),
            ("Site Staff", "Site Staff"),
            ("Probation", "Probation"),
        ],
        validators=[DataRequired()],
    )
    opening_date = DateField("Opening Date", default=date.today, validators=[DataRequired()])
    closing_date = DateField("Closing Date", validators=[Optional()])
    submit = SubmitField("Save Job Opening")


class InterviewForm(FlaskForm):
    candidate_id = SelectField("Candidate", coerce=int, validators=[DataRequired()])
    job_opening_id = SelectField("Job Position", coerce=int, validators=[Optional()])
    interview_date = DateField("Interview Date", validators=[DataRequired()])
    interview_time = TimeField("Interview Time", validators=[DataRequired()])
    mode = SelectField(
        "Interview Mode",
        choices=[("In Person", "In Person"), ("Online", "Online"), ("Telephone", "Telephone")],
        validators=[DataRequired()],
    )
    location = StringField("Interview Location", validators=[Optional(), Length(max=200)])
    meeting_link = StringField("Meeting Link", validators=[Optional(), Length(max=255)])
    interviewers = StringField("Interviewers", validators=[DataRequired(), Length(max=255)])
    notes = TextAreaField("Interview Notes", validators=[Optional()])
    submit = SubmitField("Schedule Interview")


class InterviewFeedbackForm(FlaskForm):
    technical_knowledge = SelectField(
        "Technical Knowledge (1-5)",
        coerce=int,
        choices=[(i, f"{i} / 5") for i in range(1, 6)],
        validators=[DataRequired()],
    )
    communication_skills = SelectField(
        "Communication Skills (1-5)",
        coerce=int,
        choices=[(i, f"{i} / 5") for i in range(1, 6)],
        validators=[DataRequired()],
    )
    relevant_experience = SelectField(
        "Relevant Experience (1-5)",
        coerce=int,
        choices=[(i, f"{i} / 5") for i in range(1, 6)],
        validators=[DataRequired()],
    )
    problem_solving = SelectField(
        "Problem-Solving Skills (1-5)",
        coerce=int,
        choices=[(i, f"{i} / 5") for i in range(1, 6)],
        validators=[DataRequired()],
    )
    overall_rating = SelectField(
        "Overall Rating (1-5)",
        coerce=int,
        choices=[(i, f"{i} / 5") for i in range(1, 6)],
        validators=[DataRequired()],
    )
    recommendation = SelectField(
        "Recommendation",
        choices=[
            ("Recommend Selection", "Recommend Selection"),
            ("Hold for Review", "Hold for Review"),
            ("Another Interview", "Another Interview"),
            ("Do Not Recommend", "Do Not Recommend"),
        ],
        validators=[DataRequired()],
    )
    strengths = TextAreaField("Strengths", validators=[Optional()])
    weaknesses = TextAreaField("Weaknesses", validators=[Optional()])
    remarks = TextAreaField("Interview Remarks", validators=[DataRequired()])
    submit = SubmitField("Submit Feedback")
