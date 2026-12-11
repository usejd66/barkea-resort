import re
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from resort.models import Feature

ICON_NAME = re.compile(r'\bbi-([a-z0-9-]+)')


def unicode_ranges(codes):
    """[0xf101, 0xf102, 0xf110] -> ['U+F101-F102', 'U+F110']"""
    ranges = []
    for code in sorted(codes):
        if ranges and code == ranges[-1][1] + 1:
            ranges[-1][1] = code
        else:
            ranges.append([code, code])
    return [f'U+{a:X}' if a == b else f'U+{a:X}-{b:X}' for a, b in ranges]


class Command(BaseCommand):
    """Detyra 20: ndan fontin e Bootstrap Icons në dy pjesë me `unicode-range`.

    Shfletuesi shkarkon vetëm pjesën e vogël me ikonat që përdor faqja. Fonti i plotë shkarkohet
    vetëm nëse shfaqet një ikonë tjetër (p.sh. një "Feature" e re nga admin-i), ndaj asnjë
    ikonë nuk mungon edhe pa e ekzekutuar sërish këtë komandë.
    """

    help = 'Build a small icon font with only the icons used by the site (needs fonttools).'

    def handle(self, *args, **options):
        try:
            from fontTools import subset
        except ImportError as error:
            raise CommandError('Run: pip install -r requirements-dev.txt') from error

        project = Path(settings.BASE_DIR) / 'barkea_project'
        vendor = project / 'static' / 'vendor' / 'bootstrap-icons'
        css_path = vendor / 'bootstrap-icons.min.css'
        css = css_path.read_text()
        codes = {
            name: int(code, 16)
            for name, code in re.findall(r'\.bi-([a-z0-9-]+)::before\{content:"\\([0-9a-f]+)"\}', css)
        }

        sources = [*(project / 'templates').rglob('*.html'), *(project / 'static' / 'js').glob('*.js'),
                   *Path(settings.BASE_DIR, 'resort').rglob('*.py')]
        names = {name for path in sources for name in ICON_NAME.findall(path.read_text())}
        names |= {name for icon in Feature.objects.values_list('icon', flat=True) for name in ICON_NAME.findall(icon)}
        used = {codes[name] for name in names if name in codes}
        if not used:
            raise CommandError('No icons found.')

        options = subset.Options()
        options.flavor = 'woff2'
        font = subset.load_font(str(vendor / 'fonts' / 'bootstrap-icons.woff2'), options)
        subsetter = subset.Subsetter(options)
        subsetter.populate(unicodes=used)
        subsetter.subset(font)
        buffer = BytesIO()
        subset.save_font(font, buffer, options)
        (vendor / 'fonts' / 'bootstrap-icons-used.woff2').write_bytes(buffer.getvalue())

        def font_face(files, ranges):
            src = ','.join(f'url("fonts/{name}") format("{kind}")' for name, kind in files)
            return (f'@font-face{{font-display:block;font-family:bootstrap-icons;src:{src};'
                    f'unicode-range:{",".join(ranges)}}}')

        rest = set(codes.values()) - used
        faces = font_face(
            [('bootstrap-icons.woff2', 'woff2'), ('bootstrap-icons.woff', 'woff')], unicode_ranges(rest),
        ) + font_face([('bootstrap-icons-used.woff2', 'woff2')], unicode_ranges(used))
        start = css.index('@font-face')
        end = css.rindex('}', 0, css.index('.bi::before')) + 1
        css_path.write_text(css[:start] + faces + css[end:])
        self.stdout.write(self.style.SUCCESS(
            f'{len(used)} of {len(set(codes.values()))} icons, {len(buffer.getvalue()) / 1024:.1f} KB.'
        ))
