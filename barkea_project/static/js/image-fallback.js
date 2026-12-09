// Detyra 17: nëse një foto nuk ngarkohet (skedar i fshirë, lidhje e prishur), shfaq placeholder-in.
// Ngarkohet në <head> që të kapë edhe fotot e para. Është skedar i jashtëm (jo inline), që
// Content-Security-Policy të mund t'i bllokojë të gjitha skriptet inline (Detyra 18).
(function () {
    var placeholder = document.documentElement.getAttribute('data-image-fallback');
    if (!placeholder) return;
    document.addEventListener('error', function (event) {
        var img = event.target;
        if (img.tagName !== 'IMG' || img.dataset.fallbackApplied) return;
        img.dataset.fallbackApplied = 'true';
        img.removeAttribute('srcset');
        img.src = placeholder;
    }, true);
})();
