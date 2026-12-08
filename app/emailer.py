import asyncio

from app.logging_mw import log_json


async def send_welcome_email(email: str, username: str) -> None:
    await asyncio.sleep(2)   # simulate a slow SMTP call
    log_json(event="welcome_email_sent", to=email, username=username)
