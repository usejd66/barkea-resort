import atexit
import io
import shutil
import tempfile
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.template import Context, Template
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from PIL import Image

from .models import ContactRequest, Feature, GalleryImage, Villa, VillaType

# Fotot e testeve ruhen në një folder të përkohshëm, jo në media/ të projektit.
TEST_MEDIA_ROOT = tempfile.mkdtemp(prefix='barkea-test-media-')
atexit.register(shutil.rmtree, TEST_MEDIA_ROOT, ignore_errors=True)


def _image_bytes(width=1200, height=900, image_format='JPEG', color=(79, 111, 82)):
    buffer = io.BytesIO()
    Image.new('RGB', (width, height), color).save(buffer, image_format)
    return buffer.getvalue()


class SiteTestCase(TestCase):
    """Pastron cache-in para çdo testi, që kufiri i formularit të kontaktit të mos ndikojë te testet e tjera."""

    def setUp(self):
        super().setUp()
        cache.clear()


def _put_media(name, **kwargs):
    """Shkruan një foto të vërtetë në media (të përkohshme) dhe kthen emrin e saj."""
    default_storage.delete(name)
    return default_storage.save(name, ContentFile(_image_bytes(**kwargs)))


class PublicPagesTests(SiteTestCase):
    def test_public_pages_render(self):
        for url in ('/', '/about/', '/villas/', '/gallery/', '/location/', '/contact/'):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_unknown_villa_returns_404(self):
        response = self.client.get('/villas/999/')
        self.assertEqual(response.status_code, 404)

    def test_gallery_has_accessible_filters_lightbox_and_lazy_thumbnails(self):
        response = self.client.get('/gallery/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="gallery-lightbox"')
        self.assertContains(response, 'aria-pressed="true"')
        self.assertContains(response, 'data-filter="exterior"')
        self.assertContains(response, 'data-filter="interior"')
        self.assertContains(response, 'data-filter="amenities"')
        self.assertContains(response, 'loading="lazy"')
        self.assertContains(response, 'decoding="async"')
        self.assertEqual(response.content.count(b'data-gallery-item'), 14)

    def test_villa_pages_do_not_render_missing_floor_plan_urls(self):
        for villa in Villa.objects.all():
            with self.subTest(villa=villa.slug):
                response = self.client.get(f'/villas/{villa.slug}/')
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, 'src="/static/"')

    def test_villa_links_use_slugs(self):
        response = self.client.get('/villas/')

        self.assertContains(response, 'href="/villas/vile-ne-shitje-tirane/"')
        self.assertNotContains(response, 'href="/villas/1/"')

    def test_old_numeric_villa_urls_redirect_permanently_to_slug(self):
        villa = Villa.objects.get(slug='vile-ne-shitje-tirane')

        response = self.client.get(f'/villas/{villa.pk}/')

        self.assertRedirects(
            response, '/villas/vile-ne-shitje-tirane/', status_code=301,
        )

    def test_unknown_villa_slug_returns_404(self):
        response = self.client.get('/villas/no-such-villa/')
        self.assertEqual(response.status_code, 404)


