/* Rediseño «Zero-Scroll» del correo: panel izquierdo plegable, inspector con pestañas, ventanas flotantes,
 * ventanas de cotización y de tarea, y atajos. Todo es mejora progresiva: sin JS, las páginas siguen funcionando. */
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

    // ----------------------------------------------------------------- ventana «+ Cotización» (HU-LIMS-50)
    // Muestra lo que el sistema leyó del correo; al continuar abre «Nueva cotización» del LIMS (otro host)
    // con esos datos. El POST se hace por fetch: la CSP del correo (form-action 'self') no deja que un
    // formulario termine en otro host.
    var dialogoCot = document.querySelector('[data-dialogo-cotizacion]');
    if (dialogoCot && typeof dialogoCot.showModal === 'function') {
        var enviarCotizacion = function (form) {
            var boton = form.querySelector('[type="submit"]');
            // La pestaña se abre ya (en el clic) para que el navegador no la bloquee; luego se le pone la URL.
            var pestana = window.open('', '_blank');
            if (boton) { boton.disabled = true; }
            fetch(form.action, {
                method: 'POST', body: new FormData(form), credentials: 'same-origin',
                headers: { 'X-Requested-With': 'fetch' }
            })
                .then(function (r) { if (!r.ok) { throw new Error('No se pudo preparar la cotización.'); } return r.json(); })
                .then(function (datos) {
                    dialogoCot.close();
                    if (pestana) { pestana.opener = null; pestana.location.href = datos.url; } else { window.location.href = datos.url; }
                })
                .catch(function (e) {
                    if (pestana) { pestana.close(); }
                    window.alert(e.message || 'No se pudo preparar la cotización.');
                })
                .then(function () { if (boton) { boton.disabled = false; } });
        };
        document.querySelectorAll('[data-abrir-cotizacion]').forEach(function (b) {
            b.addEventListener('click', function () {
                b.disabled = true;
                fetch(b.getAttribute('data-url'), { credentials: 'same-origin', headers: { 'X-Requested-With': 'fetch' } })
                    .then(function (r) { if (!r.ok) { throw new Error('No se pudo leer el correo.'); } return r.text(); })
                    .then(function (html) {
                        dialogoCot.innerHTML = html;
                        dialogoCot.querySelectorAll('[data-cerrar]').forEach(function (c) {
                            c.addEventListener('click', function () { dialogoCot.close(); });
                        });
                        var form = dialogoCot.querySelector('[data-form-cotizacion]');
                        if (form) {
                            form.addEventListener('submit', function (e) { e.preventDefault(); enviarCotizacion(form); });
                            // Al cambiar un dato leído, deja de contar como «encontrado en el correo».
                            form.addEventListener('input', function (e) {
                                var campo = e.target.closest('.req__campo');
                                var marca = campo && campo.querySelector('input[name="encontrado"]');
                                if (marca) { marca.remove(); campo.classList.remove('req__campo--leido'); }
                            });
                            form.addEventListener('change', function (e) {
                                if (e.target.name === 'item_incluir') {
                                    e.target.closest('.cot__item').classList.toggle('cot__item--fuera', !e.target.checked);
                                }
                            });
                        }
                        dialogoCot.showModal();
                    })
                    .catch(function (e) { window.alert(e.message || 'No se pudo abrir la cotización.'); })
                    .then(function () { b.disabled = false; });
            });
        });
        dialogoCot.addEventListener('click', function (e) { if (e.target === dialogoCot) { dialogoCot.close(); } });
    }

    // ----------------------------------------------------------------- ventana «Nueva tarea» (como la del calendario)
    var dialogoTarea = document.querySelector('[data-dialogo-tarea]');
    if (dialogoTarea && typeof dialogoTarea.showModal === 'function') {
        var formTarea = dialogoTarea.querySelector('[data-form-tarea]');
        var campo = function (nombre) { return formTarea.querySelector('[data-tf="' + nombre + '"]'); };
        var res = function (nombre) { return dialogoTarea.querySelector('[data-tf-res="' + nombre + '"]'); };
        var textoVence = function () {
            var fecha = campo('fecha').value;
            if (!fecha) { return 'Sin fecha límite'; }
            var p = fecha.split('-');
            var dia = new Date(+p[0], +p[1] - 1, +p[2]);
            var texto = dia.toLocaleDateString('es-PE', { weekday: 'short', day: 'numeric', month: 'short' });
            return texto + ' · ' + (campo('hora').value || '18:00');
        };
        var pintarTarea = function () {
            var titulo = campo('titulo').value.trim() || campo('titulo').getAttribute('data-por-defecto');
            var prio = formTarea.querySelector('[data-tf="prioridad"]:checked');
            var resp = campo('responsable');
            var nombreResp = resp.selectedIndex >= 0 ? resp.options[resp.selectedIndex].text : '—';
            var vence = textoVence();
            dialogoTarea.querySelector('[data-tf-prev-titulo]').textContent = titulo;
            dialogoTarea.querySelector('[data-tf-prev-sub]').textContent = nombreResp + (campo('fecha').value ? ' · ' + vence : '');
            var prev = dialogoTarea.querySelector('[data-tf-prev]');
            ['alta', 'normal', 'baja'].forEach(function (p) { prev.classList.toggle('tf__prev--' + p, !!prio && prio.value === p); });
            res('vence').textContent = vence;
            res('prioridad').textContent = prio ? prio.parentNode.textContent.trim() : 'Normal';
            res('responsable').textContent = nombreResp;
        };
        formTarea.addEventListener('input', pintarTarea);
        formTarea.addEventListener('change', pintarTarea);
        formTarea.addEventListener('submit', function () {
            var boton = formTarea.querySelector('[type="submit"]');
            window.setTimeout(function () { if (boton) { boton.disabled = true; } }, 0);
        });
        dialogoTarea.querySelectorAll('[data-cerrar]').forEach(function (c) {
            c.addEventListener('click', function () { dialogoTarea.close(); });
        });
        dialogoTarea.addEventListener('click', function (e) { if (e.target === dialogoTarea) { dialogoTarea.close(); } });
        document.querySelectorAll('[data-abrir-tarea]').forEach(function (b) {
            b.addEventListener('click', function () {
                pintarTarea();
                dialogoTarea.showModal();
                window.setTimeout(function () { campo('titulo').focus(); }, 30);
            });
        });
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
