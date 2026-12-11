import logging
from smtplib import SMTPException

from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.core.mail import EmailMessage
from django.db.models import Max, Min, Q
from django.http import Http404, HttpResponseServerError
from django.shortcuts import redirect, render
from django.template import loader

from .forms import ContactRequestForm, VillaFilterForm
from .media import has_image, image_dimensions, image_source, image_url
from .models import GalleryImage, Villa

logger = logging.getLogger(__name__)

CONTACT_SUCCESS_MESSAGE = 'Thank you! Your message has been received.'
CONTACT_RATE_LIMIT_MESSAGE = (
    'You have sent several messages in a short time. Please wait a few minutes and try again, '
    'or call us directly.'
)


def _published_villas():
    return Villa.objects.filter(
        is_published=True,
        villa_type__is_active=True,
    ).select_related('villa_type').prefetch_related('features', 'gallery_images')


def _villa_data(villa):
    data = {
        'id': villa.pk,
        'slug': villa.slug,
        'type': villa.villa_type.slug,
        'name': villa.name,
        'rooms': villa.rooms,
        'area': villa.area,
        'bedrooms': villa.bedrooms,
        'bathrooms': villa.bathrooms,
        'floors': villa.floors,
        'plot': villa.plot,
        'description': villa.description,
        'image_url': image_url(villa.image, villa.static_image),
        'image_source': image_source(villa.image, villa.static_image),
        'gallery': [
            {
                'src': image_url(image.image, image.static_image),
                'source': image_source(image.image, image.static_image),
                'label': image.caption,
            }
            for image in villa.gallery_images.all()
            if image.is_published
        ],
        'features': [
            {'icon': feature.icon, 'text': feature.name}
            for feature in villa.features.all()
        ],
    }
    for floor in ('ground', 'first', 'second'):
        uploaded, static_path = getattr(villa, f'plan_{floor}'), getattr(villa, f'static_plan_{floor}')
        # Një planimetri që mungon nuk shfaqet fare (as placeholder).
        data[f'plan_{floor}'] = has_image(uploaded, static_path)
        data[f'plan_{floor}_url'] = image_url(uploaded, static_path) if data[f'plan_{floor}'] else ''
        data[f'plan_{floor}_source'] = image_source(uploaded, static_path)
        data[f'plan_{floor}_size'] = image_dimensions(uploaded, static_path) if data[f'plan_{floor}'] else None
    return data


def _rooms_range(villas):
    """P.sh. '3+1 to 6+1', nga vila me më pak dhe me më shumë dhoma gjumi (një pyetje)."""
    rooms = list(villas.order_by('bedrooms', 'display_order').values_list('rooms', flat=True))
    if not rooms:
        return ''
    if rooms[0] == rooms[-1]:
        return rooms[0]
    return f'{rooms[0]} to {rooms[-1]}'


def _key_facts(villas, rooms_range):
    """Numrat e faqes kryesore; dhoma dhe sipërfaqe llogariten nga vilat e publikuara."""
    facts = [{'icon': 'bi-geo-alt', 'value': '8 km', 'label': 'from Tirana'}]
    if rooms_range:
        facts.append({'icon': 'bi-house-door', 'value': rooms_range, 'label': 'villa typologies'})
    area = villas.aggregate(smallest=Min('area'), largest=Max('area'))
    if area['smallest'] is not None:
        value = (
            f"{area['smallest']} m²" if area['smallest'] == area['largest']
            else f"{area['smallest']} – {area['largest']} m²"
        )
        facts.append({'icon': 'bi-arrows-angle-expand', 'value': value, 'label': 'living area'})
    facts.append({'icon': 'bi-shield-check', 'value': 'Gated', 'label': 'private community'})
    return facts


def _public_gallery_images():
    # Fotot e një vile shfaqen vetëm kur vila (dhe tipi i saj) është publike.
    return GalleryImage.objects.filter(
        Q(villa__isnull=True)
        | Q(villa__is_published=True, villa__villa_type__is_active=True),
        is_published=True,
    ).select_related('villa')


def _gallery_item(image):
    return {
        'image_url': image_url(image.image, image.static_image),
        'image_source': image_source(image.image, image.static_image),
        'alt_text': image.alt_text,
        'caption': image.caption or image.alt_text,
        'category': image.category,
    }


def index_view(request):
    published = Villa.objects.filter(is_published=True, villa_type__is_active=True)
    rooms_range = _rooms_range(published)
    # Fotot e përgjithshme të resortit (jo të një vile të caktuar) për "Selected Gallery".
    featured = _public_gallery_images().filter(villa__isnull=True)[:4]
    return render(request, 'home.html', {
        'villas': [_villa_data(villa) for villa in _published_villas()[:3]],
        'rooms_range': rooms_range,
        'key_facts': _key_facts(published, rooms_range),
        'featured_images': [_gallery_item(image) for image in featured],
    })


def about_view(request):
    return render(request, 'about.html')


