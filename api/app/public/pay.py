"""What a candidate keeps from a salary, after tax, 401(k), and health opt-out pay.

Employer cost, bill rate, and margin stay on the recruiter calculator. The company
pays the employee premium for medical, dental, and vision. Opting out adds an
approximate amount. A 401(k) contribution comes out of pay. Other benefits do
not change this take-home estimate.
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.admin import burden as burden_calc

# Annual amounts added back when a candidate opts out. Employee-only medical.
HEALTH_OPT_OUT = {"medical": 8_000.0, "dental": 1_000.0, "vision": 1_000.0}


class PayIn(BaseModel):
    salary: float = Field(ge=1, le=5_000_000)
    filing_status: Literal["single", "married"] = "single"
    state: Literal["VA", "MD", "DC", "other"] = "VA"
    tier: Literal["employee", "employee_spouse", "employee_children", "family"] = "employee"
    medical: bool = True
    dental: bool = True
    vision: bool = True
    retirement: bool = True
    employee_deferral_pct: float = Field(default=10, ge=0, le=100)
    life_disability: bool = True
    time_off: bool = True
    training: bool = True
    wellness: bool = True
    referral: bool = True


def estimate(body: PayIn) -> dict:
    taxed = burden_calc.calculate(
        burden_calc.BurdenIn(
            pay_type="w2_salary",
            salary=body.salary,
            filing_status=body.filing_status,
            state=body.state,
            state_mode="va" if body.state == "VA" else "none",
            tier="employee",
            medical=False,
            dental=False,
            vision=False,
            retirement=body.retirement,
            employee_deferral_pct=body.employee_deferral_pct if body.retirement else 0,
            life_disability=False,
            training_annual=0,
            wellness_annual=0,
            other_annual=0,
            bill_rate=None,
            overhead_pct=0,
        )
    )
    employee = taxed["employee"] or {}
    retirement = taxed.get("retirement") or {}
    deferral = float(retirement.get("employee_deferral", 0.0)) if body.retirement else 0.0
    match = float(retirement.get("total", 0.0)) if body.retirement else 0.0

    deductions = []
    if deferral:
        deductions.append({"key": "retirement", "label": "401(k) contribution", "amount": round(deferral, 2)})
    credits = []
    benefits = []
    for key, label in (("medical", "Medical"), ("dental", "Dental"), ("vision", "Vision")):
        on = bool(getattr(body, key))
        amount = 0.0 if on else HEALTH_OPT_OUT[key]
        if amount:
            credits.append({"key": key, "label": f"{label} opt-out", "amount": amount})
        benefits.append(
            {
                "id": key,
                "label": label,
                "on": on,
                "employee_annual": 0.0,
                "opt_out_annual": amount,
                "changes_take_home": True,
                "note": _health_note(key, on, body.tier),
            }
        )
    benefits.append(
        {
            "id": "retirement",
            "label": "401(k)",
            "on": body.retirement,
            "employee_annual": deferral,
            "company_annual": match,
            "changes_take_home": True,
            "note": (
                f"You put in ${deferral:,.0f}. The company adds ${match:,.0f}. Turning this off stops the contribution and changes take-home pay."
                if body.retirement
                else "Off. Nothing comes out of pay, and there is no match."
            ),
        }
    )
    benefits.extend(
        [
            _company_paid("life_disability", "Life and disability", body.life_disability, "The company pays the premium."),
            _company_paid("time_off", "Paid time off", body.time_off, "Unlimited paid time off."),
            _company_paid("training", "Training and tuition", body.training, "Reimbursed up to $3,000 a year."),
            _company_paid("wellness", "Health and technology", body.wellness, "Reimbursed up to $1,000 a year."),
            _company_paid("referral", "Referral bonus", body.referral, "Up to $10,000 when a referral is hired."),
        ]
    )
    taxes = float(employee.get("taxes_total", 0.0))
    withheld = sum(row["amount"] for row in deductions)
    added = sum(row["amount"] for row in credits)
    take_home = round(float(employee.get("take_home", 0.0)) + added, 2)
    note = (
        "Janus Soft pays 100% of medical, dental, and vision for the employee. "
        "Opt-out amounts are approximate. They can change with age, the insurance plan, and other coverage details. "
        "Federal tax, Social Security, and Medicare are estimates for 2026."
    )
    if body.state == "VA":
        note += " Virginia income tax is included."
    else:
        note += " State income tax is included only for Virginia."
    return {
        "tax_year": taxed["tax_year"],
        "gross": employee.get("gross", body.salary),
        "taxes": employee.get("rows") or [],
        "taxes_total": round(taxes, 2),
        "deductions": deductions,
        "deductions_total": round(withheld, 2),
        "credits": credits,
        "credits_total": round(added, 2),
        "employee_cost": round(taxes + withheld, 2),
        "take_home": take_home,
        "monthly": round(take_home / 12, 2),
        "biweekly": round(take_home / 26, 2),
        "company_match": match,
        "benefits": benefits,
        "note": note,
    }


def _health_note(key: str, on: bool, tier: str) -> str:
    amount = HEALTH_OPT_OUT[key]
    label = {"medical": "medical", "dental": "dental", "vision": "vision"}[key]
    if not on:
        return f"Off. Take-home adds about ${amount:,.0f} for opting out of {label}."
    if key == "medical" and tier != "employee":
        return (
            "The company pays the employee premium. "
            f"Opting out adds about ${amount:,.0f}, the employee-only figure. Other coverage can differ."
        )
    return f"The company pays this premium. Opting out adds about ${amount:,.0f} to take-home."


def _company_paid(key: str, label: str, on: bool, note: str) -> dict:
    return {
        "id": key,
        "label": label,
        "on": on,
        "employee_annual": 0.0,
        "changes_take_home": False,
        "note": (note + " Take-home pay does not change.") if on else "Off. Take-home pay does not change.",
    }
