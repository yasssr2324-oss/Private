from django.conf import settings
from django.db import models
class PlanUpload(models.Model):
    original_name=models.CharField(max_length=255)
    uploaded_at=models.DateTimeField(auto_now_add=True)
    uploaded_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    status=models.CharField(max_length=12,choices=[('DRAFT','Draft'),('PUBLISHED','Published'),('ARCHIVED','Archived')],default='DRAFT')
    sheet_count=models.PositiveIntegerField(default=0)
    sample_count=models.PositiveIntegerField(default=0)
    location_count=models.PositiveIntegerField(default=0)
    plan_period=models.CharField(max_length=7,blank=True)
    date_start=models.DateField(null=True,blank=True)
    date_end=models.DateField(null=True,blank=True)
    notes=models.JSONField(default=list,blank=True)
    file=models.FileField(upload_to='plans/%Y/%m/', max_length=500)
    class Meta: ordering=['-uploaded_at']
    def __str__(self): return f'{self.original_name} ({self.status})'
class Sample(models.Model):
    plan=models.ForeignKey(PlanUpload,on_delete=models.CASCADE,related_name='samples')
    sample_date=models.DateField(db_index=True)
    province=models.CharField(max_length=40,blank=True,db_index=True)
    lab=models.CharField(max_length=100,blank=True,db_index=True)
    sheet=models.CharField(max_length=100,blank=True)
    location=models.CharField(max_length=255,db_index=True)
    test=models.CharField(max_length=255)
    lims=models.CharField(max_length=100,blank=True)
    sample_type=models.CharField(max_length=10,blank=True,db_index=True)
    latitude=models.FloatField(null=True,blank=True)
    longitude=models.FloatField(null=True,blank=True)
    coordinate_status=models.CharField(max_length=20,blank=True)
    class Meta:
        ordering=['province','location','test']
        indexes=[models.Index(fields=['sample_date','lab'],name='sample_date_lab_idx'),models.Index(fields=['sample_date','province'],name='sample_date_prov_idx')]
    def __str__(self): return f'{self.sample_date} - {self.location} - {self.test}'

class AuditEvent(models.Model):
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    action=models.CharField(max_length=40)
    object_name=models.CharField(max_length=255,blank=True)
    created_at=models.DateTimeField(auto_now_add=True,db_index=True)
    details=models.JSONField(default=dict,blank=True)
    class Meta: ordering=['-created_at']
    def __str__(self): return f'{self.created_at} {self.action} {self.object_name}'
