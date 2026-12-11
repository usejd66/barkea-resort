import re
import unicodedata

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q

from .models import ContactRequest, Villa

PHONE_PATTERN = re.compile(r'\+?[0-9\s().-]+')


class ContactRequestForm(forms.ModelForm):
    message = forms.CharField(
        min_length=10,
        max_length=5000,
        error_messages={
            'min_length': 'Please add a little more detail (at least 10 characters).',
        },
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 4,
            'placeholder': 'Your message...',
            'aria-describedby': 'message-feedback message-server-errors',
        }),
    )

    # Vila që e intereson klientin. Vlera është slug-u, që faqja e vilës ta zgjedhë vetë
    # përmes /contact/?villa=<slug>. Lejohen vetëm vilat e publikuara.
    villa = forms.ModelChoiceField(
        queryset=Villa.objects.none(),
        required=False,
        to_field_name='slug',
        empty_label='Not sure yet / any villa',
        label='Villa of interest',
        error_messages={'invalid_choice': 'Please choose one of the listed villas.'},
        widget=forms.Select(attrs={
            'class': 'form-select',
            'aria-describedby': 'villa-server-errors',
        }),
    )

    # Honeypot: fushë e fshehur për njerëzit; bot-et e mbushin dhe kërkesa hidhet poshtë.
    website = forms.CharField(
        required=False,
        label='Leave this field empty',
        widget=forms.TextInput(attrs={'autocomplete': 'off', 'tabindex': '-1'}),
    )

    class Meta:
        model = ContactRequest
        fields = ('fullname', 'email', 'phone', 'villa', 'message')
        widgets = {
            'fullname': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Your name',
                'aria-describedby': 'fullname-feedback fullname-server-errors',
            }),
            'email': forms.EmailInput(attrs={
                'class': 'form-control',
                'placeholder': 'your@email.com',
                'aria-describedby': 'email-feedback email-server-errors',
            }),
            'phone': forms.TelInput(attrs={
                'class': 'form-control',
                'placeholder': '+355 6X XXX XXX',
                'aria-describedby': 'phone-feedback phone-server-errors',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['villa'].queryset = Villa.objects.filter(
            is_published=True,
            villa_type__is_active=True,
        )

    def clean_fullname(self):
        fullname = self.cleaned_data['fullname']
        allowed_punctuation = {" ", "-", "'", "’", "."}
        if len(fullname) < 2:
            raise ValidationError(
                'Enter at least 2 characters for your name.',
                code='min_length',
            )
        if not any(character.isalpha() for character in fullname) or any(
            not (
                character.isalpha()
                or unicodedata.category(character).startswith('M')
                or character in allowed_punctuation
            )
            for character in fullname
        ):
            raise ValidationError(
                'Use letters only; spaces, hyphens, apostrophes and periods are allowed.',
                code='invalid_name',
            )
        return fullname

    def clean_phone(self):
        # Same rule as form-validation.js: digits with optional +, spaces, (), . and -.
        phone = self.cleaned_data['phone'].strip()
        digits = sum(character.isdigit() for character in phone)
        if not PHONE_PATTERN.fullmatch(phone) or not 7 <= digits <= 15:
            raise ValidationError(
                'Enter a valid phone number (7-15 digits).',
                code='invalid_phone',
            )
        return phone

    def is_spam(self):
        return bool(self.cleaned_data.get('website'))


class VillaFilterForm(forms.Form):
    """Detyra 16: kërkimi dhe filtrimi i vilave me parametra GET (/villas/?q=...&bedrooms=4).

    Zgjedhjet (tipologjitë, dhomat, katet) krijohen nga vilat e publikuara, që një vilë e re
    nga admin-i të jetë menjëherë e filtrueshme pa ndryshuar template-in.
    """

    SORT_CHOICES = (
        ('', 'Recommended'),
        ('area', 'Size: smallest first'),
        ('-area', 'Size: largest first'),
        ('bedrooms', 'Bedrooms: fewest first'),
        ('-bedrooms', 'Bedrooms: most first'),
    )

    q = forms.CharField(
        required=False,
        max_length=100,
        label='Search',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'type': 'search',
            'placeholder': 'Search by name, location or typology…',
        }),
    )
    type = forms.ChoiceField(
        required=False,
        label='Typology',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    bedrooms = forms.TypedChoiceField(
        required=False,
        coerce=int,
        empty_value=None,
        label='Bedrooms',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    floors = forms.TypedChoiceField(
        required=False,
        coerce=int,
        empty_value=None,
        label='Floors',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    min_area = forms.IntegerField(
        required=False,
        min_value=0,
        max_value=100000,
        label='Min. area (m²)',
        widget=forms.NumberInput(attrs={'class': 'form-control', 'inputmode': 'numeric'}),
    )
    max_area = forms.IntegerField(
        required=False,
        min_value=0,
        max_value=100000,
        label='Max. area (m²)',
        widget=forms.NumberInput(attrs={'class': 'form-control', 'inputmode': 'numeric'}),
    )
    sort = forms.ChoiceField(
        required=False,
        choices=SORT_CHOICES,
        label='Sort by',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    def __init__(self, *args, villas, **kwargs):
        super().__init__(*args, **kwargs)
        # Detyra 20: një pyetje e vetme për të gjitha opsionet (më parë katër veç e veç).
        rows = list(villas.order_by().values_list(
            'villa_type__slug', 'villa_type__name', 'villa_type__display_order',
            'bedrooms', 'floors', 'area',
        ))
        types = sorted({(order, name, slug) for slug, name, order, *_ in rows})
        self.fields['type'].choices = [('', 'All typologies')] + [(slug, name) for _, name, slug in types]

        bedroom_counts = sorted({row[3] for row in rows})
        self.fields['bedrooms'].choices = [('', 'Any bedrooms')] + [
            (count, f'{count}+ bedrooms') for count in bedroom_counts
        ]

        floor_counts = sorted({row[4] for row in rows})
        self.fields['floors'].choices = [('', 'Any floors')] + [
            (count, f'{count} floor{"s" if count != 1 else ""}') for count in floor_counts
        ]

        # Placeholder-at tregojnë intervalin real të sipërfaqeve, p.sh. "From 180" dhe "To 320".
        areas = [row[5] for row in rows]
        if areas:
            self.fields['min_area'].widget.attrs['placeholder'] = f'From {min(areas)}'
            self.fields['max_area'].widget.attrs['placeholder'] = f'To {max(areas)}'
        self.villa_count = len(rows)

    def clean(self):
        cleaned_data = super().clean()
        min_area, max_area = cleaned_data.get('min_area'), cleaned_data.get('max_area')
        if min_area is not None and max_area is not None and min_area > max_area:
            self.add_error('max_area', 'Max. area must be greater than or equal to min. area.')
        return cleaned_data

    def filter(self, villas):
        """Kthen vilat që përputhen. Fushat e pavlefshme injorohen (gabimi shfaqet në formë)."""
        if not self.is_bound:
            return villas
        if not self.is_valid():
            for name in self.errors:
                if name in self.fields:
                    attrs = self.fields[name].widget.attrs
                    attrs['class'] = f"{attrs.get('class', '')} is-invalid".strip()
                    attrs['aria-invalid'] = 'true'
                    attrs['aria-describedby'] = f'{self[name].auto_id}-error'
        data = self.cleaned_data

        query = ' '.join((data.get('q') or '').split())
        if query:
            villas = self._search(villas, query)
        if data.get('type'):
            villas = villas.filter(villa_type__slug=data['type'])
        if data.get('bedrooms') is not None:
            villas = villas.filter(bedrooms__gte=data['bedrooms'])
        if data.get('floors') is not None:
            villas = villas.filter(floors=data['floors'])
        if data.get('min_area') is not None:
            villas = villas.filter(area__gte=data['min_area'])
        if data.get('max_area') is not None:
            villas = villas.filter(area__lte=data['max_area'])
        if data.get('sort'):
            villas = villas.order_by(data['sort'], 'display_order', 'name')
        return villas

    @staticmethod
    def _text_match(text):
        return (
            Q(name__icontains=text)
            | Q(description__icontains=text)
            | Q(villa_type__name__icontains=text)
            | Q(rooms__icontains=text)
        )

    def _search(self, villas, query):
        """Së pari e gjithë fraza ("type d"); nëse s'gjen gjë, çdo fjalë veç ("okazion tirane")."""
        phrase_matches = villas.filter(self._text_match(query))
        if phrase_matches.exists():
            return phrase_matches
        for word in query.split():
            villas = villas.filter(self._text_match(word))
        return villas

    def has_active_filters(self):
        return self.is_bound and any(
            value not in (None, '') for name, value in self.cleaned_data.items() if name != 'sort'
        )
