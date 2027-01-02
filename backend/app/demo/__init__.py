"""Sample data that shows the app as if a student had used it for a month.

python -m app.demo load     adds the demo student
python -m app.demo reset    deletes the demo student and adds it again, with dates from today
python -m app.demo remove   deletes the demo student

It touches one account only, EMAIL below. All other accounts stay as they are.
"""

EMAIL = "demo@example.com"
PASSWORD = "ExamReady-Demo-2027"  # noqa: S105 - printed for everyone, for a local demo only
NAME = "Ayesha Demo"
ZONE = "Asia/Karachi"


def is_invented(email: str) -> bool:
    """Nobody reads these addresses, so an email to them would only come back to the sender."""
    return email == EMAIL or email.endswith(".example.com")
