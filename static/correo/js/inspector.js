/* Rediseño «Zero-Scroll» del correo: panel izquierdo plegable, inspector con pestañas, ventanas flotantes,
 * ventana de requerimiento de ensayo y atajos. Todo es mejora progresiva: sin JS, las páginas siguen funcionando. */
(function () {
    'use strict';

    function leer(clave) { try { return window.localStorage.getItem(clave); } catch (e) { return null; } }
    function guardar(clave, valor) { try { window.localStorage.setItem(clave, valor); } catch (e) { /* sin almacenamiento */ } }

    // ----------------------------------------------------------------- panel izquierdo (carpetas y calendario)
    var app = document.querySelector('.app');
    var botonLateral = document.querySelector('[data-lateral-alternar]');
    var botonCal = document.querySelector('[data-calendario-abrir]');
    var calendario = document.querySelector('[data-mini-cal]');

    function cerrarCalendario() {
        if (calendario) { calendario.classList.remove('mini-cal--flotante'); }
        if (botonCal) { botonCal.setAttribute('aria-expanded', 'false'); }
    }
    if (app && botonLateral) {
        var ponerLateral = function (plegado) {
            app.classList.toggle('app--lateral-plegado', plegado);
            botonLateral.setAttribute('aria-pressed', plegado ? 'true' : 'false');
            cerrarCalendario();
        };
        ponerLateral(leer('correo:lateral') === 'plegado');
        botonLateral.addEventListener('click', function () {
            var plegar = !app.classList.contains('app--lateral-plegado');
            ponerLateral(plegar);
            guardar('correo:lateral', plegar ? 'plegado' : 'abierto');
        });
    }
    if (botonCal && calendario) {
        botonCal.addEventListener('click', function (e) {
            e.stopPropagation();
            var abierto = calendario.classList.toggle('mini-cal--flotante');
            botonCal.setAttribute('aria-expanded', abierto ? 'true' : 'false');
        });
        document.addEventListener('click', function (e) {
            if (!calendario.contains(e.target) && e.target !== botonCal) { cerrarCalendario(); }
        });
    }

    // ----------------------------------------------------------------- inspector (panel derecho)
    var paneles = document.querySelector('[data-paneles]');
    var inspector = document.querySelector('[data-inspector]');
    if (paneles && inspector) {
        var estado = {
            plegado: leer('correo:inspector') === null ? window.innerWidth < 1600 : leer('correo:inspector') === 'plegado',
            pestana: leer('correo:pestana') || 'gestion'
        };
        var pestanas = inspector.querySelectorAll('.pestana[data-pestana]');
        var secciones = inspector.querySelectorAll('[data-panel]');
        var interruptores = document.querySelectorAll('[data-inspector-alternar]');

        var pintarInspector = function () {
            paneles.classList.toggle('paneles--plegado', estado.plegado);
            interruptores.forEach(function (b) { b.setAttribute('aria-pressed', estado.plegado ? 'false' : 'true'); });
            pestanas.forEach(function (p) {
                var activa = p.getAttribute('data-pestana') === estado.pestana;
                p.setAttribute('aria-selected', activa ? 'true' : 'false');
                p.tabIndex = activa ? 0 : -1;
            });
            secciones.forEach(function (s) { s.hidden = s.getAttribute('data-panel') !== estado.pestana; });
        };
        var recordar = function () {
            guardar('correo:inspector', estado.plegado ? 'plegado' : 'abierto');
            guardar('correo:pestana', estado.pestana);
        };
        pintarInspector();

        inspector.querySelectorAll('[data-pestana]').forEach(function (b) {
            b.addEventListener('click', function () {
                estado.pestana = b.getAttribute('data-pestana');
                estado.plegado = false;
                pintarInspector();
                recordar();
            });
        });
        interruptores.forEach(function (b) {
            b.addEventListener('click', function () {
                estado.plegado = !estado.plegado;
                pintarInspector();
                recordar();
            });
        });
        document.querySelectorAll('[data-abrir-tarea]').forEach(function (b) {
            b.addEventListener('click', function () {
                estado.pestana = 'lab';
                estado.plegado = false;
                pintarInspector();
                recordar();
                var campo = inspector.querySelector('[data-tarea-input]');
                if (campo) { window.setTimeout(function () { campo.focus(); }, 60); }
            });
        });
    }

    // ----------------------------------------------------------------- ventanas flotantes (popover)
    var popovers = function () { return document.querySelectorAll('details[data-popover]'); };
    document.addEventListener('click', function (e) {
        popovers().forEach(function (p) { if (p.open && !p.contains(e.target)) { p.open = false; } });
    });
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') { popovers().forEach(function (p) { p.open = false; }); }
    });
    popovers().forEach(function (p) {
        p.addEventListener('toggle', function () {
            if (!p.open) { return; }
            popovers().forEach(function (otro) { if (otro !== p) { otro.open = false; } });
        });
    });

    // ----------------------------------------------------------------- ventana «+ Req. Ensayo»
    var dialogo = document.querySelector('[data-dialogo-requerimiento]');
    if (dialogo && typeof dialogo.showModal === 'function') {
        document.querySelectorAll('[data-abrir-requerimiento]').forEach(function (b) {
            b.addEventListener('click', function () {
                b.disabled = true;
                fetch(b.getAttribute('data-url'), { credentials: 'same-origin', headers: { 'X-Requested-With': 'fetch' } })
                    .then(function (r) { if (!r.ok) { throw new Error('No se pudo leer el correo.'); } return r.text(); })
                    .then(function (html) {
                        dialogo.innerHTML = html;
                        dialogo.querySelectorAll('[data-cerrar]').forEach(function (c) {
                            c.addEventListener('click', function () { dialogo.close(); });
                        });
                        dialogo.showModal();
                    })
                    .catch(function (e) { window.alert(e.message || 'No se pudo abrir el requerimiento.'); })
                    .then(function () { b.disabled = false; });
            });
        });
        dialogo.addEventListener('click', function (e) { if (e.target === dialogo) { dialogo.close(); } });
    }

    // ----------------------------------------------------------------- atajos y avisos
    document.addEventListener('keydown', function (e) {
        if ((e.ctrlKey || e.metaKey) && (e.key === 'k' || e.key === 'K')) {
            var buscador = document.getElementById('q-rapida');
            if (buscador) { e.preventDefault(); buscador.focus(); buscador.select(); }
        }
    });
    var avisos = document.querySelector('.avisos');
    if (avisos) {
        window.setTimeout(function () { avisos.classList.add('avisos--ocultar'); }, 5000);
    }
})();
