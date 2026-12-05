from rest_framework import serializers

from apps.dues.models import Note


class NoteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Note
        fields = ("id", "title", "body", "occurred_on", "reminder_on", "created_at")
        read_only_fields = fields


class NoteListQuerySerializer(serializers.Serializer):
    q = serializers.CharField(required=False, max_length=100, help_text="Search title and body")


class NoteCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    body = serializers.CharField(required=False, allow_blank=True)
    occurred_on = serializers.DateField()
    reminder_on = serializers.DateField(required=False, allow_null=True)


class NoteUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200, required=False)
    body = serializers.CharField(required=False, allow_blank=True)
    occurred_on = serializers.DateField(required=False)
    reminder_on = serializers.DateField(required=False, allow_null=True, help_text="null clears the reminder")
