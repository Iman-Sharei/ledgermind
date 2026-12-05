from rest_framework import serializers

from apps.dues.models import Reminder


class ReminderSerializer(serializers.ModelSerializer):
    class Meta:
        model = Reminder
        fields = ("id", "title", "due_at", "is_done", "note", "source_type", "source_id", "created_at")
        read_only_fields = fields


class ReminderCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    due_at = serializers.DateTimeField()
    note = serializers.CharField(required=False, allow_blank=True)
    is_done = serializers.BooleanField(required=False, default=False)


class ReminderUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200, required=False)
    due_at = serializers.DateTimeField(required=False)
    note = serializers.CharField(required=False, allow_blank=True)
    is_done = serializers.BooleanField(required=False)


class ReminderListQuerySerializer(serializers.Serializer):
    is_done = serializers.BooleanField(required=False, allow_null=True, default=None)


class ReminderGenerateResultSerializer(serializers.Serializer):
    created = serializers.IntegerField()