class ContactRequestTests(SiteTestCase):
    def test_contact_form_loads_client_validation_and_accessible_required_fields(self):
        response = self.client.get('/contact/')
        html = response.content.decode()

        self.assertContains(response, 'id="contact-form"')
        self.assertContains(response, 'class="toast contact-form-summary w-100"')
        self.assertContains(response, 'id="contact-form-error-list"')
        self.assertContains(response, 'data-bs-autohide="true"')
        self.assertContains(response, 'data-bs-delay="8000"')
        self.assertContains(response, "We couldn't send your request. Please check:")
        self.assertContains(response, 'src="/static/js/form-validation.js"')
        self.assertContains(response, 'href="#id_fullname"')
        self.assertContains(response, 'minlength="10"')
        for field in ('fullname', 'email', 'phone', 'message'):
            with self.subTest(field=field):
                self.assertRegex(
                    html,
                    rf'<(?:input|textarea)\b(?=[^>]*id="id_{field}")(?=[^>]*\brequired\b)[^>]*>',
                )
                self.assertContains(response, f'id="{field}-feedback"')
                self.assertContains(response, f'aria-describedby="{field}-feedback {field}-server-errors"')

    def test_contact_form_validation_script_is_loaded_only_on_contact_page(self):
        response = self.client.get('/')

        self.assertNotContains(response, 'form-validation.js')

    def test_valid_contact_submission_is_saved(self):
        response = self.client.post('/contact/', {
            'fullname': 'Test Visitor',
            'email': 'visitor@example.com',
            'phone': '+355 69 123 4567',
            'message': 'I would like to schedule a visit.',
        })

        self.assertRedirects(response, '/contact/')
        self.assertEqual(ContactRequest.objects.count(), 1)
        self.assertEqual(ContactRequest.objects.get().email, 'visitor@example.com')
        self.assertEqual(ContactRequest.objects.get().status, ContactRequest.Status.NEW)

    def test_contact_name_with_numbers_is_rejected_by_server(self):
        response = self.client.post('/contact/', {
            'fullname': 'Test Visitor 123',
            'email': 'visitor@example.com',
            'phone': '+355 69 123 4567',
            'message': 'I would like to schedule a visit.',
        })

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].has_error('fullname', 'invalid_name'))
        self.assertEqual(ContactRequest.objects.count(), 0)

    def test_contact_name_accepts_accented_and_hyphenated_names(self):
        response = self.client.post('/contact/', {
            'fullname': 'Élodie Martin-Smith',
            'email': 'visitor@example.com',
            'phone': '+355 69 123 4567',
            'message': 'I would like to schedule a visit.',
        })

        self.assertRedirects(response, '/contact/')
        self.assertEqual(ContactRequest.objects.get().fullname, 'Élodie Martin-Smith')

    def test_short_contact_message_is_rejected_by_server(self):
        response = self.client.post('/contact/', {
            'fullname': 'Test Visitor',
            'email': 'visitor@example.com',
            'phone': '+355 69 123 4567',
            'message': 'dghbdvdfd',
        })

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].has_error('message', 'min_length'))
        self.assertEqual(ContactRequest.objects.count(), 0)

    def test_contact_success_uses_auto_dismissing_toast(self):
        response = self.client.post('/contact/', {
            'fullname': 'Test Visitor',
            'email': 'visitor@example.com',
            'phone': '+355 69 123 4567',
            'message': 'I would like to schedule a visit.',
        }, follow=True)

        self.assertContains(response, 'site-toast-success')
        self.assertContains(response, 'data-bs-autohide="true"')
        self.assertContains(response, 'data-bs-delay="5000"')
        self.assertContains(response, 'Thank you! Your message has been received.')

    def test_invalid_contact_submission_is_not_saved(self):
        response = self.client.post('/contact/', {
            'fullname': '',
            'email': 'not-an-email',
            'phone': '+355 69 123 4567',
            'message': 'Hello',
        })

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        self.assertEqual(ContactRequest.objects.count(), 0)

    def test_contact_message_is_limited_to_5000_characters(self):
        response = self.client.post('/contact/', {
            'fullname': 'Test Visitor',
            'email': 'visitor@example.com',
            'phone': '+355 69 123 4567',
            'message': 'x' * 5001,
        })

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].has_error('message', 'max_length'))
        self.assertEqual(ContactRequest.objects.count(), 0)

    @override_settings(
        CONTACT_NOTIFICATION_EMAIL='sales@example.com',
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    )
    def test_valid_contact_submission_sends_notification_when_configured(self):
        response = self.client.post('/contact/', {
            'fullname': 'Test Visitor',
            'email': 'visitor@example.com',
            'phone': '+355 69 123 4567',
            'message': 'I would like to schedule a visit.',
        })

        self.assertRedirects(response, '/contact/')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['sales@example.com'])
        self.assertIn('visitor@example.com', mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].reply_to, ['visitor@example.com'])

    def test_invalid_phone_is_rejected_by_server(self):
        for phone in ('call me maybe', '12345', '+355 69 123 4567 8901 23'):
            with self.subTest(phone=phone):
                response = self.client.post('/contact/', {
                    'fullname': 'Test Visitor',
                    'email': 'visitor@example.com',
                    'phone': phone,
                    'message': 'I would like to schedule a visit.',
                })
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context['form'].has_error('phone', 'invalid_phone'))
        self.assertEqual(ContactRequest.objects.count(), 0)

    def test_honeypot_submission_is_discarded_silently(self):
        with self.assertLogs('resort.views', level='INFO'):
            response = self.client.post('/contact/', {
                'fullname': 'Test Visitor',
                'email': 'bot@example.com',
                'phone': '+355 69 123 4567',
                'message': 'Buy cheap things at my website.',
                'website': 'https://spam.example.com',
            }, follow=True)

        self.assertContains(response, 'Thank you! Your message has been received.')
        self.assertEqual(ContactRequest.objects.count(), 0)

    @override_settings(CONTACT_NOTIFICATION_EMAIL='sales@example.com')
    def test_email_failure_is_not_shown_to_visitor(self):
        with mock.patch('resort.views.EmailMessage.send', side_effect=OSError('SMTP down')):
            with self.assertLogs('resort.views', level='ERROR'):
                response = self.client.post('/contact/', {
                    'fullname': 'Test Visitor',
                    'email': 'visitor@example.com',
                    'phone': '+355 69 123 4567',
                    'message': 'I would like to schedule a visit.',
                }, follow=True)

        self.assertEqual(ContactRequest.objects.count(), 1)
        self.assertContains(response, 'Thank you! Your message has been received.')
        self.assertNotContains(response, 'could not send an email notification')


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class ResortContentTests(SiteTestCase):
    def test_existing_villas_features_and_gallery_are_preloaded(self):
        self.assertEqual(Villa.objects.count(), 4)
        self.assertEqual(VillaType.objects.count(), 4)
        self.assertEqual(Feature.objects.count(), 6)
        self.assertEqual(GalleryImage.objects.count(), 14)
        self.assertEqual(Villa.objects.filter(is_published=True).count(), 4)
        first_villa = Villa.objects.get(slug='vile-ne-shitje-tirane')
        self.assertEqual(first_villa.features.count(), 6)
        self.assertEqual(first_villa.static_image, 'image/villas/type-a.png')
        self.assertTrue(finders.find(first_villa.static_image))
        self.assertTrue(all(finders.find(image.static_image) for image in GalleryImage.objects.all()))

    def test_villa_features_and_gallery_images_are_linked(self):
        villa_type = VillaType.objects.create(name='Test Type')
        feature = Feature.objects.create(name='Test Feature')
        villa = Villa.objects.create(
            name='Garden Villa',
            villa_type=villa_type,
            rooms='3+1',
            area=180,
            bedrooms=3,
            bathrooms=3,
            floors=2,
            plot=400,
            description='A modern family villa.',
            image=_put_media('villas/garden-villa.jpg'),
        )
        villa.features.add(feature)
        gallery_image = GalleryImage.objects.create(
            villa=villa,
            image=_put_media('gallery/garden-villa.jpg'),
            alt_text='Garden Villa exterior',
            category=GalleryImage.Category.EXTERIOR,
        )

        self.assertEqual(villa.slug, 'garden-villa')
        self.assertEqual(villa.villa_type.villas.get(), villa)
        self.assertEqual(villa.features.get(), feature)
        self.assertEqual(gallery_image.villa, villa)
        self.assertEqual(villa.gallery_images.get(), gallery_image)

    def test_published_database_content_is_rendered_on_public_pages(self):
        villa_type = VillaType.objects.create(name='Garden Type')
        villa = Villa.objects.create(
            name='Garden Villa',
            villa_type=villa_type,
            rooms='3+1',
            area=180,
            bedrooms=3,
            bathrooms=3,
            floors=2,
            plot=400,
            description='A modern family villa.',
            image=_put_media('villas/garden-villa.jpg'),
            is_published=True,
        )
        gallery_image = GalleryImage.objects.create(
            villa=villa,
            image=_put_media('gallery/garden-villa.jpg'),
            alt_text='Garden Villa exterior',
            category=GalleryImage.Category.EXTERIOR,
        )

        home_response = self.client.get('/')
        villas_response = self.client.get('/villas/')
        detail_response = self.client.get(f'/villas/{villa.slug}/')
        gallery_response = self.client.get('/gallery/')

        self.assertContains(home_response, 'Garden Villa')
        self.assertContains(villas_response, 'value="garden-type">Garden Type')
        self.assertContains(detail_response, '/media/villas/garden-villa.jpg')
        self.assertContains(detail_response, '/media/gallery/garden-villa.jpg')
        self.assertContains(gallery_response, f'data-gallery-full="{gallery_image.image.url}"')
        self.assertEqual(gallery_response.content.count(b'data-gallery-item'), 15)

    def test_unpublishing_all_villas_does_not_fall_back_to_hardcoded_villas(self):
        Villa.objects.update(is_published=False)

        response = self.client.get('/villas/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['villas'], [])
        self.assertEqual(self.client.get('/villas/1/').status_code, 404)
        self.assertEqual(self.client.get('/villas/vile-ne-shitje-tirane/').status_code, 404)

    def test_numeric_slug_is_served_instead_of_redirecting(self):
        villa_type = VillaType.objects.create(name='Year Type')
        villa = Villa.objects.create(
            name='2025',
            villa_type=villa_type,
            rooms='3+1',
            area=180,
            bedrooms=3,
            bathrooms=3,
            floors=2,
            plot=400,
            description='A villa with a numeric name.',
            is_published=True,
        )

        response = self.client.get('/villas/2025/')

        self.assertEqual(villa.slug, '2025')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'A villa with a numeric name.')

    def test_gallery_hides_images_of_unpublished_villas(self):
        villa_type = VillaType.objects.create(name='Hidden Type')
        villa = Villa.objects.create(
            name='Hidden Villa',
            villa_type=villa_type,
            rooms='3+1',
            area=180,
            bedrooms=3,
            bathrooms=3,
            floors=2,
            plot=400,
            description='Not yet public.',
            is_published=False,
        )
        GalleryImage.objects.create(
            villa=villa,
            image=_put_media('gallery/hidden-villa.jpg'),
            alt_text='Hidden Villa exterior',
            category=GalleryImage.Category.EXTERIOR,
        )
        GalleryImage.objects.create(
            image=_put_media('gallery/resort-pool.jpg'),
            alt_text='Resort pool',
            category=GalleryImage.Category.AMENITIES,
        )

        response = self.client.get('/gallery/')

        self.assertNotContains(response, 'hidden-villa.jpg')
        self.assertContains(response, 'resort-pool.jpg')

    def test_content_and_contact_models_are_available_in_admin(self):
        user_model = get_user_model()
        user_model.objects.create_superuser(
            username='admin',
            email='admin@example.com',
            password='test-pass',
        )
        self.client.login(username='admin', password='test-pass')

        for model in (VillaType, Feature, Villa, GalleryImage, ContactRequest):
            with self.subTest(model=model.__name__):
                changelist_url = reverse(f'admin:resort_{model._meta.model_name}_changelist')
                response = self.client.get(changelist_url)
                self.assertEqual(response.status_code, 200)