def villas_view(request):
    published = _published_villas()
    # Forma lidhet vetëm kur ka parametra në URL; /villas/ pa parametra tregon të gjitha vilat.
    form = VillaFilterForm(request.GET or None, villas=published)
    villas = [_villa_data(villa) for villa in form.filter(published)]
    return render(request, 'villas.html', {
        'villas': villas,
        'filter_form': form,
        'filters_active': form.has_active_filters(),
        'total_villas': form.villa_count,
    })


def villa_detail_view(request, slug):
    try:
        villa = _published_villas().get(slug=slug)
    except Villa.DoesNotExist as error:
        raise Http404('Villa not found') from error
    return render(request, 'villa-detail.html', {'villa': _villa_data(villa)})


def villa_legacy_redirect_view(request, pk):
    # A numeric slug (e.g. a villa named "2025") also lands here, so it wins over an id.
    if _published_villas().filter(slug=str(pk)).exists():
        return villa_detail_view(request, str(pk))
    villa = _published_villas().filter(pk=pk).first()
    if villa is None:
        raise Http404('Villa not found')
    return redirect('villa_detail', slug=villa.slug, permanent=True)


def gallery_view(request):
    return render(request, 'gallery.html', {
        'gallery_images': [_gallery_item(image) for image in _public_gallery_images()],
        'gallery_categories': GalleryImage.Category.choices,
    })


def location_view(request):
    return render(request, 'location.html')


def _send_contact_notification(contact_message):
    """Njofton ekipin me email. Dështimet logohen, por nuk i shfaqen vizitorit."""
    email = EmailMessage(
        subject='New Barkea Resort contact request',
        body=(
            f'Name: {contact_message.fullname}\n'
            f'Email: {contact_message.email}\n'
            f'Phone: {contact_message.phone}\n'
            f'Villa of interest: {contact_message.villa or "Not specified"}\n\n'
            f'{contact_message.message}'
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[settings.CONTACT_NOTIFICATION_EMAIL],
        reply_to=[contact_message.email],
    )
    try:
        sent = email.send(fail_silently=False)
    except (OSError, SMTPException):
        logger.exception('Could not send contact notification email.')
        return
    if not sent:
        logger.error('Contact notification email was not accepted by the email backend.')


def _client_ip(request):
    # REMOTE_ADDR vendoset nga serveri dhe nuk mund të falsifikohet nga vizitori (si X-Forwarded-For).
    return request.META.get('REMOTE_ADDR', 'unknown')


def _contact_rate_key(request):
    return f'contact-rate:{_client_ip(request)}'


def _contact_rate_exceeded(request):
    """Detyra 18: kufizon dërgimet nga e njëjta IP (p.sh. 5 mesazhe në 10 minuta)."""
    return cache.get(_contact_rate_key(request), 0) >= settings.CONTACT_RATE_LIMIT


def _count_contact_submission(request):
    key = _contact_rate_key(request)
    if cache.add(key, 1, timeout=settings.CONTACT_RATE_WINDOW):
        return
    try:
        cache.incr(key)
    except ValueError:  # çelësi skadoi ndërkohë
        cache.add(key, 1, timeout=settings.CONTACT_RATE_WINDOW)


def contact_view(request):
    status = 200
    if request.method == 'POST':
        form = ContactRequestForm(request.POST)
        if _contact_rate_exceeded(request):
            logger.warning('Contact form rate limit reached for %s.', _client_ip(request))
            messages.error(request, CONTACT_RATE_LIMIT_MESSAGE)
            status = 429
        elif form.is_valid():
            _count_contact_submission(request)
            if form.is_spam():
                # Bot-et marrin të njëjtën përgjigje, por asgjë nuk ruhet.
                logger.info('Discarded contact submission caught by honeypot.')
            else:
                contact_message = form.save()
                if settings.CONTACT_NOTIFICATION_EMAIL:
                    _send_contact_notification(contact_message)
            messages.success(request, CONTACT_SUCCESS_MESSAGE)
            return redirect('contact')
    else:
        form = ContactRequestForm()
        # Butoni "Request Information" te faqja e vilës dërgon ?villa=<slug>.
        requested = request.GET.get('villa', '')
        if form.fields['villa'].queryset.filter(slug=requested).exists():
            form.initial['villa'] = requested
    return render(request, 'contact.html', {'form': form}, status=status)


def csrf_failure(request, reason=''):
    """Detyra 18: faqe e kuptueshme kur forma dërgohet pa token CSRF të vlefshëm.

    Arsyeja teknike (`reason`) logohet, por nuk i tregohet vizitorit.
    """
    logger.warning('CSRF verification failed for %s: %s', request.path, reason)
    return render(request, '403_csrf.html', status=403)


ERROR_PREVIEWS = {'400': '400.html', '403': '403.html', '404': '404.html', 'csrf': '403_csrf.html'}


def error_preview_view(request, code):
    """Vetëm me DEBUG=True: shfaq faqet e gabimeve, që të kontrollohen pa shkaktuar gabim real."""
    if code == '500':
        # Si në prodhim: faqja 500 shfaqet pa context (pa menunë nga databaza).
        return HttpResponseServerError(loader.get_template('500.html').render())
    template = ERROR_PREVIEWS.get(code)
    if template is None:
        raise Http404('Unknown error page')
    return render(request, template, status=403 if code == 'csrf' else int(code))
