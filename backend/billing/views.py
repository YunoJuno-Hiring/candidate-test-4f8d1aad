from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Invoice
from .serializers import BillingRunRequestSerializer, InvoiceListSerializer, MonthSerializer
from .services import create_invoices, send_outstanding_emails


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


class InvoiceListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        # Admins see their company's invoices; freelancers see their own.
        user = request.user
        if hasattr(user, 'company_admin'):
            invoices = Invoice.objects.filter(company=user.company_admin.company)
        elif hasattr(user, 'freelancer'):
            invoices = Invoice.objects.filter(freelancer=user.freelancer)
        else:
            return Response(
                {'detail': 'Only company admins and freelancers can view invoices.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = MonthSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        invoices = invoices.filter(period_start=serializer.validated_data['month'])
        return Response(InvoiceListSerializer(invoices, many=True).data)


class InvoiceDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
