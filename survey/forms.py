import base64
import io
import re

from PIL import Image
from django import forms
from django.utils.translation import gettext_lazy as _
from django.contrib.contenttypes.models import ContentType
from django.contrib.auth.forms import UserCreationForm
from polymorphic.formsets import polymorphic_inlineformset_factory, PolymorphicFormSetChild
from . import models

class CustomUserCreationForm(UserCreationForm):
    class Meta:
        model = models.CustomUser
        fields = ("username",)
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Remove the confusing help text about 150 characters
        self.fields['username'].help_text = ''

LOGO_MAX_UPLOAD = 2 * 1024 * 1024
LOGO_MAX_SIZE = (480, 160)


def _logo_to_data_uri(upload):
    """Re-encode an uploaded picture as a small PNG data URI (raises ValidationError)."""
    if upload.size > LOGO_MAX_UPLOAD:
        raise forms.ValidationError(_("The logo must be smaller than 2 MB."))
    try:
        image = Image.open(upload)
        if image.width * image.height > 40_000_000:
            raise ValueError("image too large")
        image = image.convert("RGBA")
    except Exception:
        raise forms.ValidationError(_("The logo must be a PNG, JPG or WebP picture."))
    image.thumbnail(LOGO_MAX_SIZE)
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


class SurveyForm(forms.ModelForm):
    logo_file = forms.FileField(
        required=False, label=_("Logo"),
        widget=forms.FileInput(attrs={'class': 'file-input file-input-sm w-full', 'accept': 'image/png,image/jpeg,image/webp'}))
    remove_logo = forms.BooleanField(required=False, widget=forms.HiddenInput())

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        # The model default applies when the field is not posted.
        self.fields['display_mode'].required = False

    def clean_title(self):
        title = self.cleaned_data.get('title')
        if self.user:
            qs = models.Survey.objects.filter(created_by=self.user, title__iexact=title)
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError(_("You already have a survey with this title."))
        return title

    def clean_display_mode(self):
        return self.cleaned_data.get('display_mode') or self.instance.display_mode

    def clean_brand_color(self):
        color = (self.cleaned_data.get('brand_color') or '').strip().lower()
        if color and not re.fullmatch(r'#[0-9a-f]{6}', color):
            raise forms.ValidationError(_("Choose a valid color."))
        return color

    def clean_logo_file(self):
        upload = self.cleaned_data.get('logo_file')
        return _logo_to_data_uri(upload) if upload else None

    def _post_clean(self):
        super()._post_clean()
        if self.cleaned_data.get('logo_file'):
            self.instance.logo = self.cleaned_data['logo_file']
        elif self.cleaned_data.get('remove_logo'):
            self.instance.logo = ''

    class Meta:
        model = models.Survey
        fields = ['title', 'description', 'shuffle_questions', 'anonymous_responses', 'limit_one_response',
                  'display_mode', 'brand_color']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'cover-title', 'placeholder': _('Survey title'), 'autocomplete': 'off'}),
            'description': forms.Textarea(attrs={'class': 'cover-description', 'rows': 2, 'placeholder': _('Description (optional)')}),
            'shuffle_questions': forms.CheckboxInput(attrs={'class': 'toggle toggle-primary'}),
            'anonymous_responses': forms.CheckboxInput(attrs={'class': 'toggle toggle-primary'}),
            'limit_one_response': forms.CheckboxInput(attrs={'class': 'toggle toggle-primary'}),
            'display_mode': forms.RadioSelect(),
            'brand_color': forms.HiddenInput(),
        }


def _clean_list(form, name, too_few):
    """Validate a list of options: at least two, none empty, none repeated."""
    items = form.cleaned_data.get(name)
    items = [str(item).strip() for item in items] if isinstance(items, list) else []
    form.cleaned_data[name] = items
    if name in form.errors:
        return items
    if any(not item for item in items):
        form.add_error(name, _("Empty items are not allowed."))
    elif len(items) < 2:
        form.add_error(name, too_few)
    else:
        seen = set()
        for item in items:
            if item.casefold() in seen:
                form.add_error(name, _("This choice is repeated: {x}").replace('{x}', item))
                break
            seen.add(item.casefold())
    return items


