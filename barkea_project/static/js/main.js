function initImageFallback() {
    // Detyra 17: nëse një foto nuk ngarkohet (skedar i fshirë, lidhje e prishur), shfaq placeholder-in.
    // Detyra 20: ishte skedar më vete në <head> që bllokonte shfaqjen e faqes; tani ngarkohet bashkë
    // me main.js në fund të faqes dhe kontrollon edhe fotot që kanë dështuar para se të ngarkohej.
    const placeholder = document.documentElement.dataset.imageFallback;
    if (!placeholder) return;

    function useFallback(img) {
        if (img.dataset.fallbackApplied) return;
        img.dataset.fallbackApplied = 'true';
        img.removeAttribute('srcset');
        img.src = placeholder;
    }

    document.addEventListener('error', function (event) {
        if (event.target.tagName === 'IMG') useFallback(event.target);
    }, true);
    Array.from(document.images).forEach(function (img) {
        if (img.complete && img.naturalWidth === 0 && img.getAttribute('src')) useFallback(img);
    });
}

function initVillaFilters() {
    // Filtrimi bëhet në server (Detyra 16). JS vetëm e bën më të shpejtë për t'u përdorur:
    // dropdown-et aplikohen sapo ndryshojnë dhe parametrat bosh nuk dalin në URL.
    const form = document.getElementById('villa-filter');
    if (!form) return;

    form.addEventListener('change', function (event) {
        if (event.target.matches('select')) form.requestSubmit();
    });

    form.addEventListener('submit', function () {
        Array.from(form.elements).forEach(function (field) {
            if (field.name && !field.value.trim()) field.disabled = true;
        });
    });

    // Kur faqja rikthehet nga cache (butoni Back), fushat duhet të jenë sërish aktive.
    window.addEventListener('pageshow', function () {
        Array.from(form.elements).forEach(function (field) { field.disabled = false; });
    });
}

function initGalleryFilters() {
    const filterGroup = document.getElementById('gallery-filters');
    const grid = document.getElementById('gallery-grid');
    if (!filterGroup || !grid) return;

    const buttons = Array.from(filterGroup.querySelectorAll('[data-filter]'));
    const items = Array.from(grid.querySelectorAll('[data-gallery-item]'));
    const results = document.getElementById('gallery-results');

    function applyFilter(activeButton) {
        const category = activeButton.dataset.filter;
        let visibleCount = 0;

        buttons.forEach(function (button) {
            const active = button === activeButton;
            button.classList.toggle('btn-primary', active);
            button.classList.toggle('btn-outline-secondary', !active);
            button.setAttribute('aria-pressed', String(active));
        });

        items.forEach(function (item) {
            const visible = category === 'all' || item.dataset.category === category;
            item.hidden = !visible;
            if (visible) visibleCount += 1;
        });

        if (results) {
            const categoryLabel = activeButton.textContent.trim();
            results.textContent = category === 'all'
                ? `Showing all ${visibleCount} photos.`
                : `Showing ${visibleCount} ${categoryLabel.toLowerCase()} photos.`;
        }
    }

    filterGroup.addEventListener('click', function (event) {
        const button = event.target.closest('[data-filter]');
        if (button && filterGroup.contains(button)) applyFilter(button);
    });
}

