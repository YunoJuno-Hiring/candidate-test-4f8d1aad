from django.core.mail import send_mail


def send_invoice_email(invoice, recipient: str) -> None:
    """Email the invoice to one recipient. Raises if it can't be sent."""
    if not recipient:
        # Django silently skips blank addresses, which would look like success.
        raise ValueError('No email address to send the invoice to.')

    month = f'{invoice.period_start:%B %Y}'
    lines = '\n'.join(
        f'{line.date:%d %b %Y}  {line.hours} hours at £{line.daily_rate:,}/day  £{line.amount:,}'
        for line in invoice.lines.all()
    )
    send_mail(
        subject=f'Invoice #{invoice.pk}: {invoice.freelancer_name} for {invoice.company_name}, {month}',
        message=(
            f'Invoice #{invoice.pk}\n'
            f'Issued: {invoice.created_at:%d %b %Y}\n'
            f'Period: {month}\n'
            f'From: {invoice.freelancer_name}\n'
            f'To: {invoice.company_name}\n\n'
            f'{lines}\n\n'
            f'Total: £{invoice.total:,}\n'
        ),
        from_email=None,  # DEFAULT_FROM_EMAIL
        recipient_list=[recipient],
    )
