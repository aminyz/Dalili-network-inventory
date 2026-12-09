from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet

from .models import Branch


class BootstrapFormMixin:
    """کلاس‌های Bootstrap را روی همه فیلدهای فرم می‌گذارد."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, forms.Select):
                css = "form-select"
            else:
                css = "form-control"
            widget.attrs["class"] = f'{widget.attrs.get("class", "")} {css}'.strip()


class StyledAuthenticationForm(BootstrapFormMixin, AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "نام کاربری"
        self.fields["password"].label = "رمز عبور"
        self.fields["username"].widget.attrs.update({"autofocus": True, "dir": "ltr"})
        self.fields["password"].widget.attrs.update({"dir": "ltr"})


class BranchForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Branch
        fields = ["name", "code", "city", "address", "notes", "is_active"]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 3}),
            "code": forms.TextInput(attrs={"dir": "ltr"}),
        }

    def clean_code(self):
        return self.cleaned_data["code"].strip().lower()

    def clean_name(self):
        return self.cleaned_data["name"].strip()


class BaseInterfaceFormSet(BaseInlineFormSet):
    """فرم‌ست رابط‌های شبکه: در یک ثبت، حداکثر یک رابط می‌تواند «اصلی» باشد."""

    def clean(self):
        super().clean()
        primaries = 0
        for form in self.forms:
            cleaned = getattr(form, "cleaned_data", None)
            if not cleaned or cleaned.get("DELETE"):
                continue
            if cleaned.get("is_primary"):
                primaries += 1
        if primaries > 1:
            raise ValidationError("فقط یک رابط شبکه می‌تواند «رابط اصلی» باشد.")
