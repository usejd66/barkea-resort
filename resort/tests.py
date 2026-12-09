from unittest import mock

from django.core import mail
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.template import Context, Template
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import ContactRequest, Feature, GalleryImage, Villa, VillaType


class PublicPagesTests(TestCase):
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


class ContactRequestTests(TestCase):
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


class ResortContentTests(TestCase):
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
            image='villas/garden-villa.jpg',
        )
        villa.features.add(feature)
        gallery_image = GalleryImage.objects.create(
            villa=villa,
            image='gallery/garden-villa.jpg',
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
            image='villas/garden-villa.jpg',
            is_published=True,
        )
        gallery_image = GalleryImage.objects.create(
            villa=villa,
            image='gallery/garden-villa.jpg',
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
            image='gallery/hidden-villa.jpg',
            alt_text='Hidden Villa exterior',
            category=GalleryImage.Category.EXTERIOR,
        )
        GalleryImage.objects.create(
            image='gallery/resort-pool.jpg',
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


class ResponsiveImageTests(TestCase):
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


class DynamicTemplatesTests(TestCase):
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
        self.assertContains(response, 'href="/location/" class="text-white-50 text-decoration-none">Location</a>')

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


class LeadFormVillaTests(TestCase):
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


class VillaSearchFilterTests(TestCase):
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
