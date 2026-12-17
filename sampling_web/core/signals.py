from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from .models import AuditEvent
@receiver(user_logged_in)
def audit_login(sender, request, user, **kwargs):
    AuditEvent.objects.create(actor=user,action='LOGIN',object_name=user.username)
