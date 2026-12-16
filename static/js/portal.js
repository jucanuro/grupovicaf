/* portal.js — Portal de clientes: ojo de la clave, botón «Enviando…», selector de empresa
 * y motivo obligatorio al rechazar una cotización. Sin dependencias. */
(function () {
    'use strict';

    document.querySelectorAll('[data-ver-clave]').forEach(function (boton) {
        boton.addEventListener('click', function () {
            var campo = boton.parentElement.querySelector('input');
            var ver = campo.type === 'password';
            campo.type = ver ? 'text' : 'password';
            boton.setAttribute('aria-label', ver ? 'Ocultar clave' : 'Mostrar clave');
        });
    });

    document.querySelectorAll('form').forEach(function (form) {
        form.addEventListener('submit', function (ev) {
            var boton = ev.submitter;
            if (boton && boton.dataset.enviando) {
                setTimeout(function () { boton.disabled = true; boton.textContent = boton.dataset.enviando; }, 0);
            }
        });
    });

    document.querySelectorAll('[data-autoenviar]').forEach(function (select) {
        select.addEventListener('change', function () { select.form.submit(); });
    });

    var responder = document.querySelector('[data-responder]');
    if (responder) {
        var motivo = responder.querySelector('[data-motivo]');
        var rechazar = responder.querySelector('[data-rechazar]');
        rechazar.addEventListener('click', function (ev) {
            if (motivo.hidden) {
                ev.preventDefault();
                motivo.hidden = false;
                motivo.querySelector('textarea').focus();
                rechazar.textContent = 'Confirmar rechazo';
            }
        });
    }
})();