class BaseQuestionForm(forms.ModelForm):
    question_type = forms.CharField(widget=forms.HiddenInput())
    polymorphic_ctype = forms.IntegerField(widget=forms.HiddenInput())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ('options', 'rows', 'columns'):
            if name in self.fields:
                self.fields[name].required = False  # clean() gives a clearer message
        self.initial['polymorphic_ctype'] = ContentType.objects.get_for_model(self._meta.model).id
        if self.instance and self.instance.pk:
            # English key used by templates/JS (language independent, defined on the model)
            mapped_key = getattr(self.instance, 'ENGLISH_NAME', self.instance.__class__.__name__)
            
            self.initial['question_type'] = mapped_key

    class Meta:
        model = models.Question
        fields = ['label', 'helper_text', 'required', 'position']
        widgets = {
            'label': forms.TextInput(attrs={'class': 'q-label input w-full', 'placeholder': _('Enter the label of the question')}),
            'helper_text': forms.TextInput(attrs={'class': 'input input-sm w-full', 'placeholder': _('Enter the helper text of the question')}),
            'required': forms.CheckboxInput(attrs={'class': 'toggle toggle-sm toggle-primary'}),
            'position': forms.HiddenInput(),
        }
        labels = {
            'label': _('Label'),
            'helper_text': _('Helper Text'),
            'required': _('Required'),
        }
       
class MultiChoiceQuestionForm(BaseQuestionForm):
    class Meta(BaseQuestionForm.Meta):
        model = models.MultiChoiceQuestion
        fields = BaseQuestionForm.Meta.fields +  [ 'options', 'allow_multiple', 'randomize_options', 'the_minimum_number_of_options_to_be_selected']
        widgets = {
            **BaseQuestionForm.Meta.widgets,
            'options': forms.HiddenInput(),
            'allow_multiple': forms.CheckboxInput(attrs={'class': 'toggle toggle-sm toggle-primary'}),
            'randomize_options': forms.CheckboxInput(attrs={'class': 'toggle toggle-sm toggle-primary'}),
            'the_minimum_number_of_options_to_be_selected': forms.NumberInput(attrs={'class': 'input input-sm w-full', 
                                                                                    'placeholder': _('Enter the minimum number of options to be selected')}),
        }
        labels = {
            'options': _('Options'),
            'allow_multiple': _('Allow Multiple Selections'),
            'randomize_options': _('Randomize Options'),
            'the_minimum_number_of_options_to_be_selected': _('Minimum Options Required'),
        }
    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('DELETE'):
            return cleaned_data
        options = _clean_list(self, 'options', _("Add at least two options."))

        name = 'the_minimum_number_of_options_to_be_selected'
        if not cleaned_data.get('allow_multiple'):
            # The field is not even shown for a single choice.
            self.errors.pop(name, None)
            cleaned_data[name] = 1
        elif name in cleaned_data and len(options) > 1 and not 1 <= cleaned_data[name] <= len(options):
            self.add_error(name, _("The minimum number of choices must be between 1 and {x}.").replace('{x}', str(len(options))))
        return cleaned_data


class LikertQuestionForm(BaseQuestionForm):
    class Meta(BaseQuestionForm.Meta):
        model = models.LikertQuestion
        fields = BaseQuestionForm.Meta.fields + ['options']
        widgets = {
            **BaseQuestionForm.Meta.widgets,
            'options': forms.HiddenInput(), # This will be handled by JS
        }

    def clean(self):
        cleaned_data = super().clean()
        if not cleaned_data.get('DELETE'):
            _clean_list(self, 'options', _("Add at least two options."))
        return cleaned_data


class MatrixQuestionForm(BaseQuestionForm):
    class Meta(BaseQuestionForm.Meta):
        model = models.MatrixQuestion
        fields = BaseQuestionForm.Meta.fields + ['rows', 'columns']
        widgets = {
            **BaseQuestionForm.Meta.widgets,
            'rows': forms.HiddenInput(),    
            'columns': forms.HiddenInput(),  
        }

    def clean(self):
        cleaned_data = super().clean()
        if not cleaned_data.get('DELETE'):
            _clean_list(self, 'rows', _("Add at least two items to evaluate."))
            _clean_list(self, 'columns', _("Add at least two steps to the scale."))
        return cleaned_data


