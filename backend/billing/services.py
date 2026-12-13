import datetime
import logging
from itertools import groupby

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import Company
from billing.emails import send_invoice_email
from billing.models import BillingRun, Invoice, InvoiceLine, calculate_line_amount
from contracts.models import TimesheetEntry

logger = logging.getLogger(__name__)


def create_invoices(company, period_start, triggered_by) -> BillingRun:
    """Invoice a company's approved, unbilled hours for a month, one invoice per freelancer.

    All or nothing: if any invoice fails, none are created. Freelancers already
    invoiced for the month are skipped, so it is safe to run again.
    """
    # durable: emails go out after this returns, so it must really have committed.
    with transaction.atomic(durable=True):
        # Runs for the same company take turns, so an overlapping run sees the
        # first one's invoices instead of failing on the unique constraint.
        company = Company.objects.select_for_update(no_key=True).get(pk=company.pk)
        run = BillingRun.objects.create(
            company=company, period_start=period_start, triggered_by=triggered_by
        )

        already_invoiced = Invoice.objects.filter(company=company, period_start=period_start)
        # Contract status is ignored on purpose: closed contracts can still have
        # approved hours to bill.
        entries = (
            TimesheetEntry.objects
            .filter(
                status=TimesheetEntry.STATUS_APPROVED,
                contract__company=company,
                date__year=period_start.year,
                date__month=period_start.month,
                invoice_line__isnull=True,
            )
            .exclude(contract__freelancer__in=already_invoiced.values('freelancer'))
            .select_related('contract__freelancer__user')
            .select_for_update(of=('self',))  # no edits while they are being billed
            .order_by('contract__freelancer_id', 'date', 'id')
        )
        for freelancer, freelancer_entries in groupby(entries, key=lambda e: e.contract.freelancer):
            _create_invoice(run, freelancer, list(freelancer_entries))

    return run


def _create_invoice(run, freelancer, entries) -> Invoice:
    lines = [
        InvoiceLine(
            timesheet_entry=entry,
            date=entry.date,
            hours=entry.hours,
            daily_rate=entry.contract.daily_rate,
            amount=calculate_line_amount(entry.hours, entry.contract.daily_rate),
        )
        for entry in entries
    ]
    invoice = Invoice.objects.create(
        billing_run=run,
        company=run.company,
        freelancer=freelancer,
        period_start=run.period_start,
        company_name=run.company.name,
        billing_email=run.company.billing_email,
        freelancer_name=freelancer.name,
        freelancer_email=freelancer.user.email,
        total=sum(line.amount for line in lines),
    )
    for line in lines:
        line.invoice = invoice
    InvoiceLine.objects.bulk_create(lines)
    return invoice


def send_outstanding_emails(company, period_start: datetime.date) -> bool:
    """Send every invoice email for the month that hasn't gone out yet.

    This covers new invoices and any that failed in an earlier run. Returns
    whether they were all sent.
    """
    outstanding = Invoice.objects.filter(
        Q(company_emailed_at__isnull=True) | Q(freelancer_emailed_at__isnull=True),
        company=company,
        period_start=period_start,
    )
    all_sent = True
    for pk in list(outstanding.values_list('pk', flat=True)):
        with transaction.atomic():
            # Re-checked under a lock so overlapping runs don't both send it.
            invoice = outstanding.select_for_update(skip_locked=True).filter(pk=pk).first()
            if invoice is None:
                continue
            if invoice.company_emailed_at is None:
                invoice.company_emailed_at = _try_send(invoice, invoice.billing_email)
            if invoice.freelancer_emailed_at is None:
                invoice.freelancer_emailed_at = _try_send(invoice, invoice.freelancer_email)
            invoice.save(update_fields=['company_emailed_at', 'freelancer_emailed_at'])
            if not (invoice.company_emailed_at and invoice.freelancer_emailed_at):
                all_sent = False
    return all_sent


def _try_send(invoice, recipient) -> datetime.datetime | None:
    """Return when the email was sent, or None if it failed.

    Failures are logged, not raised: the invoice already exists, and one bad
    address shouldn't stop the other emails.
    """
    try:
        send_invoice_email(invoice, recipient)
    except Exception:
        logger.exception('Failed to send an email for invoice %s', invoice.pk)
        return None
    return timezone.now()
