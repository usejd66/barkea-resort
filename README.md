# Barkea Resort

Website dinamik për Barkea Resort, një kompleks vilash në Lundër / Farkë, Tiranë. Vilat, fotot, karakteristikat dhe kërkesat e klientëve menaxhohen nga paneli i administrimit, pa ndryshuar kodin.

**Teknologjitë:** Python, Django 6.1, HTML, CSS, JavaScript, Bootstrap 5.3, SQLite (zhvillim), WhiteNoise, Pillow.

## Çfarë bën

- Faqet Home, About, Villas, Gallery, Location dhe Contact, responsive për celular, tablet dhe desktop
- Faqe më vete për çdo vilë, me karakteristika, planimetri dhe foto
- Kërkim, filtrim dhe renditje e vilave, me adresë që mund të ndahet
- Formular kontakti me validim, mbrojtje nga spam-i dhe lidhje me vilën që intereson klientin
- Panel administrimi për vilat, tipologjitë, karakteristikat, galerinë dhe kërkesat

## Dokumentet

| Dokumenti | Përmbajtja |
|---|---|
| `docs/Technical_Documentation.pdf` | Struktura, databaza, funksionalitetet, problemet e zgjidhura, rekomandimet |
| `docs/Final_Presentation.pptx` / `.pdf` | Prezantimi i projektit |
| `docs/Security_Checklist.pdf` | Kontrollet e sigurisë |
| `docs/Optimization_Report.pdf` | Performanca para dhe pas |
| `qa/Bug_Report.xlsx` | Gabimet e gjetura dhe testimi në shfletues |

## Struktura

```
barkea_project/       settings, URL-të kryesore
  templates/          faqet HTML; partials/ ka pjesët e përbashkëta
  static/             CSS, JavaScript, fotot e projektit, Bootstrap (vendor/)
resort/               aplikacioni: models, views, forms, admin, media, testet
  management/commands komandat për kopjet e fotove dhe fontin e ikonave
  migrations/         databaza dhe përmbajtja fillestare (4 vila, 14 foto)
qa/                   testi në shfletues dhe Bug_Report.xlsx
docs/                 dokumentet
```

## Nisja lokale

Kërkohet Python 3.12 ose më i ri.

macOS / Linux:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export DJANGO_DEBUG=True
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:DJANGO_DEBUG = "True"
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Faqja hapet te http://127.0.0.1:8000 dhe paneli i administrimit te http://127.0.0.1:8000/admin/. Komanda `migrate` krijon databazën bashkë me vilat dhe fotot fillestare.

Pa `DJANGO_DEBUG=True`, aplikacioni kërkon `DJANGO_SECRET_KEY`. Në prodhim vendos gjithashtu `DJANGO_ALLOWED_HOSTS` si listë hostesh të ndara me presje dhe, kur nevojitet, `DJANGO_CSRF_TRUSTED_ORIGINS` si listë origjinash HTTPS të ndara me presje. Mos përdor vlerën e zhvillimit në prodhim. Pasi hosti të jetë konfiguruar për HTTPS, aktivizo `DJANGO_SECURE_SSL_REDIRECT=True` dhe vendos `DJANGO_HSTS_SECONDS` sipas politikës së hostit.

Mesazhet e kontaktit ruhen në databazë dhe mund të shihen nga admin-i i Django-s. Njoftimi me email është opsional: vendos `CONTACT_NOTIFICATION_EMAIL`, `DJANGO_EMAIL_HOST`, `DJANGO_EMAIL_USER`, `DJANGO_EMAIL_PASSWORD` dhe `DJANGO_DEFAULT_FROM_EMAIL` në mjedisin e hostit; asnjë kredencial nuk duhet ruajtur në Git. Databaza lokale `db.sqlite3` nuk duhet përdorur për të dhëna prodhimi.

## Prodhimi: static dhe media

Para çdo deploy ekzekuto:

```sh
python manage.py migrate
python manage.py collectstatic --noinput
```

`collectstatic` mbledh CSS, JS dhe fotot e projektit te `staticfiles/`, u shton një hash në emër (p.sh. `style.b624a1edde32.css`) dhe i kompreson me Brotli dhe gzip. WhiteNoise i shërben me cache afatgjatë (`immutable`); kur një skedar ndryshon, ndryshon edhe emri, ndaj nuk ka nevojë për `?v=` në template. Pa `collectstatic`, faqja me `DEBUG=False` nuk niset.

Fotot që ngarkohen nga admin-i ruhen te `media/` dhe duhet t'i shërbejë serveri (p.sh. nginx ose "static files mapping" i hostit: `/media/` → dosja `media/`). Nëse hosti nuk e lejon këtë, vendos `DJANGO_SERVE_MEDIA=True`, që Django t'i shërbejë vetë. Kjo zgjidhje është më e ngadaltë, por mjafton për një faqe të vogël.