class ResponsiveImageTests(SiteTestCase):
    def test_hero_offers_webp_sizes_and_keeps_original_as_fallback(self):
        response = self.client.get('/')
        html = response.content.decode()

        self.assertIn('src="/static/image/hero-home.jpg"', html)
        self.assertIn('/static/image/responsive/hero-home-800.webp 800w', html)
        # Në telefon fotoja mbush lartësinë e ekranit, ndaj kërkon kopje më të gjerë.
        self.assertIn('sizes="(max-width: 991.98px) and (orientation: portrait) 145vh, 100vw"', html)

    def test_every_listed_copy_exists(self):
        from .images import load_manifest

        manifest = load_manifest()
        self.assertIn('image/hero-home.jpg', manifest)
        for source, variants in manifest.items():
            with self.subTest(source=source):
                self.assertTrue(finders.find(source))
                for _width, path in variants:
                    self.assertTrue(finders.find(path), path)

    def test_below_the_fold_images_are_lazy_loaded(self):
        response = self.client.get('/')
        self.assertRegex(
            response.content.decode(),
            r'<img src="/static/image/gallery/render-1.jpg"[^>]*loading="lazy"',
        )

    def test_gallery_lightbox_still_uses_full_quality_original(self):
        response = self.client.get('/gallery/')
        self.assertContains(response, 'data-gallery-full="/static/image/villas/type-a-kitchen.jpg"')

    def test_tag_renders_nothing_for_uploaded_or_unknown_images(self):
        template = Template("{% load responsive %}<img{% responsive path '100vw' %}>")
        for path in ('', 'image/not-built.jpg'):
            with self.subTest(path=path):
                self.assertEqual(template.render(Context({'path': path})), '<img>')


def _make_villa(name, area=200, bedrooms=3, rooms='3+1', published=True, villa_type=None):
    villa_type = villa_type or VillaType.objects.create(name=f'{name} Type')
    return Villa.objects.create(
        name=name,
        villa_type=villa_type,
        rooms=rooms,
        area=area,
        bedrooms=bedrooms,
        bathrooms=2,
        floors=2,
        plot=400,
        description=f'{name} description.',
        is_published=published,
    )


