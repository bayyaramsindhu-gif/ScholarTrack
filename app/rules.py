"""Pure business rules: eligibility, deadlines and application status.

No database or web code here, so every rule can be tested on its own.
"""
from datetime import date

ELIGIBLE, NOT_ELIGIBLE, REVIEW = "Eligible", "Not Eligible", "Needs Review"


def rupees(value):
    """Indian digit grouping: 250000 -> ₹2,50,000."""
    digits = str(int(value))
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join(groups + [tail])


def check_eligibility(student, scholarship):
    met, failed, review = [], [], []

    minimum = scholarship["min_percentage"]
    if minimum is not None:
        if student["marks_type"] == "percentage":
            score = student["marks"]
        else:
            score = student["percentage_equivalent"]
        if score is None:
            review.append(
                f"Marks: the minimum is {minimum:g}%, but you entered a CGPA of {student['marks']:g}. "
                "Conversion differs between universities. Add your official percentage equivalent to your profile."
            )
        elif score >= minimum:
            met.append(f"Marks: your {score:g}% meets the minimum of {minimum:g}%.")
        else:
            failed.append(f"Marks: the minimum is {minimum:g}%, yours is {score:g}%.")

    ceiling = scholarship["max_income"]
    if ceiling is not None:
        if student["income"] <= ceiling:
            met.append(f"Income: {rupees(student['income'])} is within the limit of {rupees(ceiling)}.")
        else:
            failed.append(f"Income: the limit is {rupees(ceiling)}, yours is {rupees(student['income'])}.")

    # (label, profile field, scholarship field, profile value that cannot be judged)
    for label, field, allowed_field, unknown in (
        ("Course", "course", "courses", "Other"),
        ("Year of study", "year", "years", None),
        ("Category", "category", "categories", "Prefer not to say"),
        ("State", "state", "states", None),
    ):
        allowed = scholarship[allowed_field]
        if not allowed:
            continue
        value = student[field]
        # An entry ending in "?" (e.g. "BCA?") is possible but not confirmed.
        wanted = ", ".join(str(item).rstrip("?") for item in allowed)
        if value == unknown:
            review.append(f"{label}: limited to {wanted}. Your profile says '{value}', so confirm this yourself.")
        elif value in allowed:
            met.append(f"{label}: {value} is accepted.")
        elif f"{value}?" in allowed:
            review.append(f"{label}: {value} may qualify only in some cases. Confirm with the official guideline.")
        else:
            failed.append(f"{label}: limited to {wanted}; your profile says {value}.")

    review.extend(scholarship["manual_checks"])

    # A failed rule is decisive. Anything unverified blocks an "Eligible" result.
    result = NOT_ELIGIBLE if failed else REVIEW if review else ELIGIBLE
    return {"result": result, "met": met, "failed": failed, "review": review}


def deadline_info(iso_date, today):
    days = (date.fromisoformat(iso_date) - today).days
    if days < 0:
        status = "Expired"
    elif days == 0:
        status = "Due today"
    elif days <= 7:
        status = "Urgent"
    elif days <= 21:
        status = "Approaching"
    else:
        status = "Open"
    return {"date": iso_date, "days_left": days, "status": status}


def application_status(started, submitted, done, total):
    if not started:
        return "Not Started"
    if submitted:
        return "Submitted"
    if total and done == total:
        return "Ready to Apply"
    if done:
        return "Documents Pending"
    return "In Progress"
