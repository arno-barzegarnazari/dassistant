"""Tool 3: send the finished package by email (called only after the user confirms)."""
import re
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

import config


class MailError(Exception):
    """An email problem, worded so it can be shown to the user."""


def is_address(text):
    return bool(re.fullmatch(r"[\w.+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}", text.strip()))


def send(to, subject, body, attachments=()):
    """Send one email and return a short line saying what happened."""
    if not is_address(to or ""):
        raise MailError("There is no valid email address to send to.")
    message = EmailMessage()
    message["From"] = formataddr((config.SENDER_NAME, config.SMTP_USER or "dassistant@localhost"))
    message["To"] = to
    message["Subject"] = re.sub(r"[\r\n]+", " ", subject)
    message["Message-ID"] = make_msgid()
    message.set_content(body)
    for path in attachments:
        kind = "pdf" if path.suffix == ".pdf" else "octet-stream"
        message.add_attachment(path.read_bytes(), maintype="application", subtype=kind, filename=path.name)

    if config.EMAIL_DRY_RUN:
        outbox = config.RUNS / "outbox"
        outbox.mkdir(parents=True, exist_ok=True)
        file = outbox / f"{datetime.now():%Y%m%d-%H%M%S-%f}.eml"
        file.write_bytes(bytes(message))
        return f"TEST MODE: nothing was sent. The email was saved as {file.name} in runs/outbox."

    if not (config.SMTP_USER and config.SMTP_PASSWORD):
        raise MailError("Email is not set up. Fill in SMTP_USER and SMTP_APP_PASSWORD in the .env file.")
    try:
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=40) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(config.SMTP_USER, config.SMTP_PASSWORD)
            server.send_message(message)
    except smtplib.SMTPAuthenticationError as error:
        raise MailError("Gmail refused the login. Use a 16-letter app password, not your normal password.") from error
    except smtplib.SMTPRecipientsRefused as error:
        raise MailError(f"The address {to} was refused by the mail server.") from error
    except (smtplib.SMTPException, OSError) as error:
        raise MailError(f"The email could not be sent ({type(error).__name__}). Check your internet and retry.") from error
    return f"Sent to {to}."