class DynamicTemplatesTests(SiteTestCase):
    """Detyra 14: përmbajtja vjen nga databaza dhe faqet ndajnë komponentë të përbashkët."""

    def test_pages_share_base_layout_and_components(self):
        for url in ('/', '/villas/', '/gallery/', '/contact/'):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertTemplateUsed(response, 'base.html')
                self.assertTemplateUsed(response, 'partials/header.html')
                self.assertTemplateUsed(response, 'partials/footer.html')

        self.assertTemplateUsed(self.client.get('/'), 'partials/villa_card.html')
        self.assertTemplateUsed(self.client.get('/'), 'partials/cta_banner.html')
        self.assertTemplateUsed(self.client.get('/gallery/'), 'partials/gallery_card.html')
        villa = Villa.objects.get(slug='vile-ne-shitje-tirane')
        self.assertTemplateUsed(self.client.get(f'/villas/{villa.slug}/'), 'partials/cta_banner.html')

    def test_navigation_comes_from_one_list_and_marks_current_page(self):
        response = self.client.get('/gallery/')

        self.assertContains(response, '<a class="nav-link active" href="/gallery/" aria-current="page">Gallery</a>', html=True)
        self.assertContains(response, '<a class="nav-link" href="/villas/">Villas</a>', html=True)
        # Footer uses the same list
        self.assertContains(response, 'href="/location/" class="footer-link">Location</a>')

    def test_home_key_facts_are_calculated_from_published_villas(self):
        _make_villa('Grand Villa', area=500, bedrooms=8, rooms='8+1')
        _make_villa('Hidden Villa', area=900, bedrooms=9, rooms='9+1', published=False)

        response = self.client.get('/')

        self.assertContains(response, '180 – 500 m²')
        self.assertContains(response, '3+1 to 8+1')
        self.assertNotContains(response, '900 m²')
        self.assertNotContains(response, '9+1')

    def test_home_selected_gallery_comes_from_database(self):
        GalleryImage.objects.filter(villa__isnull=True).update(is_published=False)
        GalleryImage.objects.create(
            image='gallery/new-pool.jpg',
            alt_text='Brand new pool area',
            category=GalleryImage.Category.AMENITIES,
        )

        response = self.client.get('/')

        self.assertContains(response, 'alt="Brand new pool area"')
        self.assertNotContains(response, 'render-1.jpg')

    def test_gallery_filters_follow_model_categories(self):
        response = self.client.get('/gallery/')

        for value, label in GalleryImage.Category.choices:
            with self.subTest(category=value):
                self.assertContains(response, f'data-filter="{value}" aria-pressed="false">{label}</button>')

    def test_gallery_shows_message_when_database_has_no_photos(self):
        GalleryImage.objects.all().delete()

        response = self.client.get('/gallery/')

        self.assertContains(response, 'Photos will be added soon.')
        self.assertNotContains(response, 'data-gallery-item')

    def test_new_villa_added_in_database_appears_without_template_changes(self):
        villa = _make_villa('Lake Villa', area=260, bedrooms=4, rooms='4+1')

        listing = self.client.get('/villas/')
        detail = self.client.get(f'/villas/{villa.slug}/')

        self.assertContains(listing, 'Lake Villa')
        self.assertContains(detail, 'Lake Villa description.')


class LeadFormVillaTests(SiteTestCase):
    """Detyra 15: formulari ruan edhe vilën që e intereson klientin."""

    valid_data = {
        'fullname': 'Test Visitor',
        'email': 'visitor@example.com',
        'phone': '+355 69 123 4567',
        'message': 'I would like to schedule a visit.',
    }

    def test_selected_villa_is_saved_with_the_request(self):
        response = self.client.post('/contact/', {**self.valid_data, 'villa': 'okazion-tirane'})

        self.assertRedirects(response, '/contact/')
        self.assertEqual(ContactRequest.objects.get().villa.slug, 'okazion-tirane')

    def test_villa_is_optional(self):
        self.client.post('/contact/', self.valid_data)

        self.assertIsNone(ContactRequest.objects.get().villa)

    def test_villa_page_button_preselects_that_villa(self):
        detail = self.client.get('/villas/okazion-tirane/')
        self.assertContains(detail, 'href="/contact/?villa=okazion-tirane"')

        form_page = self.client.get('/contact/?villa=okazion-tirane')
        self.assertContains(form_page, '<option value="okazion-tirane" selected>', html=False)

    def test_unknown_or_unpublished_villa_is_rejected(self):
        hidden = _make_villa('Secret Villa', published=False)
        for slug in ('no-such-villa', hidden.slug):
            with self.subTest(slug=slug):
                response = self.client.post('/contact/', {**self.valid_data, 'villa': slug})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context['form'].has_error('villa', 'invalid_choice'))
        self.assertEqual(ContactRequest.objects.count(), 0)
        self.assertNotContains(self.client.get('/contact/'), 'Secret Villa')

    @override_settings(
        CONTACT_NOTIFICATION_EMAIL='sales@example.com',
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    )
    def test_notification_email_names_the_villa(self):
        self.client.post('/contact/', {**self.valid_data, 'villa': 'okazion-tirane'})

        self.assertIn('Villa of interest: Okazion - Tirane', mail.outbox[0].body)

    def test_form_is_protected_by_csrf(self):
        csrf_client = Client(enforce_csrf_checks=True)

        self.assertContains(csrf_client.get('/contact/'), 'name="csrfmiddlewaretoken"')
        response = csrf_client.post('/contact/', self.valid_data)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(ContactRequest.objects.count(), 0)

    def test_admin_lists_requests_with_their_villa(self):
        get_user_model().objects.create_superuser('admin', 'admin@example.com', 'test-pass')
        self.client.login(username='admin', password='test-pass')
        self.client.post('/contact/', {**self.valid_data, 'villa': 'okazion-tirane'})

        response = self.client.get(reverse('admin:resort_contactrequest_changelist'))

        self.assertContains(response, 'Okazion - Tirane')


