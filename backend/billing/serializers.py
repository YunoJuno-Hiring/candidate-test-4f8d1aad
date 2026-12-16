from django.utils import timezone
from rest_framework import serializers

from billing.models import Invoice, InvoiceLine


class MonthSerializer(serializers.Serializer):
    # Parses "YYYY-MM" to the first day of that month.
    month = serializers.DateField(input_formats=['%Y-%m'])


class BillingRunRequestSerializer(MonthSerializer):
    def validate_month(self, value):
        # A month can only be invoiced once per freelancer, so billing it early
        # would leave the rest of that month's hours unbilled.
        if value >= timezone.localdate().replace(day=1):
            raise serializers.ValidationError('Only months that have ended can be billed.')
        return value


class InvoiceListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invoice
        fields = ['id', 'company_name', 'freelancer_name', 'period_start', 'total', 'created_at']


class InvoiceLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceLine
        fields = ['date', 'hours', 'daily_rate', 'amount']


class InvoiceDetailSerializer(InvoiceListSerializer):
    lines = InvoiceLineSerializer(many=True, read_only=True)

    class Meta(InvoiceListSerializer.Meta):
        fields = [*InvoiceListSerializer.Meta.fields, 'lines']
