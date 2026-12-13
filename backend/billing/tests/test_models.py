import datetime
from decimal import Decimal

import pytest
from django.db import IntegrityError
from django.db.models import ProtectedError

from billing.models import BillingRun, Invoice, InvoiceLine, calculate_line_amount
from contracts.models import TimesheetEntry

APRIL = datetime.date(2026, 4, 1)
MAY = datetime.date(2026, 5, 1)


@pytest.fixture
def make_invoice(admin_user):
    def _make_invoice(contract, period_start=APRIL):
        # The run always uses a valid month, so a bad period_start can only
        # be rejected by the invoice itself.
        run = BillingRun.objects.create(
            company=contract.company, period_start=APRIL, triggered_by=admin_user
        )
        return Invoice.objects.create(
            billing_run=run,
            company=contract.company,
            freelancer=contract.freelancer,
            period_start=period_start,
            company_name=contract.company.name,
            billing_email=contract.company.billing_email,
            freelancer_name=contract.freelancer.name,
            freelancer_email=contract.freelancer.user.email,
            total=Decimal('600.00'),
        )
    return _make_invoice


@pytest.fixture
def approved_entry(active_contract):
    return TimesheetEntry.objects.create(
        contract=active_contract,
        date=datetime.date(2026, 4, 8),
        hours=Decimal('8.0'),
        status=TimesheetEntry.STATUS_APPROVED,
    )


def add_line(invoice, entry):
    return InvoiceLine.objects.create(
        invoice=invoice,
        timesheet_entry=entry,
        date=entry.date,
        hours=entry.hours,
        daily_rate=entry.contract.daily_rate,
        amount=calculate_line_amount(entry.hours, entry.contract.daily_rate),
    )


@pytest.mark.parametrize('hours, daily_rate, expected', [
    ('8', '600.00', '600.00'),
    ('7.5', '600.00', '562.50'),
    ('1', '500.04', '62.51'),  # 62.505 rounds up; banker's rounding would give 62.50
])
def test_line_amount(hours, daily_rate, expected):
    assert calculate_line_amount(Decimal(hours), Decimal(daily_rate)) == Decimal(expected)


@pytest.mark.django_db
def test_only_one_invoice_per_company_freelancer_month(make_invoice, active_contract):
    make_invoice(active_contract)
    with pytest.raises(IntegrityError, match='unique_invoice_per_company_freelancer_month'):
        make_invoice(active_contract)


@pytest.mark.django_db
def test_other_months_and_companies_can_be_invoiced(make_invoice, active_contract, other_contract):
    make_invoice(active_contract)
    make_invoice(active_contract, period_start=MAY)
    make_invoice(other_contract)
    assert Invoice.objects.count() == 3


@pytest.mark.django_db
def test_invoice_period_must_start_on_first_of_month(make_invoice, active_contract):
    with pytest.raises(IntegrityError, match='invoice_period_starts_on_first'):
        make_invoice(active_contract, period_start=datetime.date(2026, 4, 2))


@pytest.mark.django_db
def test_billing_run_period_must_start_on_first_of_month(northstar, admin_user):
    with pytest.raises(IntegrityError, match='billing_run_period_starts_on_first'):
        BillingRun.objects.create(
            company=northstar, period_start=datetime.date(2026, 4, 2), triggered_by=admin_user
        )


@pytest.mark.django_db
def test_entry_cannot_be_billed_twice(make_invoice, active_contract, approved_entry):
    add_line(make_invoice(active_contract), approved_entry)
    may_invoice = make_invoice(active_contract, period_start=MAY)
    with pytest.raises(IntegrityError, match='timesheet_entry_id'):
        add_line(may_invoice, approved_entry)


@pytest.mark.django_db
def test_invoiced_records_cannot_be_deleted(make_invoice, active_contract, approved_entry):
    add_line(make_invoice(active_contract), approved_entry)
    for record in (approved_entry, active_contract, active_contract.freelancer, active_contract.company):
        with pytest.raises(ProtectedError):
            record.delete()


@pytest.mark.django_db
def test_invoice_unaffected_by_later_changes(make_invoice, active_contract, approved_entry):
    invoice = make_invoice(active_contract)
    line = add_line(invoice, approved_entry)

    active_contract.daily_rate = Decimal('999.00')
    active_contract.save()
    approved_entry.hours = Decimal('1.0')
    approved_entry.save()
    active_contract.company.billing_email = 'changed@northstar.test'
    active_contract.company.save()

    line.refresh_from_db()
    invoice.refresh_from_db()
    assert (line.hours, line.daily_rate, line.amount) == (Decimal('8'), Decimal('600'), Decimal('600'))
    assert invoice.billing_email == 'billing@northstar.test'
