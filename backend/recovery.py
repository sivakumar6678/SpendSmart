import smtplib
import ssl
from email.message import EmailMessage

from flask import current_app


def send_recovery_code(recipient, code):
    config = current_app.config
    message = EmailMessage()
    message['From'] = config['SMTP_FROM']
    message['To'] = recipient
    message['Subject'] = 'SpendSmart password recovery'
    message.set_content(f'Your SpendSmart recovery code is {code}. It expires in one hour.')
    with smtplib.SMTP(config['SMTP_HOST'], config['SMTP_PORT'], timeout=5) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if config['SMTP_USERNAME']:
            smtp.login(config['SMTP_USERNAME'], config['SMTP_PASSWORD'])
        smtp.send_message(message)
