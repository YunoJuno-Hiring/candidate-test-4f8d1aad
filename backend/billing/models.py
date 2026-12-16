# Billing models live here.
#
# Task B implements the monthly billing run: one Invoice per
# Company × Freelancer × month, idempotent, delivered via email.
# The Invoice model (and any line-item model) belongs in this file.

from decimal import ROUND_HALF_UP, Decimal

from django.contrib.auth.models import User
from django.db import models

from accounts.models import Company, Freelancer
from contracts.models import TimesheetEntry

# Contracts hold a daily rate but timesheets are logged in hours.
# The frontend's contract estimate assumes the same 8-hour day.
HOURS_PER_DAY = Decimal('8')


def calculate_line_amount(hours: Decimal, daily_rate: Decimal) -> Decimal:
    """Cost of the given hours at a daily rate, rounded half-up to the penny."""
    return (hours * daily_rate / HOURS_PER_DAY).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


class BillingRun(models.Model):
    """One request to bill a company for a month. A month can be run more than once."""

    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name='billing_runs')
    period_start = models.DateField(help_text='First day of the month being billed.')
    triggered_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='billing_runs')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(period_start__day=1),
                name='billing_run_period_starts_on_first',
            ),
        ]

    def __str__(self):
        return f'{self.company.name} — {self.period_start:%Y-%m}'


class Invoice(models.Model):
    """What a company owes one freelancer for one month, across all their contracts.

    Names, emails and amounts are copied when the invoice is created, so later
    changes to profiles, contracts or timesheets don't alter an issued invoice.
    """

    billing_run = models.ForeignKey(BillingRun, on_delete=models.PROTECT, related_name='invoices')
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name='invoices')
    freelancer = models.ForeignKey(Freelancer, on_delete=models.PROTECT, related_name='invoices')
    period_start = models.DateField(help_text='First day of the month being billed.')

    company_name = models.CharField(max_length=255)
    billing_email = models.EmailField()
    freelancer_name = models.CharField(max_length=255)
    freelancer_email = models.EmailField()

    total = models.DecimalField(max_digits=14, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    # Null means not sent yet. Tracked per recipient so that a retry only
    # emails whoever was missed.
    company_emailed_at = models.DateTimeField(null=True, blank=True)
    freelancer_emailed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-period_start', 'freelancer_name']
        constraints = [
            models.UniqueConstraint(
                fields=['company', 'freelancer', 'period_start'],
                name='unique_invoice_per_company_freelancer_month',
            ),
            # Without this, two dates in the same month would get past the
            # unique constraint above.
            models.CheckConstraint(
                condition=models.Q(period_start__day=1),
                name='invoice_period_starts_on_first',
            ),
        ]

    def __str__(self):
        return f'{self.freelancer_name} @ {self.company_name} — {self.period_start:%Y-%m}'


class InvoiceLine(models.Model):
    """One billed timesheet entry, with its hours and rate as they were when invoiced."""

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='lines')
    # One-to-one, so the database refuses to bill the same entry twice.
    timesheet_entry = models.OneToOneField(
        TimesheetEntry, on_delete=models.PROTECT, related_name='invoice_line'
    )
    date = models.DateField()
    hours = models.DecimalField(max_digits=5, decimal_places=2)
    daily_rate = models.DecimalField(max_digits=8, decimal_places=2)
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ['date', 'id']

    def __str__(self):
        return f'{self.date} — {self.hours}h, £{self.amount}'
