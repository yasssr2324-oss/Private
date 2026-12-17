from django import forms
class ExcelUploadForm(forms.Form):
    plan_file=forms.FileField()
