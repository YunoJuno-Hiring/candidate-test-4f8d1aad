import datetime
from decimal import Decimal

import pytest
from django.contrib.auth.models import User

from accounts.models import Freelancer
from billing.models import BillingRun, Invoice


@pytest.fixture
def other_freelancer():
    user = User.objects.create_user(username='sam@test.test', email='sam@test.test', password='x')
    return Freelancer.objects.create(user=user, name='Sam')


@pytest.fixture
def make_invoice(freelancer_user):
    def make(company, freelancer=freelancer_user.freelancer, period_start=datetime.date(2026, 4, 1)):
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
