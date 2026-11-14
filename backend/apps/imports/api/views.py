from drf_spectacular.utils import extend_schema
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import serializers

from apps.imports.services.csv_import import import_transactions_csv


class CsvImportSerializer(serializers.Serializer):
    account_id = serializers.IntegerField()
    csv_text = serializers.CharField(required=False, allow_blank=True)
    file = serializers.FileField(required=False)


class CsvImportView(APIView):
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    @extend_schema(request=CsvImportSerializer, responses={200: dict})
    def post(self, request):
        account_id = int(request.data.get("account_id"))
        if request.FILES.get("file"):
            raw = request.FILES["file"].read().decode("utf-8")
        else:
            raw = request.data.get("csv_text", "")
        result = import_transactions_csv(user=request.user, account_id=account_id, raw=raw)
        return Response(result)
