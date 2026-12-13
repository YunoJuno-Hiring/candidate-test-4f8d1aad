from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from billing.models import Invoice
from billing.serializers import (
    BillingRunRequestSerializer,
    InvoiceDetailSerializer,
    InvoiceListSerializer,
    MonthSerializer,
)
from billing.services import create_invoices, send_outstanding_emails


class BillingRunView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not hasattr(request.user, 'company_admin'):
            return Response(
                {'detail': 'Only company admins can run billing.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = BillingRunRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        period_start = serializer.validated_data['month']

        company = request.user.company_admin.company
        run = create_invoices(company, period_start, triggered_by=request.user)
        all_sent = send_outstanding_emails(company, period_start)

        return Response({
            'run_id': str(run.pk),
            'invoices_generated': run.invoices.count(),
            'status': 'completed' if all_sent else 'completed_with_email_failures',
        }, status=status.HTTP_201_CREATED)


def get_visible_invoices(user):
    """Admins see their company's invoices; freelancers see their own."""
    if hasattr(user, 'company_admin'):
        return Invoice.objects.filter(company=user.company_admin.company)
    if hasattr(user, 'freelancer'):
        return Invoice.objects.filter(freelancer=user.freelancer)
    raise PermissionDenied('Only company admins and freelancers can view their associated invoices.')


class InvoiceListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        invoices = get_visible_invoices(request.user)

        serializer = MonthSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        invoices = invoices.filter(period_start=serializer.validated_data['month'])
        return Response(InvoiceListSerializer(invoices, many=True).data)


class InvoiceDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        # Someone else's invoice is a 404, so its existence isn't revealed.
        invoice = get_object_or_404(get_visible_invoices(request.user), pk=pk)
        return Response(InvoiceDetailSerializer(invoice).data)
