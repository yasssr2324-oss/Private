from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    initial = True
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(
            name='PlanUpload',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('original_name', models.CharField(max_length=255)),
                ('uploaded_at', models.DateTimeField(auto_now_add=True)),
                ('status', models.CharField(choices=[('DRAFT','Draft'),('PUBLISHED','Published'),('ARCHIVED','Archived')],default='DRAFT',max_length=12)),
                ('sheet_count', models.PositiveIntegerField(default=0)),
                ('sample_count', models.PositiveIntegerField(default=0)),
                ('location_count', models.PositiveIntegerField(default=0)),
                ('plan_period', models.CharField(blank=True,max_length=7)),
                ('date_start', models.DateField(blank=True,null=True)),
                ('date_end', models.DateField(blank=True,null=True)),
                ('notes', models.JSONField(blank=True,default=list)),
                ('file', models.FileField(max_length=500,upload_to='plans/%Y/%m/')),
                ('uploaded_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering':['-uploaded_at']},
        ),
        migrations.CreateModel(
            name='Sample',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('sample_date', models.DateField(db_index=True)),
                ('province', models.CharField(blank=True,db_index=True,max_length=40)),
                ('lab', models.CharField(blank=True,db_index=True,max_length=100)),
                ('sheet', models.CharField(blank=True,max_length=100)),
                ('location', models.CharField(db_index=True,max_length=255)),
                ('test', models.CharField(max_length=255)),
                ('lims', models.CharField(blank=True,max_length=100)),
                ('sample_type', models.CharField(blank=True,db_index=True,max_length=10)),
                ('latitude', models.FloatField(blank=True,null=True)),
                ('longitude', models.FloatField(blank=True,null=True)),
                ('coordinate_status', models.CharField(blank=True,max_length=20)),
                ('plan', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name='samples',to='core.planupload')),
            ],
            options={'ordering':['province','location','test']},
        ),
        migrations.CreateModel(
            name='AuditEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
                ('action', models.CharField(max_length=40)),
                ('object_name', models.CharField(blank=True,max_length=255)),
                ('created_at', models.DateTimeField(auto_now_add=True,db_index=True)),
                ('details', models.JSONField(blank=True,default=dict)),
                ('actor', models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,to=settings.AUTH_USER_MODEL)),
            ],
            options={'ordering':['-created_at']},
        ),
        migrations.AddIndex(model_name='sample',index=models.Index(fields=['sample_date','lab'],name='sample_date_lab_idx')),
        migrations.AddIndex(model_name='sample',index=models.Index(fields=['sample_date','province'],name='sample_date_prov_idx')),
    ]