## Fotot (shpejtësia e ngarkimit)

Fotot origjinale te `barkea_project/static/image/` nuk ndryshohen. Për shpejtësi, faqja u dërgon shfletuesve kopje WebP me cilësi të lartë në disa madhësi (`srcset`), dhe secili shfletues merr madhësinë që i duhet ekranit. Origjinalet përdoren te pamja e plotë e galerisë.

Kur shton ose zëvendëson një foto statike, rindërto kopjet dhe bëj commit edhe `resort/responsive_images.json`:

```sh
python manage.py build_responsive_images
```

## Siguria dhe faqet e gabimeve

- Të gjitha të dhënat sensitive (`DJANGO_SECRET_KEY`, databaza, email-i) lexohen nga mjedisi. Shiko `.env.example` për listën e plotë. `.env`, `db.sqlite3`, `media/` dhe `logs/` nuk shkojnë në Git.
- `DEBUG` është i fikur si parazgjedhje. Pa `DJANGO_DEBUG=True` aplikacioni kërkon `DJANGO_SECRET_KEY` dhe refuzon çelësat e dobët (nën 50 karaktere ose `django-insecure-…`).
- Para publikimit, me variablat e prodhimit të vendosura, ekzekuto `python manage.py check --deploy`. Rezultati duhet të jetë "no issues".
- Faqet e personalizuara: `404.html`, `500.html`, `403.html`, `403_csrf.html` (forma pa token CSRF) dhe `400.html`. Me `DJANGO_DEBUG=True` mund t'i shohësh te `/preview-errors/404/`, `/preview-errors/500/`, `/preview-errors/403/`, `/preview-errors/csrf/` dhe `/preview-errors/400/`.
- Gabimet ruhen te `logs/errors.log`, dhe me `DJANGO_ADMINS` dërgohen edhe me email. Vizitori nuk sheh kurrë detaje teknike.
- Formulari i kontaktit pranon deri në 5 mesazhe në 10 minuta nga e njëjta IP (`CONTACT_RATE_LIMIT`, `CONTACT_RATE_WINDOW`).
- Header-a sigurie: Content-Security-Policy (pa skripte inline), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Cross-Origin-Opener-Policy`.

## Performanca (Detyra 20)

- Bootstrap 5.3.3 dhe Bootstrap Icons 1.11.3 ruhen te `barkea_project/static/vendor/` dhe nuk merren nga CDN-ja. Para se të ruheshin, skedarët u verifikuan me hash-et SRI zyrtare. U hoq vetëm rreshti `sourceMappingURL`.
- Fonti i ikonave është i ndarë në dysh: një pjesë 4,9 KB me ikonat që përdor faqja, dhe fonti i plotë, që shkarkohet vetëm kur shfaqet një ikonë tjetër. Kur shton ikona të reja në template, rindërto pjesën e vogël: `pip install -r requirements-dev.txt`, pastaj `python manage.py build_icon_font`.
- Në `<head>` nuk ka asnjë skript; të gjithë ngarkohen me `defer`.
- Fotot kanë `srcset` (WebP), `loading="lazy"` poshtë pjesës së dukshme, `fetchpriority="high"` për foton kryesore, dhe `width`/`height` te planimetritë.
- Pyetjet në databazë janë të kufizuara me teste (`PerformanceOptimizationTests`). Numri i tyre nuk rritet kur shtohen vila (pa N+1).
- Raporti me matjet para dhe pas është te `docs/Optimization_Report.pdf`.

## Testimi në shfletues (Detyra 19)

Skripti `qa/cross_browser_test.mjs` teston faqet në Chromium (Chrome/Edge), Firefox dhe WebKit (Safari), në 4 madhësi ekrani (375, 768, 1366 dhe 1920px). Kontrollon:
- statusin e faqeve, gabimet JavaScript, fotot, tekstin alternativ dhe lidhjet
- lëvizjen anash në ekran
- menunë, kërkimin dhe filtrat, galerinë, planimetritë dhe formularin e kontaktit

```sh
cd qa
npm install
npx playwright install
node cross_browser_test.mjs http://127.0.0.1:8000
```

Rezultatet ruhen te `qa/results.json`. Gabimet e gjetura, me hapat e riprodhimit, prioritetin dhe zgjidhjen, janë te `qa/Bug_Report.xlsx`.

## Testet

```sh
python manage.py test
```

94 teste kontrollojnë faqet, kërkimin, formularin, fotot, sigurinë dhe numrin e pyetjeve në databazë.
