from flask_wtf import FlaskForm
from wtforms import BooleanField, DateField, DecimalField, StringField, SubmitField
from wtforms.validators import DataRequired, Length, NumberRange, Optional


class SalaryStructureForm(FlaskForm):
    effective_from = DateField("Effective From", validators=[DataRequired()])
    basic_salary = DecimalField("Basic Salary (INR)", places=2, validators=[DataRequired(), NumberRange(min=0)])
    hra = DecimalField("House Rent Allowance (HRA)", places=2, default=0, validators=[NumberRange(min=0)])
    conveyance_allowance = DecimalField("Conveyance Allowance", places=2, default=0, validators=[NumberRange(min=0)])
    special_allowance = DecimalField("Special Allowance", places=2, default=0, validators=[NumberRange(min=0)])
    other_allowances = DecimalField("Other Allowances", places=2, default=0, validators=[NumberRange(min=0)])
    overtime_hourly_rate = DecimalField("Overtime Hourly Rate (INR/hr)", places=2, default=0, validators=[NumberRange(min=0)])

    pf_applicable = BooleanField("Provident Fund (PF) Applicable")
    pf_rate = DecimalField("PF Rate (%)", places=2, default=12, validators=[NumberRange(min=0, max=100)])
    esi_applicable = BooleanField("ESI Applicable")
    esi_rate = DecimalField("ESI Rate (%)", places=2, default=0.75, validators=[NumberRange(min=0, max=100)])
    pt_applicable = BooleanField("Professional Tax (PT) Applicable")
    pt_amount = DecimalField("Professional Tax (INR/mo)", places=2, default=200, validators=[NumberRange(min=0)])
    other_deductions_default = DecimalField("Default Other Deductions (INR)", places=2, default=0, validators=[NumberRange(min=0)])
    notes = StringField("Revision Notes", validators=[Optional(), Length(max=255)])
    submit = SubmitField("Save Salary Structure")
