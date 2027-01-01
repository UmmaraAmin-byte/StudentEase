"""Commands for the person who runs the server. Anyone who can run them already controls it.

python -m app.admin make-admin EMAIL     gives access to the /admin page
python -m app.admin reset-link EMAIL     prints a link for a new password, if no email is set up
python -m app.admin test-email EMAIL     sends a test message
"""

import argparse
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import LinkPurpose, Role, User
from app.db.session import get_engine
from app.platform import mail
from app.services import email_links


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m app.admin",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("command", choices=["make-admin", "reset-link", "test-email"])
    parser.add_argument("email")
    given = parser.parse_args(arguments)
    if given.command == "test-email":
        if not mail.is_configured():
            sys.exit("Set SMTP_HOST and MAIL_FROM first")
        mail.send(given.email, "ExamReady can send email", "This is a test.")
        print("Sent")
        return
    with Session(get_engine()) as db:
        user = db.scalar(select(User).where(User.email == given.email.lower()))
        if user is None:
            sys.exit("There is no account with this email")
        if given.command == "make-admin":
            user.role = Role.admin
            print(f"{user.email} can now open /admin")
        else:
            print(email_links.create(db, user.id, LinkPurpose.reset))
        db.commit()


if __name__ == "__main__":
    main()
