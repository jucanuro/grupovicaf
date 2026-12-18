/* Correo VICAF · HU-LIMS-61: la línea entre la lista y la lectura se arrastra
   para ensanchar una u otra. El ancho se recuerda en este navegador; doble clic
   vuelve al de siempre; con el foco, ← y → la mueven de 20 en 20 px. */
(function () {
    'use strict';

    var paneles = document.querySelector('.paneles');
    var lista = paneles && paneles.querySelector(':scope > .lista');
    var lectura = paneles && paneles.querySelector(':scope > .lectura');
    if (!lista || !lectura) { return; }

    var CLAVE = 'correo.ancho_lista';
    var MINIMO = 300;
    var LECTURA_MINIMA = 420;
    var PASO = 20;

    var divisoria = document.createElement('div');
    divisoria.className = 'divisoria';
    divisoria.tabIndex = 0;
    divisoria.setAttribute('role', 'separator');
    divisoria.setAttribute('aria-orientation', 'vertical');
    divisoria.setAttribute('aria-label', 'Ancho de la lista (arrastra; doble clic restablece)');
    divisoria.title = 'Arrastra para cambiar el ancho · doble clic restablece';
    divisoria.setAttribute('data-divisoria', '');
    var agarre = document.createElement('span');
    agarre.className = 'divisoria__agarre';
    agarre.setAttribute('aria-hidden', 'true');
    divisoria.appendChild(agarre);
    lista.appendChild(divisoria);

    var visible = function () { return divisoria.offsetParent !== null; };
    // Lo que suman lista + lectura: la lista toma hasta el 60 % y deja a la lectura al menos 420 px.
    var maximo = function () {
        var total = lista.getBoundingClientRect().width + lectura.getBoundingClientRect().width;
        return Math.max(MINIMO, Math.min(Math.round(total * 0.6), total - LECTURA_MINIMA));
    };
    // El ancho fijado (no el que se ve: la rejilla anima el cambio).
    var actual = function () {
        var fijado = parseInt(paneles.style.getPropertyValue('--ancho-lista'), 10);
        return fijado || Math.round(lista.getBoundingClientRect().width);
    };
    var sinAnimar = function (hacer) {
        paneles.classList.add('paneles--sin-animar');
        hacer();
        window.requestAnimationFrame(function () {
            window.requestAnimationFrame(function () { paneles.classList.remove('paneles--sin-animar'); });
        });
    };
    var pintarAria = function () {
        divisoria.setAttribute('aria-valuemin', MINIMO);
        divisoria.setAttribute('aria-valuemax', maximo());
        divisoria.setAttribute('aria-valuenow', actual());
    };
    var poner = function (ancho, recordar) {
        ancho = Math.round(Math.max(MINIMO, Math.min(maximo(), ancho)));
        paneles.style.setProperty('--ancho-lista', ancho + 'px');
        if (recordar) {
            try { window.localStorage.setItem(CLAVE, String(ancho)); } catch (e) { /* sin almacenamiento */ }
        }
        pintarAria();
        return ancho;
    };
    var restablecer = function () {
        paneles.style.removeProperty('--ancho-lista');
        try { window.localStorage.removeItem(CLAVE); } catch (e) { /* sin almacenamiento */ }
        pintarAria();
    };
    var guardado = function () {
        try { return parseInt(window.localStorage.getItem(CLAVE) || '', 10) || 0; } catch (e) { return 0; }
    };

    var aplicarGuardado = function () {
        if (guardado() && visible()) { sinAnimar(function () { poner(guardado(), false); }); } else { pintarAria(); }
    };
    aplicarGuardado();
    window.addEventListener('resize', aplicarGuardado);

    divisoria.addEventListener('pointerdown', function (e) {
        if (e.button !== 0) { return; }
        e.preventDefault();
        divisoria.setPointerCapture(e.pointerId);
        divisoria.focus({ preventScroll: true });
        paneles.classList.add('paneles--arrastrando');
        var x0 = e.clientX;
        var ancho0 = actual();
        var mover = function (ev) { poner(ancho0 + ev.clientX - x0, false); };
        var soltar = function () {
            paneles.classList.remove('paneles--arrastrando');
            divisoria.removeEventListener('pointermove', mover);
            divisoria.removeEventListener('pointerup', soltar);
            divisoria.removeEventListener('pointercancel', soltar);
            poner(actual(), true);
        };
        divisoria.addEventListener('pointermove', mover);
        divisoria.addEventListener('pointerup', soltar);
        divisoria.addEventListener('pointercancel', soltar);
    });
    divisoria.addEventListener('dblclick', restablecer);
    divisoria.addEventListener('keydown', function (e) {
        if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
            e.preventDefault();
            poner(actual() + (e.key === 'ArrowRight' ? PASO : -PASO), true);
        } else if (e.key === 'Home' || e.key === 'Enter') {
            e.preventDefault();
            restablecer();
        }
    });
}());
