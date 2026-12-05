from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.imports.services.csv_import import decode_upload, import_transactions_csv
from apps.utils import error_codes
from apps.utils.api.schema import errors
from apps.utils.api.throttling import HeavyThrottleMixin
from apps.utils.exceptions import AppError


class CsvImportSerializer(serializers.Serializer):
    account_id = serializers.IntegerField()
    csv_text = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)
    file = serializers.FileField(required=False)
    skip_duplicates = serializers.BooleanField(required=False, default=True)
    auto_categorize = serializers.BooleanField(required=False, default=False)
    dry_run = serializers.BooleanField(required=False, default=False, help_text="Validate + preview, write nothing")
    category_overrides = serializers.DictField(
        child=serializers.IntegerField(min_value=1, allow_null=True),  # null = import this row uncategorized
        required=False,
        help_text="CSV line number → category id confirmed in the preview",
    )

    def validate_category_overrides(self, value):
        try:
            return {int(line): category_id for line, category_id in value.items()}
        except ValueError as exc:
            raise serializers.ValidationError("Keys must be CSV line numbers.") from exc

    def validate(self, attrs):
        if not attrs.get("file") and not attrs.get("csv_text"):
            raise serializers.ValidationError("Provide csv_text or file.")
        return attrs


class CsvImportErrorSerializer(serializers.Serializer):
    row = serializers.IntegerField()
    code = serializers.CharField()
    message = serializers.CharField()


class CsvImportPreviewRowSerializer(serializers.Serializer):
    row = serializers.IntegerField()
    type = serializers.CharField()
    amount = serializers.CharField()
    occurred_on = serializers.DateField()
    title = serializers.CharField()
    category_id = serializers.IntegerField(allow_null=True)
    category_source = serializers.ChoiceField(choices=["csv", "agent", "user"], allow_null=True)
    confidence = serializers.FloatField(allow_null=True)
    duplicate = serializers.BooleanField()


class CsvImportResultSerializer(serializers.Serializer):
    created = serializers.IntegerField()
    skipped_duplicates = serializers.IntegerField()
    errors = CsvImportErrorSerializer(many=True)
    dry_run = serializers.BooleanField()
    rows = CsvImportPreviewRowSerializer(many=True, help_text="Dry run only: every row with its category")


class CsvImportView(HeavyThrottleMixin, APIView):
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    @extend_schema(
        summary="Import expenses/incomes from CSV into one account",
        request=CsvImportSerializer,
        responses={
            200: CsvImportResultSerializer,
            **errors(400, 401, 404, 429, s400=error_codes.IMPORT_MISSING_COLUMNS, s404=error_codes.ACCOUNT_NOT_FOUND),
        },
    )
    def post(self, request):
        ser = CsvImportSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        upload = data.get("file")
        if upload is not None:
            from django.conf import settings

            if upload.size > settings.IMPORT_MAX_BYTES:
                raise AppError("CSV is too large.", code=error_codes.IMPORT_TOO_LARGE)
            raw = decode_upload(upload.read())
        else:
            raw = data["csv_text"]
        result = import_transactions_csv(
            user=request.user,
            account_id=data["account_id"],
            raw=raw,
            skip_duplicates=data["skip_duplicates"],
            auto_categorize=data["auto_categorize"],
            dry_run=data["dry_run"],
            category_overrides=data.get("category_overrides"),
        )
        return Response(result)
