/* Visor de PDF del correo con pdf.js: no depende del visor del navegador (ni de su CSP ni del móvil).
 * Si pdf.js falla se vuelve al iframe normal. */
(function () {
    'use strict';
    var cont = document.querySelector('[data-visor-pdf]');
    if (!cont) { return; }
    var url = cont.getAttribute('data-visor-pdf');
    var BASE = cont.getAttribute('data-pdfjs');
    var herramientas = document.querySelector('[data-herramientas]');
    var paginado = document.querySelector('[data-paginado]');
    var zoom = 1;
    var paginas = [];      // {caja, lienzo, num, hecho}
    var doc = null;
    var lib = null;
    var relacion = 1.414;  // alto/ancho de la primera página
    var generacion = 0;

    function respaldo() {
        cont.innerHTML = '';
        var f = document.createElement('iframe');
        f.src = url;
        f.title = 'Vista previa';
        f.style.cssText = 'width:100%;height:100%;border:0;background:#fff';
        cont.style.padding = '0';
        cont.appendChild(f);
        if (herramientas) { herramientas.hidden = true; }
    }

    function anchoBase() {
        return Math.min(Math.max(cont.clientWidth - 24, 280), 980) * zoom;
    }

    function medir() {
        var ancho = anchoBase();
        paginas.forEach(function (p) {
            p.caja.style.width = ancho + 'px';
            p.caja.style.height = (ancho * (p.relacion || relacion)) + 'px';
        });
    }

    function dibujar(p) {
        var mia = generacion;
        doc.getPage(p.num).then(function (pagina) {
            if (mia !== generacion) { return; }
            var base = pagina.getViewport({ scale: 1 });
            p.relacion = base.height / base.width;
            var ancho = anchoBase();
            p.caja.style.width = ancho + 'px';
            p.caja.style.height = (ancho * p.relacion) + 'px';
            var escala = (ancho / base.width) * (window.devicePixelRatio || 1);
            var vista = pagina.getViewport({ scale: escala });
            var lienzo = document.createElement('canvas');
            lienzo.width = Math.floor(vista.width);
            lienzo.height = Math.floor(vista.height);
            return pagina.render({ canvasContext: lienzo.getContext('2d'), viewport: vista }).promise.then(function () {
                if (mia !== generacion) { return; }
                p.caja.innerHTML = '';
                p.caja.appendChild(lienzo);
                p.hecho = true;
            });
        }).catch(function () { /* esa página queda en blanco */ });
    }

    var observador = ('IntersectionObserver' in window) ? new IntersectionObserver(function (entradas) {
        entradas.forEach(function (e) {
            var p = e.target._pagina;
            if (e.isIntersecting && !p.hecho && !p.pedida) { p.pedida = true; dibujar(p); }
        });
    }, { root: cont, rootMargin: '600px' }) : null;

    function armar() {
        generacion += 1;
        cont.innerHTML = '';
        paginas = [];
        for (var n = 1; n <= doc.numPages; n++) {
            var caja = document.createElement('div');
            caja.className = 'visor__pagina';
            caja.setAttribute('data-num', n);
            var p = { caja: caja, num: n, hecho: false, pedida: false, relacion: relacion };
            caja._pagina = p;
            paginas.push(p);
            cont.appendChild(caja);
        }
        medir();
        paginas.forEach(function (p) {
            if (observador) { observador.observe(p.caja); } else { p.pedida = true; dibujar(p); }
        });
        actualizarPaginado();
    }

    function actualizarPaginado() {
        if (!paginado || !doc) { return; }
        var tope = cont.scrollTop + cont.clientHeight / 3;
        var actual = 1;
        for (var i = 0; i < paginas.length; i++) {
            if (paginas[i].caja.offsetTop <= tope) { actual = paginas[i].num; } else { break; }
        }
        paginado.textContent = 'Página ' + actual + ' / ' + doc.numPages;
    }

    cont.addEventListener('scroll', actualizarPaginado, { passive: true });
    document.querySelectorAll('[data-zoom]').forEach(function (b) {
        b.addEventListener('click', function () {
            var delta = b.getAttribute('data-zoom') === '+' ? 0.2 : -0.2;
            zoom = Math.min(3, Math.max(0.4, Math.round((zoom + delta) * 10) / 10));
            if (doc) { armar(); }
        });
    });
    window.addEventListener('resize', function () { if (doc) { medir(); } });

    cont.innerHTML = '<p class="visor__cargando">Cargando documento…</p>';
    import(BASE + 'pdf.min.mjs').then(function (m) {
        lib = m;
        lib.GlobalWorkerOptions.workerSrc = BASE + 'pdf.worker.min.mjs';
        return lib.getDocument({ url: url, isEvalSupported: false }).promise;
    }).then(function (d) {
        doc = d;
        return doc.getPage(1).then(function (p1) {
            var v = p1.getViewport({ scale: 1 });
            relacion = v.height / v.width;
            if (herramientas) { herramientas.hidden = false; }
            armar();
        });
    }).catch(respaldo);
})();
