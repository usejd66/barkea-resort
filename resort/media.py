"""Detyra 17: menaxhimi i fotove të ngarkuara nga admin-i (media files).

- Organizimi: çdo foto ruhet në një folder sipas vilës/kategorisë me emër unik,
  p.sh. media/villas/vile-lunder/pishina-3f9a1c2b.jpg.
- Validimi: vetëm JPG, PNG ose WebP, deri në MAX_IMAGE_UPLOAD_SIZE dhe me dimensione
  minimale, që faqja të mos marrë foto të mëdha pa nevojë ose foto të paqarta.
- Kopjet responsive: pas ngarkimit krijohen kopje WebP në disa gjerësi (si për fotot
  statike). Origjinali nuk preket dhe mbetet në cilësi të plotë.
- Pastrimi: kur një foto zëvendësohet ose fshihet, hiqen edhe skedari dhe kopjet e tij.
- Fallback: kur fotoja mungon (as e ngarkuar, as statike, ose skedari është fshirë nga
  disku), shfaqet image/placeholder.svg në vend të një imazhi të prishur.
"""

import logging
import posixpath
import uuid
from functools import lru_cache

from django.conf import settings
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import staticfiles_storage
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.validators import FileExtensionValidator
from django.utils.deconstruct import deconstructible
from django.utils.text import slugify
from PIL import Image, ImageOps

from .images import DEFAULT_MAX_WIDTH, RESPONSIVE_WIDTHS, encode_webp

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_EXTENSIONS = ('jpg', 'jpeg', 'png', 'webp')
PLACEHOLDER_IMAGE = 'image/placeholder.svg'
# {% responsive %} njeh fotot e ngarkuara nga ky prefiks (p.sh. 'media:villas/x/foto.jpg').
MEDIA_SOURCE_PREFIX = 'media:'
RESPONSIVE_DIR = 'responsive'
IMAGE_HELP_TEXT = 'JPG, PNG or WebP, up to {mb} MB, at least {width}px wide.'


# --- Organizimi i skedarëve -------------------------------------------------------------

@deconstructible
class UploadTo:
    """`upload_to` që e vendos foton në folderin e vilës me emër unik.

    UploadTo('villas')                 -> villas/<villa-slug>/<emri>-<id>.jpg
    UploadTo('villas', 'plans', 'ground') -> villas/<villa-slug>/plans/ground-<id>.png
    UploadTo('gallery')                -> gallery/<villa-slug ose resort>/<kategoria>/<emri>-<id>.jpg
    """

    def __init__(self, root, subfolder='', prefix=''):
        self.root = root
        self.subfolder = subfolder
        self.prefix = prefix

    def __call__(self, instance, filename):
        stem, _, extension = filename.rpartition('.')
        extension = extension.lower().replace('jpeg', 'jpg')
        name = self.prefix or slugify(stem)[:50] or 'photo'
        unique_name = f'{name}-{uuid.uuid4().hex[:8]}.{extension}'

        if self.root == 'gallery':
            villa = getattr(instance, 'villa', None)
            owner = villa.slug if villa else 'resort'
            folder = posixpath.join('gallery', owner, getattr(instance, 'category', '') or 'other')
        else:
            owner = getattr(instance, 'slug', '') or slugify(getattr(instance, 'name', '')) or 'unsorted'
            folder = posixpath.join(self.root, owner, self.subfolder)
        return posixpath.join(folder, unique_name)

    def __eq__(self, other):
        return isinstance(other, UploadTo) and (
            (self.root, self.subfolder, self.prefix) == (other.root, other.subfolder, other.prefix)
        )


# --- Validimi --------------------------------------------------------------------------

validate_image_extension = FileExtensionValidator(
    allowed_extensions=ALLOWED_IMAGE_EXTENSIONS,
    message='Upload a JPG, PNG or WebP image. "%(extension)s" files are not allowed.',
)