class RatingQuestionForm(BaseQuestionForm):
    class Meta(BaseQuestionForm.Meta):
        model = models.RatingQuestion
        fields = BaseQuestionForm.Meta.fields + ['range_min', 'range_max', 'min_label', 'max_label']
        widgets = {
            **BaseQuestionForm.Meta.widgets,
            'range_min': forms.NumberInput(attrs={
                'class': 'input input-sm w-full text-center',
                'min': '0', 'max': '20', 
            }),
            'range_max': forms.NumberInput(attrs={
                'class': 'input input-sm w-full text-center',
                'min': '2', 'max': '20', 
            }),
            'min_label': forms.TextInput(attrs={
                'class': 'input input-sm w-full',
                'placeholder': _('e.g. Poor')
            }),
            'max_label': forms.TextInput(attrs={
                'class': 'input input-sm w-full',
                'placeholder': _('e.g. Excellent')
            }),
        }
        labels = {
            'range_min': _('Range Minimum'),
            'range_max': _('Range Maximum'),
            'min_label': _('Minimum Label'),
            'max_label': _('Maximum Label'),
        }

    def clean(self):
        cleaned_data = super().clean()
        low, high = cleaned_data.get('range_min'), cleaned_data.get('range_max')
        if low is not None and high is not None and not (low >= 0 and 0 < high - low <= 20):
            self.add_error('range_max', _("The scale must go from a small number to a larger one, with 20 steps at most."))
        return cleaned_data


class RankQuestionForm(BaseQuestionForm):
    class Meta(BaseQuestionForm.Meta):
        model = models.RankQuestion
        fields = BaseQuestionForm.Meta.fields + ['options']
        widgets = {
            **BaseQuestionForm.Meta.widgets,
            'options': forms.HiddenInput(),
        }

    def clean(self):
        cleaned_data = super().clean()
        if not cleaned_data.get('DELETE'):
            _clean_list(self, 'options', _("Add at least two options."))
        return cleaned_data


class TextQuestionForm(BaseQuestionForm):
    class Meta(BaseQuestionForm.Meta):
        model = models.TextQuestion
        fields = BaseQuestionForm.Meta.fields + ['is_long_answer', 'min_length', 'max_length']
        widgets = {
            **BaseQuestionForm.Meta.widgets,
            'is_long_answer': forms.CheckboxInput(attrs={'class': 'toggle toggle-sm toggle-primary'}),
            'min_length': forms.NumberInput(attrs={'class': 'input input-sm w-full', 'placeholder': _('Min Length')}),
            'max_length': forms.NumberInput(attrs={'class': 'input input-sm w-full', 'placeholder': _('Max Length')}),
        }

    def clean(self):
        cleaned_data = super().clean()
        min_len = cleaned_data.get('min_length')
        max_len = cleaned_data.get('max_length')
        for name, value in (('min_length', min_len), ('max_length', max_len)):
            if value is not None and value < 0:
                self.add_error(name, _("Value cannot be negative."))
        if min_len is not None and max_len is not None and min_len > max_len:
            self.add_error('max_length', _("Max length must be greater than or equal to min length."))
        return cleaned_data


class SectionHeaderForm(BaseQuestionForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Section headers are not answerable questions.
        self.fields.pop('required', None)

    class Meta(BaseQuestionForm.Meta):
        model = models.SectionHeader
        fields = ['label',  'helper_text', 'position']
        widgets = {
            **BaseQuestionForm.Meta.widgets,
            'label': forms.TextInput(attrs={'class': 'q-label input w-full font-semibold', 'placeholder': _('Section Title')}),
            'helper_text': forms.TextInput(attrs={
                'class': 'input input-sm w-full',
                'placeholder': _('Optional subtitle'),
            }),
            'position': forms.HiddenInput(),
        }

QuestionFormSet = polymorphic_inlineformset_factory(
    models.Survey,  # Parent Model
    models.Question, # Base Child Model
    formset_children=(
        PolymorphicFormSetChild(models.MultiChoiceQuestion, MultiChoiceQuestionForm),
        PolymorphicFormSetChild(models.LikertQuestion, LikertQuestionForm),
        PolymorphicFormSetChild(models.MatrixQuestion, MatrixQuestionForm),
        PolymorphicFormSetChild(models.RatingQuestion, RatingQuestionForm),
        PolymorphicFormSetChild(models.RankQuestion, RankQuestionForm),
        PolymorphicFormSetChild(models.TextQuestion, TextQuestionForm),
        PolymorphicFormSetChild(models.SectionHeader, SectionHeaderForm),
    ),
    extra=0,
    can_delete=True,
    fields=['label', 'helper_text', 'required', 'position']
)