class VillaSearchFilterTests(SiteTestCase):
    """Detyra 16: kërkimi dhe filtrimi i vilave sipas karakteristikave."""

    def _names(self, query=''):
        response = self.client.get(f'/villas/{query}')
        self.assertEqual(response.status_code, 200)
        return [villa['name'] for villa in response.context['villas']], response

    def test_without_parameters_all_published_villas_are_listed(self):
        _make_villa('Hidden Villa', published=False)

        names, response = self._names()

        self.assertEqual(len(names), 4)
        self.assertNotIn('Hidden Villa', names)
        self.assertContains(response, '4 villas available')
        self.assertNotContains(response, 'Reset</a>')

    def test_keyword_search_matches_name_description_and_typology(self):
        names, _ = self._names('?q=tirane')
        self.assertEqual(names, ['Vile ne shitje - Tirane', 'Okazion - Tirane'])

        names, _ = self._names('?q=type+d')
        self.assertEqual(names, ['Vile - lunder'])

    def test_search_is_case_insensitive_and_needs_every_word(self):
        names, _ = self._names('?q=OKAZION+tirane')
        self.assertEqual(names, ['Okazion - Tirane'])

    def test_filter_by_typology_bedrooms_and_floors(self):
        type_c = VillaType.objects.get(name='Type C')
        names, _ = self._names(f'?type={type_c.slug}')
        self.assertEqual(names, ['Okazion - Tirane'])

        names, _ = self._names('?bedrooms=5')
        self.assertEqual(names, ['Okazion - Tirane', 'Vile - lunder'])

        names, _ = self._names('?floors=2')
        self.assertEqual(names, ['Vile ne shitje - Tirane', 'Vile ne perfundim'])

    def test_filter_by_area_range(self):
        names, response = self._names('?min_area=200&max_area=300')

        self.assertEqual(names, ['Vile ne perfundim', 'Okazion - Tirane'])
        self.assertContains(response, '2 of 4 villas match your search')
        self.assertContains(response, 'Reset</a>')

    def test_filters_combine(self):
        names, _ = self._names('?q=tirane&floors=3&min_area=250')
        self.assertEqual(names, ['Okazion - Tirane'])

    def test_sort_by_area(self):
        names, _ = self._names('?sort=-area')
        self.assertEqual(names[0], 'Vile - lunder')
        self.assertEqual(names[-1], 'Vile ne shitje - Tirane')

    def test_no_results_shows_message_and_way_back(self):
        names, response = self._names('?q=nothing-matches-this')

        self.assertEqual(names, [])
        self.assertContains(response, 'No villas match your search.')
        self.assertContains(response, 'Show all villas')

    def test_invalid_values_show_an_error_instead_of_crashing(self):
        names, response = self._names('?min_area=300&max_area=200&floors=99&bedrooms=abc')

        self.assertContains(response, 'Max. area must be greater than or equal to min. area.')
        self.assertContains(response, 'aria-invalid="true"')
        # Only the valid part (min_area=300) is applied.
        self.assertEqual(names, ['Vile - lunder'])

    def test_options_come_from_the_database(self):
        new_type = VillaType.objects.create(name='Type Lake')
        _make_villa('Lake Villa', area=250, bedrooms=7, rooms='7+1', villa_type=new_type)
        _make_villa('Hidden Villa', bedrooms=9, rooms='9+1', published=False)

        _, response = self._names()

        self.assertContains(response, f'<option value="{new_type.slug}">Type Lake</option>', html=True)
        self.assertContains(response, '<option value="7">7+ bedrooms</option>', html=True)
        self.assertNotContains(response, '9+ bedrooms')
        self.assertContains(response, 'placeholder="From 180"')
        self.assertContains(response, 'placeholder="To 320"')

    def test_form_uses_get_so_results_have_a_shareable_url(self):
        _, response = self._names('?q=tirane&bedrooms=3')

        self.assertContains(response, 'method="get"')
        self.assertContains(response, 'value="tirane"')
        self.assertContains(response, '<option value="3" selected>3+ bedrooms</option>', html=True)


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class StaticMediaConfigTests(SiteTestCase):
    """Detyra 17: ngarkimi, organizimi, validimi dhe fallback-u i fotove."""

    def _upload(self, name='Pool View.jpg', **kwargs):
        image_format = kwargs.pop('image_format', 'JPEG')
        return SimpleUploadedFile(name, _image_bytes(image_format=image_format, **kwargs))

    def _gallery_form(self, upload, **data):
        from django.forms import modelform_factory

        form_class = modelform_factory(GalleryImage, fields=('image', 'alt_text', 'category'))
        return form_class(
            data={'alt_text': 'Pool', 'category': GalleryImage.Category.AMENITIES, **data},
            files={'image': upload},
        )

    # --- Konfigurimi ---------------------------------------------------------------------

    def test_static_and_media_settings_are_separate(self):
        from django.conf import settings

        self.assertEqual(settings.STATIC_URL, '/static/')
        self.assertEqual(settings.MEDIA_URL, '/media/')
        self.assertNotEqual(settings.STATIC_ROOT, settings.MEDIA_ROOT)
        self.assertIsNotNone(finders.find('image/placeholder.svg'))

    # --- Fallback ------------------------------------------------------------------------

    def test_villa_without_any_photo_shows_placeholder_not_broken_image(self):
        villa = _make_villa('Bare Villa')

        for url in ('/', '/villas/', f'/villas/{villa.slug}/'):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, '/static/image/placeholder.svg')
                self.assertNotContains(response, 'src=""')

    def test_deleted_upload_falls_back_to_project_photo_then_placeholder(self):
        villa = _make_villa('Lost Photo Villa')
        villa.image = 'villas/lost-photo-villa/gone.jpg'  # skedari nuk ekziston në disk
        villa.static_image = 'image/villas/type-d.jpg'
        villa.save()

        response = self.client.get(f'/villas/{villa.slug}/')
        self.assertContains(response, 'src="/static/image/villas/type-d.jpg"')
        self.assertNotContains(response, 'gone.jpg')

        Villa.objects.filter(pk=villa.pk).update(static_image='image/does-not-exist.jpg')
        response = self.client.get(f'/villas/{villa.slug}/')
        self.assertContains(response, 'src="/static/image/placeholder.svg"')

    def test_missing_floor_plan_is_hidden_instead_of_placeholder(self):
        villa = _make_villa('Plan Villa')
        villa.plan_ground = 'villas/plan-villa/plans/ground-missing.png'
        villa.save()

        response = self.client.get(f'/villas/{villa.slug}/')

        self.assertNotContains(response, 'Ground Floor Plan')

    def test_pages_replace_images_that_fail_to_load(self):
        response = self.client.get('/')
        self.assertContains(response, 'data-image-fallback="/static/image/placeholder.svg"')
        self.assertContains(response, 'src="/static/js/main.js"')

    # --- Validimi ------------------------------------------------------------------------

    def test_valid_jpg_png_and_webp_are_accepted(self):
        for name, image_format in (('a.jpg', 'JPEG'), ('b.png', 'PNG'), ('c.webp', 'WEBP')):
            with self.subTest(name=name):
                form = self._gallery_form(self._upload(name, image_format=image_format))
                self.assertTrue(form.is_valid(), form.errors)

    def test_other_formats_are_rejected(self):
        for name, image_format in (('anim.gif', 'GIF'), ('scan.bmp', 'BMP'), ('photo.tiff', 'TIFF')):
            with self.subTest(name=name):
                form = self._gallery_form(self._upload(name, image_format=image_format))
                self.assertFalse(form.is_valid())
                self.assertIn('Upload a JPG, PNG or WebP image', str(form.errors['image']))

    def test_non_image_file_with_image_extension_is_rejected(self):
        upload = SimpleUploadedFile('fake.jpg', b'<?php echo "not an image"; ?>')
        form = self._gallery_form(upload)
        self.assertFalse(form.is_valid())
        self.assertIn('image', form.errors)

    @override_settings(MAX_IMAGE_UPLOAD_SIZE=1024 * 1024)
    def test_too_large_file_is_rejected(self):
        upload = SimpleUploadedFile('big.png', b'0' * (1024 * 1024 + 1))
        from resort.media import validate_image_file_size
        from django.core.exceptions import ValidationError

        with self.assertRaisesMessage(ValidationError, 'The maximum is 1 MB'):
            validate_image_file_size(upload)

    def test_too_small_or_oversized_dimensions_are_rejected(self):
        small = self._gallery_form(self._upload(width=400, height=300))
        self.assertFalse(small.is_valid())
        self.assertIn('at least 800px wide', str(small.errors['image']))

        huge = self._gallery_form(self._upload(width=10001, height=10, image_format='PNG', name='h.png'))
        self.assertFalse(huge.is_valid())
        self.assertIn('at most 10000px', str(huge.errors['image']))

    def test_admin_shows_allowed_formats_and_size(self):
        self.assertIn('JPG, PNG or WebP, up to 10 MB', GalleryImage._meta.get_field('image').help_text)

    # --- Organizimi, kopjet responsive dhe pastrimi -----------------------------------------

    def test_uploads_are_organized_by_villa_and_named_uniquely(self):
        villa = _make_villa('Lake Villa')
        villa.image = self._upload('My Pool Photo.JPEG')
        villa.plan_ground = self._upload('anything.png', image_format='PNG')
        villa.save()
        photo = GalleryImage.objects.create(
            villa=villa, image=self._upload('Kitchen.jpg'), alt_text='Kitchen',
            category=GalleryImage.Category.INTERIOR,
        )
        resort_photo = GalleryImage.objects.create(
            image=self._upload('Pool.jpg'), alt_text='Pool', category=GalleryImage.Category.AMENITIES,
        )

        self.assertRegex(villa.image.name, r'^villas/lake-villa/my-pool-photo-[0-9a-f]{8}\.jpg$')
        self.assertRegex(villa.plan_ground.name, r'^villas/lake-villa/plans/ground-[0-9a-f]{8}\.png$')
        self.assertRegex(photo.image.name, r'^gallery/lake-villa/interior/kitchen-[0-9a-f]{8}\.jpg$')
        self.assertRegex(resort_photo.image.name, r'^gallery/resort/amenities/pool-[0-9a-f]{8}\.jpg$')

    def test_upload_creates_responsive_copies_and_keeps_original(self):
        villa = _make_villa('Copy Villa')
        with self.captureOnCommitCallbacks(execute=True):
            villa.image = self._upload('front.jpg', width=2000, height=1500)
            villa.save()

        from resort.media import variant_names

        original_size = villa.image.size
        widths = [width for width, _ in variant_names(villa.image.name)]
        self.assertEqual(widths, [480, 800, 1200, 1600])
        self.assertEqual(villa.image.size, original_size)
        with default_storage.open(villa.image.name) as original, Image.open(original) as image:
            self.assertEqual(image.size, (2000, 1500))

        response = self.client.get(f'/villas/{villa.slug}/')
        self.assertContains(response, f'src="{villa.image.url}"')
        self.assertContains(response, '/responsive/front-')
        self.assertContains(response, '-800.webp 800w')

    def test_replacing_or_deleting_a_photo_removes_old_files(self):
        villa = _make_villa('Clean Villa')
        with self.captureOnCommitCallbacks(execute=True):
            villa.image = self._upload('first.jpg')
            villa.save()
        first_name = villa.image.name

        from resort.media import variant_names

        first_copies = [path for _, path in variant_names(first_name)]
        self.assertTrue(first_copies)

        with self.captureOnCommitCallbacks(execute=True):
            villa.image = self._upload('second.jpg')
            villa.save()
        self.assertFalse(default_storage.exists(first_name))
        self.assertFalse(any(default_storage.exists(path) for path in first_copies))
        self.assertTrue(default_storage.exists(villa.image.name))

        second_name = villa.image.name
        with self.captureOnCommitCallbacks(execute=True):
            villa.delete()
        self.assertFalse(default_storage.exists(second_name))
        self.assertEqual(variant_names(second_name), [])

    def test_admin_shows_photo_previews(self):
        admin_user = get_user_model().objects.create_superuser('admin', 'admin@example.com', 'pass')
        self.client.force_login(admin_user)
        villa = Villa.objects.get(slug='vile-lunder')

        changelist = self.client.get('/admin/resort/villa/')
        change = self.client.get(f'/admin/resort/villa/{villa.pk}/change/')

        self.assertContains(changelist, 'src="/static/image/villas/type-d.jpg"')
        self.assertContains(change, 'Current photo')
        self.assertContains(change, 'JPG, PNG or WebP, up to 10 MB, at least 1000px wide.')


