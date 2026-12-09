"""Detyra 17: kopjet responsive pas ngarkimit dhe pastrimi i fotove të vjetra."""

from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from .media import build_variants, delete_with_variants
from .models import GalleryImage, Villa

IMAGE_FIELDS = {
    Villa: ('image', 'plan_ground', 'plan_first', 'plan_second'),
    GalleryImage: ('image',),
}
# Planimetritë kanë vija të holla dhe tekst, ndaj kopjet ruhen pa humbje cilësie.
LOSSLESS_FIELDS = {'plan_ground', 'plan_first', 'plan_second'}


def _file_names(instance, fields):
    return {field: getattr(instance, field).name or '' for field in fields}


@receiver(pre_save, sender=Villa)
@receiver(pre_save, sender=GalleryImage)
def remember_previous_files(sender, instance, **kwargs):
    fields = IMAGE_FIELDS[sender]
    previous = sender.objects.filter(pk=instance.pk).first() if instance.pk else None
    instance._previous_files = _file_names(previous, fields) if previous else {}


@receiver(post_save, sender=Villa)
@receiver(post_save, sender=GalleryImage)
def process_uploaded_files(sender, instance, **kwargs):
    previous = getattr(instance, '_previous_files', {})
    current = _file_names(instance, IMAGE_FIELDS[sender])

    def after_commit():
        for field, name in current.items():
            old_name = previous.get(field)
            # Foto e zëvendësuar ose e hequr: fshi skedarin e vjetër dhe kopjet e tij.
            if old_name and old_name != name:
                delete_with_variants(old_name, getattr(instance, field).storage)
            if name and name != old_name:
                build_variants(getattr(instance, field), lossless=field in LOSSLESS_FIELDS)

    transaction.on_commit(after_commit)


@receiver(post_delete, sender=Villa)
@receiver(post_delete, sender=GalleryImage)
def delete_files_with_record(sender, instance, **kwargs):
    files = [getattr(instance, field) for field in IMAGE_FIELDS[sender]]

    def after_commit():
        for field_file in files:
            if field_file.name:
                delete_with_variants(field_file.name, field_file.storage)

    transaction.on_commit(after_commit)
