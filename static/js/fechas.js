/**
 * Campos de fecha en todo el sistema (LIMS, correo, capacitaciones y portal).
 *
 * 1. El mini calendario (showPicker) se abre al tocar el icono, o al tocar cualquier parte del campo en pantallas
 *    táctiles. Con mouse, un clic en el día, mes o año deja escribir con el teclado (antes el calendario se abría
 *    encima y no dejaba teclear).
 * 2. El año queda en 4 dígitos (min 1900-01-01, max 2100-12-31 si la página no puso otros).
 * 3. Mientras se escribe el año, el navegador avisa «cambió» con 0002, 0020, 0202…: esos avisos se
 *    detienen aquí (antes que los de la página), para que nada redibuje la fila, envíe el filtro o
 *    copie la fecha a otras filas con un año a medias. Se avisa cuando el año ya está completo.
 */
(function () {
    'use strict';

    var TIPOS = { date: ['1900-01-01', '2100-12-31'], 'datetime-local': ['1900-01-01T00:00', '2100-12-31T23:59'] };
    var ANIO_MIN = 1900, ANIO_MAX = 2100;

    function esFecha(el) {
        return el && el.tagName === 'INPUT' && Object.prototype.hasOwnProperty.call(TIPOS, el.type);
    }

    function completa(valor) {
        if (!valor) return true;   // vaciar el campo es válido
        var m = /^(\d{4,})-\d{2}-\d{2}/.exec(valor);
        if (!m) return false;
        var anio = parseInt(m[1], 10);
        return anio >= ANIO_MIN && anio <= ANIO_MAX;
    }

    function preparar(el) {
        if (!esFecha(el) || el.dataset.fechaLista) return;
        el.dataset.fechaLista = '1';
        var r = TIPOS[el.type];
        if (!el.min) el.min = r[0];
        if (!el.max) el.max = r[1];
    }

    function prepararTodo(raiz) {
        (raiz || document).querySelectorAll('input[type="date"], input[type="datetime-local"]').forEach(preparar);
    }

    document.addEventListener('focusin', function (e) { preparar(e.target); }, true);
    document.addEventListener('pointerdown', function (e) { preparar(e.target); }, true);

    var tactil = false;
    document.addEventListener('pointerdown', function (e) { tactil = e.pointerType === 'touch' || e.pointerType === 'pen'; }, true);

    // Mini calendario: en táctil al tocar el campo; con mouse solo en la zona del icono (los ~40 px de la derecha),
    // así un clic sobre la fecha deja escribirla con el teclado.
    document.addEventListener('click', function (e) {
        var el = e.target;
        if (!esFecha(el) || el.disabled || el.readOnly || typeof el.showPicker !== 'function') return;
        var r = el.getBoundingClientRect();
        var enIcono = e.clientX >= r.right - 40 || e.detail === 0;   // detail 0 = activado con teclado
        if (!tactil && !enIcono) return;
        try { el.showPicker(); } catch (err) { /* sin gesto válido o no soportado: queda el campo normal */ }
    });

    ['input', 'change'].forEach(function (tipo) {
        document.addEventListener(tipo, function (e) {
            if (esFecha(e.target) && !completa(e.target.value)) e.stopImmediatePropagation();
        }, true);
    });

    window.VicafFecha = { completa: completa, preparar: prepararTodo };

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { prepararTodo(); });
    else prepararTodo();
})();
