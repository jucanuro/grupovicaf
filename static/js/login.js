/* login.js — pantalla de acceso del LIMS (VCF-LIMS).
 * Ojo para ver/ocultar la contraseña, aviso de Bloq Mayús, botón «cargando»
 * al enviar y el reloj del panel de marca. */
(function () {
    'use strict';

    document.addEventListener('DOMContentLoaded', function () {
        var clave = document.getElementById('lg-clave');
        var ojo = document.querySelector('[data-ojo]');
        var mayus = document.querySelector('[data-mayus]');
        var form = document.querySelector('[data-login]');
        var enviar = document.querySelector('[data-enviar]');

        // Foco inicial solo en PC (en el celular abriría el teclado de golpe).
        if (form && window.matchMedia && window.matchMedia('(min-width: 1025px)').matches) {
            var primero = form.hasAttribute('data-error') ? clave : document.getElementById('lg-usuario');
            if (primero) primero.focus();
        }

        // Ver / ocultar contraseña (el cursor se queda donde estaba).
        if (clave && ojo) {
            ojo.addEventListener('click', function () {
                var ver = clave.type === 'password';
                var ini = clave.selectionStart, fin = clave.selectionEnd;
                clave.type = ver ? 'text' : 'password';
                var texto = ver ? 'Ocultar contraseña' : 'Mostrar contraseña';
                ojo.setAttribute('aria-pressed', ver ? 'true' : 'false');
                ojo.setAttribute('aria-label', texto);
                ojo.setAttribute('title', texto);
                clave.focus();
                try { clave.setSelectionRange(ini, fin); } catch (e) { /* sin selección */ }
            });
        }

        // Aviso de Bloq Mayús mientras se escribe la contraseña.
        if (clave && mayus) {
            var revisar = function (e) {
                if (e.getModifierState) mayus.hidden = !e.getModifierState('CapsLock');
            };
            clave.addEventListener('keydown', revisar);
            clave.addEventListener('keyup', revisar);
            clave.addEventListener('blur', function () { mayus.hidden = true; });
        }

        // Al enviar: la contraseña vuelve a ocultarse (que el navegador no la
        // guarde como texto) y el botón muestra que está entrando.
        if (form && enviar) {
            form.addEventListener('submit', function (e) {
                if (!form.checkValidity()) {
                    e.preventDefault();
                    var vacio = form.querySelector('input:invalid');
                    if (vacio) vacio.focus();
                    return;
                }
                if (clave) clave.type = 'password';
                enviar.classList.add('is-cargando');
                var t = enviar.querySelector('.lg-boton__texto');
                if (t) t.textContent = 'Entrando…';
            });
            // Si el navegador vuelve atrás desde la caché, el botón no queda pegado.
            window.addEventListener('pageshow', function () {
                enviar.classList.remove('is-cargando');
                var t = enviar.querySelector('.lg-boton__texto');
                if (t) t.textContent = 'Entrar al sistema';
            });
        }

        // Reloj y fecha del panel de marca.
        var hora = document.querySelector('[data-reloj]');
        var fecha = document.querySelector('[data-fecha]');
        if (hora) {
            var pintar = function () {
                var ahora = new Date();
                hora.textContent = String(ahora.getHours()).padStart(2, '0') + ':' +
                    String(ahora.getMinutes()).padStart(2, '0');
                if (fecha) {
                    try {
                        fecha.textContent = ahora.toLocaleDateString('es-PE', {
                            weekday: 'long', day: 'numeric', month: 'long', year: 'numeric'
                        });
                    } catch (e) { /* navegador sin Intl */ }
                }
            };
            pintar();
            setInterval(pintar, 1000);
        }
    });
})();
