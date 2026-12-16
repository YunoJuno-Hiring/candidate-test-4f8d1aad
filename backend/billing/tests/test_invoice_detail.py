import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User

from billing.models import InvoiceLine
from contracts.models import TimesheetEntry


def url(pk):
    return f'/api/invoices/{pk}/'


@pytest.mark.django_db
def test_returns_invoice_with_lines_as_billed(
    admin_client, make_invoice, northstar, active_contract
):
    invoice = make_invoice(northstar)
    entry = TimesheetEntry.objects.create(
        contract=active_contract,
        date=datetime.date(2026, 4, 8),
        hours=Decimal('8.00'),
        status=TimesheetEntry.STATUS_APPROVED,
    )
    InvoiceLine.objects.create(
        invoice=invoice,
        timesheet_entry=entry,
        date=entry.date,
        hours=entry.hours,
        daily_rate=active_contract.daily_rate,
        amount=Decimal('600.00'),
    )
    # Edits after billing must not show up on the invoice.
    entry.hours = Decimal('2.00')
    entry.save()

    resp = admin_client.get(url(invoice.pk))

    assert resp.status_code == 200
    data = resp.json()
    assert data.pop('created_at')
    assert data == {
        'id': invoice.pk,
        'company_name': 'NorthStar Consulting',
        'freelancer_name': 'Test Freelancer',
        'period_start': '2026-04-01',
        'total': '600.00',
        'lines': [
            {'date': '2026-04-08', 'hours': '8.00', 'daily_rate': '600.00', 'amount': '600.00'},
        ],
    }


@pytest.mark.django_db
def test_admin_cannot_see_another_companys_invoice(admin_client, make_invoice, meridian):
    assert admin_client.get(url(make_invoice(meridian).pk)).status_code == 404


@pytest.mark.django_db
def test_freelancer_can_see_own_invoice(freelancer_client, make_invoice, northstar):
    invoice = make_invoice(northstar)
    resp = freelancer_client.get(url(invoice.pk))
    assert resp.status_code == 200
    assert resp.json()['id'] == invoice.pk


@pytest.mark.django_db
def test_freelancer_cannot_see_another_freelancers_invoice(
    freelancer_client, make_invoice, northstar, other_freelancer
):
    invoice = make_invoice(northstar, other_freelancer)
    assert freelancer_client.get(url(invoice.pk)).status_code == 404


@pytest.mark.django_db
def test_unknown_invoice_not_found(admin_client):
    assert admin_client.get(url(999999)).status_code == 404


@pytest.mark.django_db
def test_user_without_a_role_forbidden(api_client, make_invoice, northstar):
    api_client.force_authenticate(User.objects.create_user(username='norole'))
    assert api_client.get(url(make_invoice(northstar).pk)).status_code == 403


@pytest.mark.django_db
def test_requires_auth(api_client, make_invoice, northstar):
    assert api_client.get(url(make_invoice(northstar).pk)).status_code == 401
