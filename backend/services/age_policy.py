from datetime import date


MINIMUM_AGE = 15
AGE_RESTRICTION_DETAIL = "You must be at least 15 years old to register or log in."


def is_underage(birthdate: date | None, today: date | None = None) -> bool:
    if birthdate is None:
        return False

    current_date = today or date.today()
    age = current_date.year - birthdate.year
    if (current_date.month, current_date.day) < (birthdate.month, birthdate.day):
        age -= 1

    return age < MINIMUM_AGE