import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from accounts.models import Freelancer
from billing.models import BillingRun, Invoice

URL = '/api/invoices/'
MARCH = datetime.date(2026, 3, 1)
APRIL = datetime.date(2026, 4, 1)


@pytest.fixture
def other_freelancer():
    user = User.objects.create_user(username='sam@test.test', email='sam@test.test', password='x')
    return Freelancer.objects.create(user=user, name='Sam')


@pytest.fixture
def make_invoice(freelancer_user):
    def make(company, freelancer=freelancer_user.freelancer, period_start=APRIL):
        run = BillingRun.objects.create(
            company=company, period_start=period_start, triggered_by=freelancer_user
        )
        return Invoice.objects.create(
            billing_run=run,
            company=company,
            freelancer=freelancer,
            period_start=period_start,
            company_name=company.name,
            billing_email=company.billing_email,
            freelancer_name=freelancer.name,
            freelancer_email=freelancer.user.email,
            total=Decimal('600.00'),
        )

    return make


def get_ids(client, month='2026-04'):
    resp = client.get(URL, {'month': month})
    assert resp.status_code == 200
    return {invoice['id'] for invoice in resp.json()}


@pytest.mark.django_db
def test_admin_sees_only_own_company_invoices(
    admin_client, make_invoice, northstar, meridian, other_freelancer
):
    own = {make_invoice(northstar).pk, make_invoice(northstar, other_freelancer).pk}
    make_invoice(meridian)
    assert get_ids(admin_client) == own


@pytest.mark.django_db
def test_freelancer_sees_only_own_invoices(
    freelancer_client, make_invoice, northstar, meridian, other_freelancer
):
    own = {make_invoice(northstar).pk, make_invoice(meridian).pk}
    make_invoice(northstar, other_freelancer)
    assert get_ids(freelancer_client) == own


@pytest.mark.django_db
def test_query_params_cannot_widen_access(admin_client, make_invoice, meridian):
    invoice = make_invoice(meridian)
    resp = admin_client.get(URL, {
        'month': '2026-04', 'company': meridian.pk, 'freelancer': invoice.freelancer.pk,
    })
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.django_db
def test_filters_by_month(admin_client, make_invoice, northstar):
    march = make_invoice(northstar, period_start=MARCH)
    april = make_invoice(northstar)
    assert get_ids(admin_client, '2026-03') == {march.pk}
    assert get_ids(admin_client, '2026-04') == {april.pk}


@pytest.mark.django_db
def test_response_fields(admin_client, make_invoice, northstar):
    invoice = make_invoice(northstar)
    [item] = admin_client.get(URL, {'month': '2026-04'}).json()
    assert item.pop('created_at')
    assert item == {
        'id': invoice.pk,
        'company_name': 'NorthStar Consulting',
        'freelancer_name': 'Test Freelancer',
        'period_start': '2026-04-01',
        'total': '600.00',
    }


@pytest.mark.django_db
def test_current_month_returns_empty_list(admin_client):
    # It can't be billed yet, but the Billing page can still ask for it.
    resp = admin_client.get(URL, {'month': f'{timezone.localdate():%Y-%m}'})
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.django_db
@pytest.mark.parametrize('params', [{}, {'month': ''}, {'month': '2026-13'}, {'month': 'april'}])
def test_missing_or_invalid_month_rejected(admin_client, params):
    resp = admin_client.get(URL, params)
    assert resp.status_code == 400
    assert 'month' in resp.json()


@pytest.mark.django_db
def test_user_without_a_role_forbidden(api_client):
    api_client.force_authenticate(User.objects.create_user(username='norole'))
    assert api_client.get(URL, {'month': '2026-04'}).status_code == 403


@pytest.mark.django_db
def test_requires_auth(api_client):
    assert api_client.get(URL, {'month': '2026-04'}).status_code == 401
