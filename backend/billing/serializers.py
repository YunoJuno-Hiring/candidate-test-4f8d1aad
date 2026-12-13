from django.utils import timezone
from rest_framework import serializers


class BillingRunRequestSerializer(serializers.Serializer):
    # Parses "YYYY-MM" to the first day of that month.
    month = serializers.DateField(input_formats=['%Y-%m'])

    def validate_month(self, value):
        # A month can only be invoiced once per freelancer, so billing it early
        # would leave the rest of that month's hours unbilled.
        if value >= timezone.localdate().replace(day=1):
            raise serializers.ValidationError('Only months that have ended can be billed.')
        return value