function initGalleryLightbox() {
    const grid = document.getElementById('gallery-grid');
    const dialog = document.getElementById('gallery-lightbox');
    if (!grid || !dialog || typeof dialog.showModal !== 'function') return;

    const image = document.getElementById('lightbox-image');
    const caption = document.getElementById('lightbox-caption');
    const position = document.getElementById('lightbox-position');
    const closeButton = dialog.querySelector('[data-lightbox-close]');
    const previousButton = dialog.querySelector('[data-lightbox-previous]');
    const nextButton = dialog.querySelector('[data-lightbox-next]');
    let activeImages = [];
    let activeIndex = 0;
    let returnFocus = null;

    function getVisibleImages() {
        return Array.from(grid.querySelectorAll('[data-gallery-open]')).filter(function (button) {
            return !button.closest('[data-gallery-item]').hidden;
        });
    }

    function showImage() {
        const trigger = activeImages[activeIndex];
        if (!trigger) return;

        image.src = trigger.dataset.galleryFull;
        image.alt = trigger.dataset.galleryAlt;
        caption.textContent = trigger.dataset.galleryCaption;
        position.textContent = `${activeIndex + 1} / ${activeImages.length}`;
        previousButton.hidden = activeImages.length < 2;
        nextButton.hidden = activeImages.length < 2;
    }

    function moveImage(direction) {
        if (activeImages.length < 2) return;
        activeIndex = (activeIndex + direction + activeImages.length) % activeImages.length;
        showImage();
    }

    grid.addEventListener('click', function (event) {
        const trigger = event.target.closest('[data-gallery-open]');
        if (!trigger || !grid.contains(trigger)) return;

        activeImages = getVisibleImages();
        activeIndex = activeImages.indexOf(trigger);
        returnFocus = trigger;
        showImage();
        dialog.showModal();
        closeButton.focus();
    });

    previousButton.addEventListener('click', function () {
        moveImage(-1);
    });
    nextButton.addEventListener('click', function () {
        moveImage(1);
    });
    closeButton.addEventListener('click', function () {
        dialog.close();
    });
    dialog.addEventListener('click', function (event) {
        if (event.target === dialog) dialog.close();
    });
    dialog.addEventListener('keydown', function (event) {
        if (event.key === 'ArrowLeft') {
            event.preventDefault();
            moveImage(-1);
        } else if (event.key === 'ArrowRight') {
            event.preventDefault();
            moveImage(1);
        }
    });
    dialog.addEventListener('close', function () {
        image.removeAttribute('src');
        activeImages = [];
        if (returnFocus) returnFocus.focus();
        returnFocus = null;
    });
}

function initMobileNavigation() {
    const navigation = document.getElementById('mainNavbar');
    if (!navigation || !window.bootstrap) return;

    // Mbyll panelin anësor kur zgjidhet një lidhje (vetëm në celular/tablet).
    const offcanvas = window.bootstrap.Offcanvas.getOrCreateInstance(navigation);
    navigation.addEventListener('click', function (event) {
        const link = event.target.closest('a[href]');
        if (link && window.matchMedia('(max-width: 991.98px)').matches) {
            offcanvas.hide();
        }
    });
}

function initMessageToasts() {
    if (!window.bootstrap || !window.bootstrap.Toast) return;

    document.querySelectorAll('.site-toast').forEach(function (toast) {
        window.bootstrap.Toast.getOrCreateInstance(toast).show();
    });
}

// Ruan lartësinë reale të menusë, që fotoja kryesore të zërë saktë pjesën tjetër të ekranit.
function initHeaderHeight() {
    const header = document.querySelector('header.sticky-top');
    if (!header) return;

    const setHeight = function (height) {
        document.documentElement.style.setProperty('--barkea-header-h', `${Math.round(height)}px`);
    };
    // Detyra 20: ResizeObserver e jep lartësinë pa e detyruar shfletuesin të rillogarisë faqen
    // menjëherë (offsetHeight gjatë ngarkimit shkaktonte "forced reflow").
    if (window.ResizeObserver) {
        new ResizeObserver(function (entries) {
            const box = entries[0].borderBoxSize && entries[0].borderBoxSize[0];
            setHeight(box ? box.blockSize : header.offsetHeight);
        }).observe(header);
    } else {
        setHeight(header.offsetHeight);
        window.addEventListener('resize', function () { setHeight(header.offsetHeight); });
    }
}

function initSiteInteractions() {
    initImageFallback();
    initHeaderHeight();
    initVillaFilters();
    initGalleryFilters();
    initGalleryLightbox();
    initMobileNavigation();
    initMessageToasts();
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initSiteInteractions, { once: true });
} else {
    initSiteInteractions();
}
