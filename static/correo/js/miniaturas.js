/* Miniatura con el contenido de la primera página de los PDF adjuntos (pdf.js, sin plugin del navegador).
 * Si algo falla (archivo protegido, navegador viejo) se queda el icono del tipo. */
(function () {
    'use strict';
    var BASE = document.documentElement.getAttribute('data-pdfjs');
    if (!BASE) { return; }
    var cargando = null;

    function pdfjs() {
        if (!cargando) {
            cargando = import(BASE + 'pdf.min.mjs').then(function (lib) {
                lib.GlobalWorkerOptions.workerSrc = BASE + 'pdf.worker.min.mjs';
                return lib;
            });
        }
        return cargando;
    }

    function dibujar(lienzo) {
        if (lienzo.dataset.listo) { return; }
        lienzo.dataset.listo = '1';
        pdfjs().then(function (lib) {
            return lib.getDocument({ url: lienzo.getAttribute('data-miniatura-pdf'), isEvalSupported: false }).promise;
        }).then(function (doc) {
            return doc.getPage(1).then(function (pagina) {
                var cont = lienzo.parentElement;
                var ancho = cont.clientWidth || 200;
                var base = pagina.getViewport({ scale: 1 });
                var escala = (ancho / base.width) * (window.devicePixelRatio || 1);
                var vista = pagina.getViewport({ scale: escala });
                lienzo.width = Math.floor(vista.width);
                lienzo.height = Math.floor(vista.height);
                return pagina.render({ canvasContext: lienzo.getContext('2d'), viewport: vista }).promise.then(function () {
                    lienzo.hidden = false;
                    var respaldo = cont.querySelector('[data-miniatura-respaldo]');
                    if (respaldo) { respaldo.hidden = true; }
                    doc.destroy();
                });
            });
        }).catch(function () { /* queda el icono */ });
    }

    var observador = ('IntersectionObserver' in window) ? new IntersectionObserver(function (entradas) {
        entradas.forEach(function (e) {
            if (!e.isIntersecting) { return; }
            observador.unobserve(e.target);
            var lienzo = e.target.querySelector('canvas[data-miniatura-pdf]');
            if (lienzo) { dibujar(lienzo); }
        });
    }, { rootMargin: '200px' }) : null;

    function buscar(raiz) {
        raiz.querySelectorAll('canvas[data-miniatura-pdf]').forEach(function (c) {
            if (c.dataset.visto) { return; }
            c.dataset.visto = '1';
            if (observador) { observador.observe(c.parentElement); } else { dibujar(c); }
        });
    }

    buscar(document);
    // La lectura puede cargarse sin recargar la página.
    new MutationObserver(function () { buscar(document); }).observe(document.body, { childList: true, subtree: true });
})();
