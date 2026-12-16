import datetime
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import pytest
from django.contrib.auth.models import User
from django.db import IntegrityError, connection
from django.utils import timezone

from accounts.models import Company, Freelancer
from billing import services
from billing.emails import send_invoice_email
from billing.models import BillingRun, Invoice, InvoiceLine
from contracts.models import Contract, TimesheetEntry

URL = '/api/billing/runs/'
APRIL = datetime.date(2026, 4, 1)


def add_entry(contract, date, hours='8.0', status='approved'):
    return TimesheetEntry.objects.create(
        contract=contract, date=date, hours=Decimal(hours), status=status
    )


@pytest.fixture
def april_entry(active_contract):
    return add_entry(active_contract, datetime.date(2026, 4, 8))


@pytest.fixture
def other_freelancer_contract(northstar):
    user = User.objects.create_user(username='sam@test.test', email='sam@test.test', password='x')
    return Contract.objects.create(
        company=northstar,
        freelancer=Freelancer.objects.create(user=user, name='Sam'),
        daily_rate=Decimal('500.00'),
        start_date=datetime.date(2026, 1, 1),
        end_date=datetime.date(2026, 12, 31),
    )


@pytest.mark.django_db
def test_creates_invoice_and_emails_both_parties(admin_client, admin_user, april_entry, mailoutbox):
    resp = admin_client.post(URL, {'month': '2026-04'})

    run = BillingRun.objects.get()
    assert resp.status_code == 201
    assert resp.data == {'run_id': str(run.pk), 'invoices_generated': 1, 'status': 'completed'}
    assert run.triggered_by == admin_user

    invoice = Invoice.objects.get()
    assert invoice.period_start == APRIL
    assert invoice.total == Decimal('600.00')
    assert invoice.company_emailed_at and invoice.freelancer_emailed_at
    assert [m.to for m in mailoutbox] == [['billing@northstar.test'], ['freelancer@test.test']]
    assert all('Total: £600.00' in m.body for m in mailoutbox)


@pytest.mark.django_db
def test_one_invoice_per_freelancer_across_contracts(
    admin_client, active_contract, other_freelancer_contract, april_entry
):
    # A second, closed contract for the same freelancer at a different rate.
    closed_contract = Contract.objects.create(
        company=active_contract.company,
        freelancer=active_contract.freelancer,
        daily_rate=Decimal('400.00'),
        start_date=datetime.date(2026, 1, 1),
        end_date=datetime.date(2026, 4, 30),
        status='closed',
    )
    add_entry(closed_contract, datetime.date(2026, 4, 9), hours='4.0')
    add_entry(other_freelancer_contract, datetime.date(2026, 4, 9))

    resp = admin_client.post(URL, {'month': '2026-04'})

    assert resp.data['invoices_generated'] == 2
    invoice = Invoice.objects.get(freelancer=active_contract.freelancer)
    assert [line.amount for line in invoice.lines.all()] == [Decimal('600.00'), Decimal('200.00')]
    assert invoice.total == Decimal('800.00')


@pytest.mark.django_db
def test_bills_only_own_approved_entries_in_the_month(admin_client, active_contract, other_contract):
    first = add_entry(active_contract, datetime.date(2026, 4, 1))
    last = add_entry(active_contract, datetime.date(2026, 4, 30))
    add_entry(active_contract, datetime.date(2026, 3, 31))
    add_entry(active_contract, datetime.date(2026, 5, 1))
    for day, status in enumerate(['draft', 'submitted', 'rejected'], start=10):
        add_entry(active_contract, datetime.date(2026, 4, day), status=status)
    add_entry(other_contract, datetime.date(2026, 4, 8))

    admin_client.post(URL, {'month': '2026-04'})

    billed = InvoiceLine.objects.values_list('timesheet_entry', flat=True)
    assert set(billed) == {first.pk, last.pk}


@pytest.mark.django_db
def test_rerun_only_bills_freelancers_not_yet_invoiced(
    admin_client, active_contract, other_freelancer_contract, april_entry, mailoutbox
):
    admin_client.post(URL, {'month': '2026-04'})
    late_entry = add_entry(active_contract, datetime.date(2026, 4, 9))
    add_entry(other_freelancer_contract, datetime.date(2026, 4, 9))
    mailoutbox.clear()

    resp = admin_client.post(URL, {'month': '2026-04'})

    assert resp.data['invoices_generated'] == 1
    assert Invoice.objects.get(freelancer=active_contract.freelancer).total == Decimal('600.00')
    assert not InvoiceLine.objects.filter(timesheet_entry=late_entry).exists()
    assert [m.to for m in mailoutbox] == [['billing@northstar.test'], ['sam@test.test']]