# --- Detyra 18: URL-të e testeve (faqet e projektit + një faqe që shkakton gabim 500) ------

def _broken_view(request):
    raise RuntimeError('Simulated server error with secret detail XYZ-123')


from django.urls import include, path  # noqa: E402

urlpatterns = [
    path('boom/', _broken_view),
    path('', include('barkea_project.urls')),
]


class SecurityValidationTests(SiteTestCase):
    """Detyra 18: trajtimi i gabimeve, CSRF, header-at e sigurisë dhe konfigurimi."""

    valid_contact = {
        'fullname': 'Test Visitor',
        'email': 'visitor@example.com',
        'phone': '+355 69 123 4567',
        'message': 'I would like to schedule a visit.',
    }

    # --- Faqet e gabimeve -------------------------------------------------------------------

    def test_unknown_page_shows_custom_404_without_technical_details(self):
        response = self.client.get('/this-page-does-not-exist/')

        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, '404.html')
        self.assertContains(response, 'Page not found', status_code=404)
        self.assertContains(response, 'Back to Home', status_code=404)
        self.assertNotContains(response, 'Traceback', status_code=404)
        self.assertNotContains(response, 'urlpatterns', status_code=404)

    @override_settings(ROOT_URLCONF='resort.tests')
    def test_server_error_shows_custom_500_and_hides_the_error(self):
        client = Client(raise_request_exception=False)
        with self.assertLogs('django.request', level='ERROR') as logs:
            response = client.get('/boom/')

        self.assertEqual(response.status_code, 500)
        self.assertContains(response, 'Something went wrong on our side', status_code=500)
        self.assertNotContains(response, 'XYZ-123', status_code=500)
        self.assertNotContains(response, 'RuntimeError', status_code=500)
        # Gabimi i vërtetë logohet për zhvilluesin.
        self.assertIn('XYZ-123', '\n'.join(logs.output))

    def test_error_previews_are_disabled_in_production(self):
        self.assertEqual(self.client.get('/preview-errors/404/').status_code, 404)

    # --- CSRF -----------------------------------------------------------------------------

    def test_contact_form_without_csrf_token_is_rejected_with_friendly_page(self):
        client = Client(enforce_csrf_checks=True)
        with self.assertLogs('resort.views', level='WARNING'):
            response = client.post('/contact/', self.valid_contact)

        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, '403_csrf.html')
        self.assertContains(response, 'Your session has expired', status_code=403)
        self.assertNotContains(response, 'CSRF token', status_code=403)
        self.assertEqual(ContactRequest.objects.count(), 0)

    def test_contact_form_with_csrf_token_is_accepted(self):
        client = Client(enforce_csrf_checks=True)
        page = client.get('/contact/')
        token = page.context['csrf_token']

        response = client.post('/contact/', {**self.valid_contact, 'csrfmiddlewaretoken': str(token)})

        self.assertRedirects(response, '/contact/')
        self.assertEqual(ContactRequest.objects.count(), 1)

    # --- Validimi dhe kufizimi ----------------------------------------------------------------

    @override_settings(CONTACT_RATE_LIMIT=3)
    def test_contact_form_limits_repeated_submissions(self):
        for _ in range(3):
            self.assertRedirects(self.client.post('/contact/', self.valid_contact), '/contact/')

        with self.assertLogs('resort.views', level='WARNING'):
            response = self.client.post('/contact/', self.valid_contact)

        self.assertEqual(response.status_code, 429)
        self.assertContains(response, 'Please wait a few minutes', status_code=429)
        self.assertEqual(ContactRequest.objects.count(), 3)

    def test_invalid_submissions_do_not_use_up_the_limit(self):
        for _ in range(8):
            self.client.post('/contact/', {**self.valid_contact, 'email': 'not-an-email'})

        self.assertRedirects(self.client.post('/contact/', self.valid_contact), '/contact/')

    def test_user_input_is_escaped_in_pages(self):
        response = self.client.get('/villas/', {'q': '<script>alert(1)</script>'})

        self.assertNotContains(response, '<script>alert(1)</script>')
        self.assertContains(response, '&lt;script&gt;alert(1)&lt;/script&gt;')

    # --- Header-at e sigurisë -----------------------------------------------------------------

    def test_security_headers_are_sent(self):
        response = self.client.get('/')

        self.assertEqual(response['X-Frame-Options'], 'DENY')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(response['Referrer-Policy'], 'strict-origin-when-cross-origin')
        self.assertEqual(response['Cross-Origin-Opener-Policy'], 'same-origin')
        csp = response['Content-Security-Policy']
        self.assertIn("default-src 'self'", csp)
        self.assertIn("object-src 'none'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", csp)

    def test_pages_have_no_inline_scripts(self):
        import re

        for url in ('/', '/villas/', '/gallery/', '/contact/', '/location/', '/about/'):
            with self.subTest(url=url):
                html = self.client.get(url).content.decode()
                self.assertEqual(re.findall(r'<script(?![^>]*\bsrc=)[^>]*>', html), [])

    def test_cookies_are_protected(self):
        from django.conf import settings

        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertTrue(settings.CSRF_COOKIE_HTTPONLY)

    # --- Konfigurimi (SECRET_KEY, DEBUG) ---------------------------------------------------

    def _load_settings(self, **env):
        import os
        import subprocess
        import sys

        clean_env = {
            key: value for key, value in os.environ.items()
            if not key.startswith('DJANGO_')
        }
        clean_env.update(env)
        return subprocess.run(
            [sys.executable, '-c', 'import barkea_project.settings as s; print(s.DEBUG, s.SESSION_COOKIE_SECURE, s.CSRF_COOKIE_SECURE)'],
            capture_output=True, text=True, env=clean_env,
        )

    def test_debug_is_off_and_secret_key_required_by_default(self):
        result = self._load_settings()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Set DJANGO_SECRET_KEY', result.stderr)

        # Në prodhim: DEBUG fikur dhe cookies vetëm përmes HTTPS.
        result = self._load_settings(DJANGO_SECRET_KEY='x' * 60)
        self.assertEqual(result.stdout.strip(), 'False True True')

    def test_weak_secret_key_is_refused_in_production(self):
        result = self._load_settings(DJANGO_SECRET_KEY='django-insecure-short')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('too weak', result.stderr)

    def test_no_secrets_are_committed(self):
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        ignored = (root / '.gitignore').read_text()
        for entry in ('.env', 'db.sqlite3', '/media/', '/logs/'):
            self.assertIn(entry, ignored)
        settings_source = (root / 'barkea_project' / 'settings.py').read_text()
        self.assertNotIn('django-insecure-', settings_source.replace("startswith('django-insecure')", ''))


