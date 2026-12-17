from django.contrib import admin
from .models import PlanUpload, Sample
@admin.register(PlanUpload)
class PlanUploadAdmin(admin.ModelAdmin):
    list_display=('original_name','status','uploaded_at','uploaded_by','sheet_count','location_count','sample_count')
    list_filter=('status','uploaded_at')
    readonly_fields=('uploaded_at','uploaded_by','sheet_count','location_count','sample_count','notes')
@admin.register(Sample)
class SampleAdmin(admin.ModelAdmin):
    list_display=('sample_date','province','lab','location','test','sample_type')
    list_filter=('sample_date','province','lab','sample_type')
    search_fields=('location','test','lims')
from .models import AuditEvent
@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display=('created_at','actor','action','object_name')
    list_filter=('action','created_at')
    search_fields=('object_name','actor__username')
    readonly_fields=('actor','action','object_name','created_at','details')
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