@pytest.mark.django_db
def test_failed_email_keeps_invoice_and_is_retried(
    admin_client, april_entry, mailoutbox, monkeypatch
):
    def fail_for_company(invoice, recipient):
        if recipient == invoice.billing_email:
            raise OSError('SMTP server unavailable')
        send_invoice_email(invoice, recipient)

    monkeypatch.setattr(services, 'send_invoice_email', fail_for_company)
    resp = admin_client.post(URL, {'month': '2026-04'})

    assert resp.status_code == 201
    assert resp.data['status'] == 'completed_with_email_failures'
    invoice = Invoice.objects.get()
    assert invoice.company_emailed_at is None
    assert invoice.freelancer_emailed_at is not None

    monkeypatch.setattr(services, 'send_invoice_email', send_invoice_email)
    mailoutbox.clear()
    resp = admin_client.post(URL, {'month': '2026-04'})

    assert resp.data['invoices_generated'] == 0
    assert resp.data['status'] == 'completed'
    assert [m.to for m in mailoutbox] == [['billing@northstar.test']]


@pytest.mark.django_db
def test_freelancer_without_email_is_reported_as_failure(admin_client, freelancer_user, april_entry):
    freelancer_user.email = ''
    freelancer_user.save()
    resp = admin_client.post(URL, {'month': '2026-04'})
    assert resp.data['status'] == 'completed_with_email_failures'
    assert Invoice.objects.get().freelancer_emailed_at is None


@pytest.mark.django_db
def test_error_part_way_through_creates_and_sends_nothing(
    admin_client, april_entry, other_freelancer_contract, mailoutbox, monkeypatch
):
    add_entry(other_freelancer_contract, datetime.date(2026, 4, 9))
    create_invoice = services._create_invoice

    def fail_on_second(run, freelancer, entries):
        if Invoice.objects.exists():
            raise RuntimeError('boom')
        return create_invoice(run, freelancer, entries)

    monkeypatch.setattr(services, '_create_invoice', fail_on_second)
    with pytest.raises(RuntimeError, match='boom'):
        admin_client.post(URL, {'month': '2026-04'})

    assert not Invoice.objects.exists()
    assert not BillingRun.objects.exists()
    assert mailoutbox == []


def run_twice_at_once(company, user):
    """Bill April from two threads at once. Returns the two finished futures."""
    barrier = Barrier(2)

    def run_billing():
        try:
            barrier.wait(timeout=5)
            run = services.create_invoices(company, APRIL, user)
            services.send_outstanding_emails(company, APRIL)
            return run.invoices.count()
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        return [pool.submit(run_billing) for _ in range(2)]


# These two need real commits, so that each thread can see the other's changes.
@pytest.mark.django_db(transaction=True)
def test_overlapping_runs_invoice_and_email_once(admin_user, northstar, april_entry, mailoutbox):
    runs = run_twice_at_once(northstar, admin_user)

    assert sorted(run.result() for run in runs) == [0, 1]
    assert len(mailoutbox) == 2


@pytest.mark.django_db(transaction=True)
def test_unique_constraint_stops_duplicates_without_company_lock(
    admin_user, northstar, april_entry, mailoutbox, monkeypatch
):
    # Shows that the lock is what lets overlapping runs both succeed, and that
    # the database still refuses a duplicate invoice if the lock is ever lost.
    both_started = Barrier(2)

    def get_without_lock(**kwargs):
        both_started.wait(timeout=5)
        return Company.objects.all()

    monkeypatch.setattr(Company.objects, 'select_for_update', get_without_lock)
    runs = run_twice_at_once(northstar, admin_user)

    errors = [run.exception() for run in runs if run.exception()]
    assert len(errors) == 1
    assert isinstance(errors[0], IntegrityError)
    assert 'unique_invoice_per_company_freelancer_month' in str(errors[0])
    assert Invoice.objects.count() == 1
    assert len(mailoutbox) == 2


@pytest.mark.django_db
@pytest.mark.parametrize('body', [{}, {'month': ''}, {'month': '2026-13'}, {'month': '2026-04-01'}])
def test_invalid_month_rejected(admin_client, body):
    resp = admin_client.post(URL, body)
    assert resp.status_code == 400
    assert 'month' in resp.data


@pytest.mark.django_db
def test_month_that_has_not_ended_rejected(admin_client):
    resp = admin_client.post(URL, {'month': f'{timezone.localdate():%Y-%m}'})
    assert resp.status_code == 400
    assert not BillingRun.objects.exists()


@pytest.mark.django_db
def test_freelancer_cannot_run_billing(freelancer_client, april_entry):
    resp = freelancer_client.post(URL, {'month': '2026-04'})
    assert resp.status_code == 403
    assert not Invoice.objects.exists()


@pytest.mark.django_db
def test_run_billing_requires_auth(api_client):
    assert api_client.post(URL, {'month': '2026-04'}).status_code == 401