class PerformanceOptimizationTests(SiteTestCase):
    """Detyra 20: pyetjet në databazë, burimet e jashtme dhe atributet e fotove."""

    QUERY_BUDGET = {'/': 6, '/villas/': 4, '/villas/vile-lunder/': 3, '/gallery/': 1, '/contact/': 2, '/about/': 0}

    def test_pages_stay_within_query_budget(self):
        for url, budget in self.QUERY_BUDGET.items():
            with self.subTest(url=url), self.assertNumQueries(budget):
                self.client.get(url)

    def test_query_count_does_not_grow_with_more_villas(self):
        """Pa problemin N+1: 10 vila më shumë nuk shtojnë asnjë pyetje."""
        feature = Feature.objects.first()
        for i in range(10):
            villa = _make_villa(f'Extra Villa {i}', area=200 + i, bedrooms=3 + i % 3, rooms=f'{3 + i % 3}+1')
            villa.features.add(feature)
            GalleryImage.objects.create(villa=villa, alt_text=f'Extra {i}', category=GalleryImage.Category.EXTERIOR)

        for url in ('/', '/villas/', '/villas/?q=villa&bedrooms=4', '/gallery/'):
            with self.subTest(url=url):
                budget = self.QUERY_BUDGET.get(url.split('?')[0], 5)
                with self.assertNumQueries(budget + (1 if '?' in url else 0)):
                    self.client.get(url)

    def test_no_third_party_scripts_or_styles(self):
        import re

        for url in ('/', '/villas/', '/contact/'):
            with self.subTest(url=url):
                html = self.client.get(url).content.decode()
                external = re.findall(r'<(?:script|link)[^>]+(?:src|href)="(https?://[^"]+)"', html)
                self.assertEqual(external, [])
                self.assertIn('/static/vendor/bootstrap/bootstrap.min.css', html)
                self.assertNotIn('?v=', html)

    def test_floor_plans_have_width_and_height(self):
        response = self.client.get('/villas/vile-lunder/')
        self.assertRegex(response.content.decode(), r'<img[^>]+width="\d+" height="\d+"[^>]+alt="Vile - lunder Ground Floor Plan"')

    def test_render_blocking_head_has_no_scripts(self):
        html = self.client.get('/').content.decode()
        head = html.split('</head>')[0]
        self.assertNotIn('<script', head)

    def test_descriptive_link_text(self):
        self.assertContains(self.client.get('/'), 'Learn More<span class="visually-hidden"> about the project</span>')

    def test_every_icon_is_covered_by_the_split_icon_font(self):
        css = open(finders.find('vendor/bootstrap-icons/bootstrap-icons.min.css')).read()
        faces = [part.split('}')[0] for part in css.split('@font-face{')[1:]]
        self.assertEqual(len(faces), 2)
        covered = []
        for face in faces:
            for item in face.split('unicode-range:')[1].split(','):
                first, _, last = item.removeprefix('U+').partition('-')
                covered += range(int(first, 16), int(last or first, 16) + 1)
        self.assertEqual(len(covered), len(set(covered)))  # asnjë ikonë në të dy fontet
        icons = {int(part[:4], 16) for part in css.split('content:"\\')[1:]}
        self.assertEqual(icons - set(covered), set())
        self.assertIsNotNone(finders.find('vendor/bootstrap-icons/fonts/bootstrap-icons-used.woff2'))

    def test_urls_load_before_collectstatic(self):
        """Te një host i ri `migrate` dhe `check` ekzekutohen para `collectstatic`."""
        import importlib

        from barkea_project import urls

        with mock.patch('django.contrib.staticfiles.storage.staticfiles_storage.url', side_effect=ValueError):
            importlib.reload(urls)
        self.assertRedirects(
            self.client.get('/favicon.ico'), '/static/favicon.svg', fetch_redirect_response=False,
        )
