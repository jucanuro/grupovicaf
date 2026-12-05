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

    // ----------------------------------------------------------------- buscador dentro de una lista (<select data-buscador>)
    // Convierte una lista larga (p. ej. los clientes) en un campo con buscador: filtra por cualquier palabra, sin tildes,
    // y se maneja con el teclado (↑ ↓ Enter Esc). El <select> sigue en el formulario: es lo que se envía.
    function sinTildes(t) { return (t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase(); }
    var buscadores = 0;
    function activarBuscador(select) {
        if (!select || select.getAttribute('data-buscador-listo')) { return; }
        select.setAttribute('data-buscador-listo', '1');
        buscadores += 1;
        var id = 'buscador-' + buscadores;
        var vistos = {};
        var opciones = [];
        Array.prototype.forEach.call(select.options, function (o) {
            if (!o.value || vistos[o.value]) { return; }
            vistos[o.value] = true;
            var grupo = o.parentNode && o.parentNode.tagName === 'OPTGROUP' ? o.parentNode.label : '';
            opciones.push({ valor: o.value, texto: o.text.trim(), llano: sinTildes(o.text), posible: /posible/i.test(grupo) });
        });

        var caja = document.createElement('div');
        caja.className = 'buscador';
        var entrada = document.createElement('input');
        entrada.type = 'search';
        entrada.className = 'buscador__entrada';
        entrada.id = select.id ? select.id + '-buscar' : id + '-entrada';
        entrada.placeholder = select.getAttribute('data-buscador-placeholder') || 'Buscar…';
        entrada.autocomplete = 'off';
        entrada.setAttribute('role', 'combobox');
        entrada.setAttribute('aria-autocomplete', 'list');
        entrada.setAttribute('aria-expanded', 'false');
        entrada.setAttribute('aria-controls', id + '-lista');
        var lista = document.createElement('ul');
        lista.className = 'buscador__lista';
        lista.id = id + '-lista';
        lista.setAttribute('role', 'listbox');
        lista.hidden = true;
        caja.appendChild(entrada);
        caja.appendChild(lista);
        select.parentNode.insertBefore(caja, select.nextSibling);
        select.classList.add('solo-lector');
        select.tabIndex = -1;
        select.setAttribute('aria-hidden', 'true');
        var etiqueta = select.id && document.querySelector('label[for="' + select.id + '"]');
        if (etiqueta) { etiqueta.htmlFor = entrada.id; }

        var textoElegido = function () {
            var o = select.options[select.selectedIndex];
            return o && o.value ? o.text.trim() : '';
        };
        entrada.value = textoElegido();
        var visibles = [];
        var activo = -1;

        var marcar = function (i) {
            activo = i;
            Array.prototype.forEach.call(lista.children, function (li, n) {
                var si = n === i;
                li.classList.toggle('buscador__op--activa', si);
                li.setAttribute('aria-selected', si ? 'true' : 'false');
                if (si) { li.scrollIntoView({ block: 'nearest' }); entrada.setAttribute('aria-activedescendant', li.id); }
            });
        };
        var pintar = function (consulta) {
            var palabras = sinTildes(consulta).split(/\s+/).filter(Boolean);
            visibles = opciones.filter(function (o) {
                return palabras.every(function (p) { return o.llano.indexOf(p) !== -1; });
            });
            visibles.sort(function (a, b) { return (b.posible ? 1 : 0) - (a.posible ? 1 : 0); });
            lista.textContent = '';
            visibles.slice(0, 60).forEach(function (o, n) {
                var li = document.createElement('li');
                li.id = id + '-op-' + n;
                li.className = 'buscador__op' + (o.valor === select.value ? ' buscador__op--elegida' : '');
                li.setAttribute('role', 'option');
                li.textContent = o.texto;
                if (o.posible) {
                    var marca = document.createElement('small');
                    marca.textContent = 'posible según el correo';
                    li.appendChild(marca);
                }
                li.addEventListener('mousedown', function (e) { e.preventDefault(); elegir(o); });
                lista.appendChild(li);
            });
            if (!visibles.length) {
                var vacio = document.createElement('li');
                vacio.className = 'buscador__vacio';
                vacio.textContent = 'Sin resultados. Si es nuevo, créalo en la cotización.';
                lista.appendChild(vacio);
            } else if (visibles.length > 60) {
                var mas = document.createElement('li');
                mas.className = 'buscador__vacio';
                mas.textContent = 'Hay ' + (visibles.length - 60) + ' más: escribe para acotar.';
                lista.appendChild(mas);
            }
            activo = -1;
        };
        var abrir = function () { lista.hidden = false; entrada.setAttribute('aria-expanded', 'true'); };
        var cerrar = function () {
            lista.hidden = true;
            entrada.setAttribute('aria-expanded', 'false');
            entrada.removeAttribute('aria-activedescendant');
        };
        var elegir = function (o) {
            var cambio = select.value !== o.valor;
            select.value = o.valor;
            entrada.value = o.texto;
            cerrar();
            if (cambio) {
                select.dispatchEvent(new Event('input', { bubbles: true }));
                select.dispatchEvent(new Event('change', { bubbles: true }));
            }
        };

        entrada.addEventListener('focus', function () { entrada.select(); pintar(''); abrir(); });
        entrada.addEventListener('input', function () { pintar(entrada.value); abrir(); if (visibles.length) { marcar(0); } });
        entrada.addEventListener('keydown', function (e) {
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                e.preventDefault();
                if (lista.hidden) { pintar(entrada.value === textoElegido() ? '' : entrada.value); abrir(); }
                var tope = Math.min(visibles.length, 60) - 1;
                if (tope < 0) { return; }
                marcar(e.key === 'ArrowDown' ? Math.min(activo + 1, tope) : Math.max(activo - 1, 0));
            } else if (e.key === 'Enter') {
                if (!lista.hidden && activo >= 0) { e.preventDefault(); elegir(visibles[activo]); }
                else if (!lista.hidden) { e.preventDefault(); }
            } else if (e.key === 'Escape' && !lista.hidden) {
                e.preventDefault();
                e.stopPropagation();  // cierra la lista, no el diálogo
                entrada.value = textoElegido();
                cerrar();
            }
        });
        entrada.addEventListener('blur', function () {
            window.setTimeout(function () {
                if (!entrada.value.trim() && select.value) {
                    select.value = '';
                    select.dispatchEvent(new Event('input', { bubbles: true }));
                }
                entrada.value = textoElegido();
                cerrar();
            }, 120);
        });
    }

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
                        dialogoCot.querySelectorAll('select[data-buscador]').forEach(activarBuscador);
                        if (form) {
                            form.addEventListener('submit', function (e) { e.preventDefault(); enviarCotizacion(form); });
                            // Al cambiar un dato leído, deja de contar como «encontrado en el correo».
                            form.addEventListener('input', function (e) {
                                if (e.target.classList.contains('buscador__entrada')) { return; }  // escribir no es elegir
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
