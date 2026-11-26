"""Shared secure SMTP submission for transactional outboxes."""
import smtplib
import ssl

def submit(message,settings):
    factory=smtplib.SMTP_SSL if settings.mail_use_ssl else smtplib.SMTP
    kwargs={'context':ssl.create_default_context()} if settings.mail_use_ssl else {}
    with factory(settings.mail_host,settings.mail_port,timeout=settings.mail_timeout_seconds,**kwargs) as smtp:
        if settings.mail_use_starttls:smtp.starttls(context=ssl.create_default_context())
        smtp.login(settings.mail_username,settings.mail_password)
        smtp.send_message(message)

def reserved_address(email):
    domain=email.rsplit('@',1)[-1].lower()
    return domain in ('example.com','example.net','example.org') or domain.endswith(('.example.com','.example.net','.example.org'))