def validate_image_file_size(file):
    limit = settings.MAX_IMAGE_UPLOAD_SIZE
    if file.size > limit:
        raise ValidationError(
            'This image is %(size).1f MB. The maximum is %(limit)d MB; please export a smaller copy.',
            code='file_too_large',
            params={'size': file.size / 1024 / 1024, 'limit': limit // 1024 // 1024},
        )


@deconstructible
class ImageDimensionsValidator:
    """Refuzon foto shumë të vogla (dalin të paqarta) ose me dimensione të tepërta."""

    def __init__(self, min_width, max_side=10000):
        self.min_width = min_width
        self.max_side = max_side

    def __call__(self, file):
        try:
            position = file.tell()
            file.seek(0)
            with Image.open(file) as image:
                width, height = image.size
            file.seek(position)
        except Exception as error:
            raise ValidationError('This file is not a valid image.', code='invalid_image') from error

        if width < self.min_width:
            raise ValidationError(
                'This image is %(width)dpx wide; use one at least %(min)dpx wide so it stays sharp.',
                code='image_too_small',
                params={'width': width, 'min': self.min_width},
            )
        if max(width, height) > self.max_side:
            raise ValidationError(
                'This image is %(width)d×%(height)dpx; the largest side may be at most %(max)dpx.',
                code='image_too_large',
                params={'width': width, 'height': height, 'max': self.max_side},
            )

    def __eq__(self, other):
        return isinstance(other, ImageDimensionsValidator) and (
            (self.min_width, self.max_side) == (other.min_width, other.max_side)
        )


def image_validators(min_width):
    return [validate_image_extension, validate_image_file_size, ImageDimensionsValidator(min_width)]


def image_help_text(min_width):
    return IMAGE_HELP_TEXT.format(mb=settings.MAX_IMAGE_UPLOAD_SIZE // 1024 // 1024, width=min_width)


# --- URL-të dhe fallback-u ---------------------------------------------------------------

@lru_cache(maxsize=512)
def static_exists(path):
    return bool(path) and finders.find(path) is not None


def uploaded_file_exists(field_file):
    if not field_file:
        return False
    try:
        return field_file.storage.exists(field_file.name)
    except (OSError, ValueError):
        return False


def image_url(uploaded, static_path):
    """Foto e ngarkuar → foto statike e projektit → placeholder. Kurrë një <img src="">."""
    if uploaded_file_exists(uploaded):
        return uploaded.url
    if static_exists(static_path):
        return staticfiles_storage.url(static_path)
    return placeholder_url()


def image_source(uploaded, static_path):
    """Çelësi që përdor tag-u {% responsive %} për të gjetur kopjet e vogla të fotos."""
    if uploaded_file_exists(uploaded):
        return f'{MEDIA_SOURCE_PREFIX}{uploaded.name}'
    if static_exists(static_path):
        return static_path
    return ''


@lru_cache(maxsize=256)
def _static_dimensions(path):
    with Image.open(finders.find(path)) as image:
        return image.size


def image_dimensions(uploaded, static_path):
    """(gjerësia, lartësia) e fotos që shfaqet, për atributet width/height të <img>.

    Detyra 20: me këto atribute shfletuesi rezervon hapësirën para se fotoja të ngarkohet,
    ndaj faqja nuk "kërcen" (Cumulative Layout Shift).
    """
    try:
        if uploaded_file_exists(uploaded):
            return uploaded.width, uploaded.height
        if static_exists(static_path):
            return _static_dimensions(static_path)
    except (OSError, ValueError):
        logger.warning('Could not read image size for %s', uploaded or static_path)
    return None


def has_image(uploaded, static_path):
    return uploaded_file_exists(uploaded) or static_exists(static_path)


def placeholder_url():
    return staticfiles_storage.url(PLACEHOLDER_IMAGE)



# --- Kopjet responsive të fotove të ngarkuara -------------------------------------------

def _variant_folder(name):
    return posixpath.join(posixpath.dirname(name), RESPONSIVE_DIR)


def _variant_stem(name):
    return posixpath.splitext(posixpath.basename(name))[0]


def variant_names(name, storage=default_storage):
    """[(gjerësia, emri)] për kopjet që ekzistojnë, nga më e vogla te më e madhja."""
    folder = _variant_folder(name)
    prefix = f'{_variant_stem(name)}-'
    try:
        _, files = storage.listdir(folder)
    except (FileNotFoundError, NotADirectoryError, OSError):
        return []
    variants = []
    for file_name in files:
        if file_name.startswith(prefix) and file_name.endswith('.webp'):
            width = file_name[len(prefix):-len('.webp')]
            if width.isdigit():
                variants.append((int(width), posixpath.join(folder, file_name)))
    return sorted(variants)


def uploaded_srcset(name, storage=default_storage):
    return ', '.join(f'{storage.url(path)} {width}w' for width, path in variant_names(name, storage))


def build_variants(field_file, lossless=False):
    """Krijon kopjet WebP (480, 800, 1200, 1600px) për një foto të ngarkuar."""
    if not uploaded_file_exists(field_file):
        return 0
    storage, name = field_file.storage, field_file.name
    if variant_names(name, storage):
        return 0
    try:
        with storage.open(name, 'rb') as source, Image.open(source) as opened:
            image = ImageOps.exif_transpose(opened)
            icc_profile = opened.info.get('icc_profile')
            widths = [w for w in RESPONSIVE_WIDTHS if w <= DEFAULT_MAX_WIDTH and w < image.width]
            if image.width < DEFAULT_MAX_WIDTH:
                widths.append(image.width)
            for width in widths:
                data = encode_webp(image, width, lossless=lossless, icc_profile=icc_profile)
                target = posixpath.join(_variant_folder(name), f'{_variant_stem(name)}-{width}.webp')
                storage.save(target, ContentFile(data))
            return len(widths)
    except (OSError, ValueError):
        logger.exception('Could not create responsive copies for %s', name)
        return 0


def delete_with_variants(name, storage=default_storage):
    if not name:
        return
    for _, path in variant_names(name, storage):
        storage.delete(path)
    storage.delete(name)
