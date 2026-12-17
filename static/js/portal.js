/* portal.js — Portal de clientes: ojo de la clave, botón «Enviando…», selector de empresa
 * y motivo obligatorio al rechazar una cotización. Sin dependencias. */
(function () {
    'use strict';

    document.querySelectorAll('[data-ver-clave]').forEach(function (boton) {
        boton.addEventListener('click', function () {
            var campo = boton.parentElement.querySelector('input');
            var ver = campo.type === 'password';
            campo.type = ver ? 'text' : 'password';
            boton.setAttribute('aria-pressed', ver ? 'true' : 'false');
            boton.setAttribute('aria-label', ver ? 'Ocultar clave' : 'Mostrar clave');
        });
    });

    // Registro: «Empresa» pide RUC y razón social; «Persona natural», DNI.
    var registro = document.querySelector('[data-registro]');
    if (registro) {
        var titulo = registro.querySelector('[data-titulo-persona]');
        var aplicar = function () {
            var marcado = registro.querySelector('input[name="tipo_persona"]:checked');
            var tipo = marcado ? marcado.value : 'empresa';
            registro.querySelectorAll('[data-solo]').forEach(function (bloque) {
                var ver = bloque.getAttribute('data-solo') === tipo;
                bloque.hidden = !ver;
                bloque.querySelectorAll('input').forEach(function (i) { i.disabled = !ver; });
            });
            if (titulo) titulo.textContent = tipo === 'empresa' ? 'Persona de contacto' : 'Tus datos';
        };
        registro.querySelectorAll('input[name="tipo_persona"]').forEach(function (r) { r.addEventListener('change', aplicar); });
        aplicar();

        // Solo dígitos en RUC, DNI y celular.
        registro.querySelectorAll('input[inputmode="numeric"], input[inputmode="tel"]').forEach(function (i) {
            i.addEventListener('input', function () { i.value = i.value.replace(/\D/g, ''); });
        });

        var clave = registro.querySelector('input[name="clave"]');
        var fuerza = registro.querySelector('[data-fuerza]');
        if (clave && fuerza) {
            var texto = fuerza.querySelector('small');
            clave.addEventListener('input', function () {
                var v = clave.value, n = 0;
                if (v.length >= 10) n++;
                if (/[A-Za-z]/.test(v) && /\d/.test(v)) n++;
                if (v.length >= 14 || /[^A-Za-z0-9]/.test(v)) n++;
                if (v.length < 10) n = Math.min(n, 1);
                fuerza.setAttribute('data-nivel', v ? String(Math.max(n, 1)) : '0');
                texto.textContent = !v ? 'Mínimo 10 caracteres; mezcla letras y números.' : ['Débil', 'Débil', 'Aceptable', 'Fuerte'][n];
            });
        }
    }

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

    // Tablero: los números de los indicadores suben desde 0 (sin movimiento si el usuario lo desactiva).
    if (!window.matchMedia || !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
        document.querySelectorAll('[data-cuenta]').forEach(function (el) {
            var meta = parseInt(el.textContent, 10);
            if (!isFinite(meta) || meta < 2) return;
            var t0 = null;
            el.textContent = '0';
            var paso = function (t) {
                if (t0 === null) t0 = t;
                var p = Math.min((t - t0) / 900, 1);
                el.textContent = String(Math.round(meta * (1 - Math.pow(1 - p, 3))));
                if (p < 1) requestAnimationFrame(paso); else el.textContent = String(meta);
            };
            requestAnimationFrame(paso);
        });
    }

    // Menú lateral: plegar a íconos y recordarlo.
    document.querySelectorAll('[data-plegar-menu]').forEach(function (boton) {
        boton.addEventListener('click', function () {
            var raiz = document.documentElement;
            var plegado = raiz.getAttribute('data-menu') === 'plegado';
            if (plegado) raiz.removeAttribute('data-menu'); else raiz.setAttribute('data-menu', 'plegado');
            try { localStorage.setItem('portal-menu', plegado ? '0' : '1'); } catch (e) { /* sin almacenamiento */ }
        });
    });
})();
