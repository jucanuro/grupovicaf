/*
 * Solicitud de ensayo en una sola pantalla (HU-LIMS-32).
 *
 * Antes eran tres pasos y una fila por muestra y ensayo (10 probetas × 3 ensayos
 * = 30 filas que llenar). Ahora hay una fila por ENSAYO de la cotización: se
 * elige a qué muestras se aplica (varias a la vez), el técnico y la entrega, y
 * al guardar se arma una línea por muestra con los mismos arreglos que recibe el
 * servidor (muestra_id[], servicio_id[], norma[], metodo[], tecnico_id[],
 * entrega_detalle[], incidencia_*[]).
 *
 * Una fila por unidad cotizada (Decisión Gerente 2026-12-10): cada ensayo abre
 * tantas filas como su cantidad en la cotización (6 → 6), cada una con su muestra,
 * técnico y entrega; se llenan con las muestras en orden y la entrega programada.
 * Cada ensayo es una cabecera de grupo (banda gris con servicio, norma y «Técnico/Entrega
 * para las N filas») y debajo exactamente N filas «Fila k de N»; elegir en la cabecera (o en
 * «para todos») cambia al instante todas las filas, que se ven siempre (no se pliegan).
 * Las filas sin muestra no se guardan. No hay «+ Fila»: para otro ensayo, «Añadir ensayo».
 */
(function () {
    'use strict';

    var $ = function (id) { return document.getElementById(id); };
    var cfg = window.SolicitudEnsayoConfig || {};
    var form = $('solicitud-form');
    if (!form) return;

    var tecnicos = leerJSON('se-tecnicos');
    var previas = leerJSON('se-incidencias-previas');
    var muestras = [];            // [{id, codigo, descripcion, tipo, sigla}]
    var asignados = [];           // grupos ya guardados: {id, nombre, norma, lineas:[{detalle_id, muestra, tecnico, fecha, bloqueado}], tecnico, fecha, quitar, dirty}
    var filas = [];               // ensayos por asignar: {id, nombre, norma, metodo, cantidad, lineas:[{muestra, tecnico, fecha}], tecnico, fecha}
    var incidencias = [];         // nuevas: {detalle, fecha, cliente, responsable, autorizada}
    var tsCotizacion = null;
    var cargando = false;
    var cargadaId = '';
    var pendienteBorrador = null;

    function leerJSON(id) { try { return JSON.parse($(id).textContent || '[]'); } catch (e) { return []; } }
    function el(tag, clase, texto) { var n = document.createElement(tag); if (clase) n.className = clase; if (texto != null) n.textContent = texto; return n; }
    function icono() { if (window.lucide) window.lucide.createIcons(); }
    function ahoraLocal() { var d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); }
    function muestraPorId(id) { return muestras.find(function (m) { return String(m.id) === String(id); }); }

    /* ---------- Pantalla de asignación (modal) ---------- */

    function abrirModal() {
        var m = $('se-modal');
        m.classList.remove('hidden'); m.classList.add('flex');
        document.body.classList.add('overflow-hidden');
        var sel = $('id_cotizacion');
        var opt = sel.options[sel.selectedIndex];
        $('se-modal-sub').textContent = (opt && opt.text ? opt.text.trim() : '') + (muestras.length ? ' · ' + muestras.length + ' muestra' + (muestras.length === 1 ? '' : 's') : '');
        icono();
    }
    function cerrarModal() {
        // (el selector de varias muestras ya no existe: cada fila elige su muestra)
        var m = $('se-modal');
        m.classList.add('hidden'); m.classList.remove('flex');
        document.body.classList.remove('overflow-hidden');
        resumen();
    }

    /* ---------- Estado y borrador ---------- */

    function estado() {
        return {
            cotizacion: $('id_cotizacion').value,
            fecha: $('fecha_solicitud').value, plazo: $('dias_plazo').value, entrega: $('fecha_entrega_programada').value,
            filas: filas.map(function (f) { return f.extra ? { extra: true, servicioPk: f.servicioPk, nombre: f.nombre, norma: f.norma, metodo: f.metodo, lineas: f.lineas, tecnico: f.tecnico, fecha: f.fecha } : { id: f.id, lineas: f.lineas, tecnico: f.tecnico, fecha: f.fecha }; }),
            incidencias: incidencias,
        };
    }

    function cambio() {
        $('estado_borrador').value = JSON.stringify(estado());
        resumen();
        if (window.BorradorLocal && window.BorradorLocal.marcarCambio) window.BorradorLocal.marcarCambio();
    }

    function aplicarEstado(e) {
        if (!e) return;
        // Restaurar dos veces no duplica los adicionales, y un «Añadir ensayo» que quedó sin elegir no vuelve.
        filas = filas.filter(function (x) { return !x.extra; });
        (e.filas || []).forEach(function (g) {
            var f;
            if (g.extra) {
                if (!g.servicioPk) return;
                f = nuevaExtra(); f.servicioPk = g.servicioPk || null; f.nombre = g.nombre || ''; f.norma = g.norma || ''; f.metodo = g.metodo || '';
                filas.push(f);
            } else {
                f = filas.find(function (x) { return String(x.id) === String(g.id); });
                if (!f) return;
            }
            f.tecnico = g.tecnico || ''; f.fecha = g.fecha || '';
            if (g.lineas) {
                f.lineas = g.lineas.map(function (l) { return { muestra: muestraPorId(l.muestra) ? l.muestra : '', tecnico: l.tecnico || '', fecha: l.fecha || '' }; });
                // Las filas salen solo de la cantidad cotizada: un borrador viejo no agrega filas de más.
                if (!f.extra) {
                    f.lineas = f.lineas.slice(0, f.cantidad);
                    while (f.lineas.length < f.cantidad) f.lineas.push({ muestra: '', tecnico: '', fecha: $('fecha_entrega_programada').value || '' });
                }
            } else if (g.sel) {   // borrador de antes: varias muestras con un técnico, repartidas en las filas cotizadas
                var ids = g.sel.filter(function (id) { return muestraPorId(id); });
                f.lineas.forEach(function (l, k) { l.muestra = ids[k] || ''; l.tecnico = g.tecnico || ''; l.fecha = g.fecha || l.fecha; });
            }
        });
        if (e.incidencias && e.incidencias.length) { incidencias = e.incidencias; incAbierta = -1; }
        pintarFilas(); pintarIncidencias(); resumen();
    }

    function restaurarBorrador() {
        var e = null;
        try { e = JSON.parse($('se-estado-borrador').textContent || 'null'); } catch (x) { e = null; }
        if (!e) return;
        pendienteBorrador = e;
        if (e.cotizacion && String(e.cotizacion) !== cargadaId) {
            if (tsCotizacion) tsCotizacion.setValue(e.cotizacion, true);
            else $('id_cotizacion').value = e.cotizacion;
            cargarCotizacion(e.cotizacion);
        } else if (filas.length) {
            aplicarEstado(pendienteBorrador); pendienteBorrador = null;
        }
    }

    /* ---------- Carga de la cotización ---------- */

    function cargarCotizacion(id) {
        if (!id) return Promise.resolve();
        cargando = true;
        cargadaId = String(id);
        $('se-vacio-texto').textContent = 'Cargando ensayos…';
        $('se-vacio').classList.remove('hidden');
        var url = cfg.detalleUrl.replace(/0\/$/, id + '/');
        return fetch(url, { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
            .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
            .then(function (d) {
                muestras = (d.muestras || []).map(function (m) {
                    return { id: m.id, codigo: m.codigo_laboratorio, descripcion: m.descripcion || '', tipo: m.tipo_muestra__nombre || '', sigla: m.tipo_muestra__sigla || '',
                             idCliente: m.codigo_cliente || '', estructura: m.elemento_estructural || '' };
                });
                filas = (d.servicios_pendientes || []).map(function (s) {
                    var cantidad = Math.max(1, parseInt(s.cantidad, 10) || 1);
                    return { id: s.cotizacion_detalle_id, nombre: s.nombre_servicio, norma: s.norma || '', metodo: s.metodo || '',
                             cantidad: cantidad, lineas: lineasEnOrden(cantidad), tecnico: '', fecha: '' };
                });
                asignados = agruparAsignados(d.detalles_asignados || []);
                pintarAsignados();
                cargando = false;
                $('se-vacio-texto').textContent = (d.detalles_asignados || []).length
                    ? 'No quedan ensayos por asignar en esta cotización.' : 'Esta cotización no tiene ensayos.';
                pintarFilas(); resumen();
                if (pendienteBorrador) { aplicarEstado(pendienteBorrador); pendienteBorrador = null; }
            })
            .catch(function () {
                cargando = false;
                $('se-vacio-texto').textContent = 'No se pudieron cargar los ensayos. Intenta de nuevo.';
            });
    }

    function agruparAsignados(lista) {
        var grupos = {};
        var orden = [];
        lista.forEach(function (d) {
            var k = d.servicio_cotizado_id;
            if (!grupos[k]) { grupos[k] = { id: k, nombre: d.nombre_servicio, norma: d.norma || '', lineas: [], tecnico: '', fecha: '', quitar: false, dirty: false }; orden.push(k); }
            grupos[k].lineas.push({ detalle: d.detalle_id, muestra: d.muestra_codigo, tecnico: String(d.tecnico_id || ''), fecha: d.fecha_entrega || '',
                                    bloqueado: !!d.bloqueado, quitar: false, dirty: false });
        });
        return orden.map(function (k) {
            var g = grupos[k];
            var tecs = {}, fechas = {};
            g.lineas.forEach(function (l) { tecs[l.tecnico] = true; fechas[l.fecha] = true; });
            g.tecnico = Object.keys(tecs).length === 1 ? g.lineas[0].tecnico : 'varios';
            g.fecha = Object.keys(fechas).length === 1 ? g.lineas[0].fecha : '';
            return g;
        });
    }

    function pintarAsignados() {
        var bloque = $('se-asig-bloque'), cont = $('se-asig-filas');
        cont.textContent = '';
        bloque.classList.toggle('hidden', !asignados.length);
        var total = asignados.reduce(function (n, g) { return n + g.lineas.length; }, 0);
        $('se-asig-titulo').textContent = 'Ya asignados · ' + total + ' línea' + (total === 1 ? '' : 's');
        asignados.forEach(function (g) {
            var editables = g.lineas.filter(function (l) { return !l.bloqueado; });
            var bloqueadas = g.lineas.length - editables.length;
            var todasQuitar = editables.length > 0 && editables.every(function (l) { return l.quitar; });
            var caja = el('div', '');
            var fila = el('div', 'se-grupo px-4 py-3 bg-slate-100 border-b border-slate-200 grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-[minmax(0,2.2fr)_minmax(0,1.4fr)_minmax(0,1.3fr)_190px] gap-x-4 gap-y-2 items-end' + (todasQuitar ? ' opacity-50' : ''));
            fila.style.borderLeft = '4px solid ' + (todasQuitar ? '#f43f5e' : '#10b981');
            var c1 = el('div', 'min-w-0');
            c1.appendChild(el('p', 'text-sm font-black text-slate-800 leading-tight' + (todasQuitar ? ' line-through' : ''), g.nombre));
            c1.appendChild(el('p', 'text-[11px] font-mono text-blue-600 mt-0.5 break-words', g.norma || 'Sin norma'));
            fila.appendChild(c1);

            var c2 = el('div', 'min-w-0');
            c2.appendChild(el('p', 'text-xs font-bold text-slate-700', nFilas(g.lineas.length) + ' asignadas'));
            if (bloqueadas) c2.appendChild(el('p', 'text-[10px] font-black uppercase text-amber-700 mt-0.5', bloqueadas + ' con resultado (no se modifica)'));
            fila.appendChild(c2);

            // Cabecera: técnico y entrega para todas las filas editables del ensayo.
            var sel = el('select', 'se-campo'); opcionesTecnico(sel, g.tecnico === 'varios' ? '' : g.tecnico);
            if (g.tecnico === 'varios') { var ov = el('option', '', '— Varios técnicos —'); ov.value = 'varios'; sel.insertBefore(ov, sel.firstChild); sel.value = 'varios'; }
            sel.disabled = !editables.length || todasQuitar;
            sel.addEventListener('change', function () {
                if (sel.value === 'varios') return;
                g.tecnico = sel.value;
                editables.forEach(function (l) { if (!l.quitar) { l.tecnico = sel.value; l.dirty = true; } });
                pintarAsignados(); cambioAsig();
            });
            var paraA = editables.length === 1 ? 'la fila' : 'las ' + editables.length + ' filas';
            fila.appendChild(rotulado('Técnico para ' + paraA, sel));

            var c4 = el('div', 'flex items-center gap-2');
            var fe = el('input', 'se-campo min-w-0 flex-1'); fe.type = 'date'; fe.value = g.fecha; fe.disabled = !editables.length || todasQuitar;
            fe.addEventListener('change', function () {
                g.fecha = fe.value;
                editables.forEach(function (l) { if (!l.quitar && fe.value) { l.fecha = fe.value; l.dirty = true; } });
                pintarAsignados(); cambioAsig();
            });
            c4.appendChild(fe);
            if (editables.length) c4.appendChild(botonPapelera(todasQuitar, 'estas líneas', function () {
                editables.forEach(function (l) { l.quitar = !todasQuitar; }); pintarAsignados(); cambioAsig();
            }));
            fila.appendChild(rotulado('Entrega para ' + paraA, c4));
            caja.appendChild(fila);

            var lista = el('div', 'pb-2 bg-white');
                g.lineas.forEach(function (l, k) {
                    var r = el('div', 'px-4 py-1.5 grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-[minmax(0,2.2fr)_minmax(0,1.4fr)_minmax(0,1.3fr)_190px] gap-x-4 gap-y-1 items-center border-b border-slate-100 last:border-b-0' + (l.quitar ? ' opacity-50' : ''));
                    r.dataset.lineaAsignada = l.detalle;
                    r.appendChild(el('p', 'pl-4 text-[11px] font-bold text-slate-500', 'Fila ' + (k + 1) + ' de ' + g.lineas.length));
                    r.appendChild(el('p', 'text-[11px] font-mono font-black text-blue-700' + (l.quitar ? ' line-through' : ''), l.muestra + (l.bloqueado ? ' · con resultado' : '')));
                    var st = el('select', 'se-campo'); opcionesTecnico(st, l.tecnico); st.disabled = l.bloqueado || l.quitar;
                    st.addEventListener('change', function () { l.tecnico = st.value; l.dirty = true; recalcularGrupo(g); cambioAsig(); });
                    r.appendChild(st);
                    var c = el('div', 'flex items-center gap-2');
                    var fl = el('input', 'se-campo min-w-0 flex-1'); fl.type = 'date'; fl.value = l.fecha; fl.disabled = l.bloqueado || l.quitar;
                    fl.addEventListener('change', function () { l.fecha = fl.value; l.dirty = true; recalcularGrupo(g); cambioAsig(); });
                    c.appendChild(fl);
                    if (!l.bloqueado) c.appendChild(botonPapelera(l.quitar, 'esta línea', function () { l.quitar = !l.quitar; pintarAsignados(); cambioAsig(); }));
                    r.appendChild(c);
                    lista.appendChild(r);
                });
                caja.appendChild(lista);
            cont.appendChild(caja);
        });
        icono();
    }

    function recalcularGrupo(g) {
        var tecs = {}, fechas = {};
        g.lineas.forEach(function (l) { tecs[l.tecnico] = true; fechas[l.fecha] = true; });
        g.tecnico = Object.keys(tecs).length === 1 ? g.lineas[0].tecnico : 'varios';
        g.fecha = Object.keys(fechas).length === 1 ? g.lineas[0].fecha : '';
    }

    function botonPapelera(activo, que, alPulsar) {
        var q = el('button', 'p-1.5 rounded-lg ' + (activo ? 'text-rose-600 bg-rose-50' : 'text-slate-400 hover:text-rose-600'));
        q.type = 'button'; q.title = activo ? 'Deshacer: no quitar' : 'Quitar ' + que + ' (se vuelve a poder asignar)';
        q.setAttribute('aria-label', q.title);
        var ic = document.createElement('i'); ic.setAttribute('data-lucide', activo ? 'rotate-ccw' : 'trash-2'); ic.className = 'w-4 h-4'; q.appendChild(ic);
        q.addEventListener('click', alPulsar);
        return q;
    }

    function cambioAsig() { resumen(); }

    /* ---------- Filas de ensayos ---------- */

    function opcionesTecnico(select, valor, vacio) {
        select.textContent = '';
        var o0 = el('option', '', vacio || '— Técnico —'); o0.value = ''; select.appendChild(o0);
        tecnicos.forEach(function (t) { var o = el('option', '', t.nombre); o.value = t.id; select.appendChild(o); });
        select.value = valor || '';
    }

    /* Una fila se guarda con muestra, técnico y entrega. Sin muestra o sin técnico queda pendiente y no se
       guarda (se asigna después); con técnico pero sin entrega no deja guardar. */
    function lineaLista(l) { return !!(l.muestra && l.tecnico && l.fecha); }
    function lineaParcial(l) { return !!(l.muestra && l.tecnico && !l.fecha); }
    function lineaPendiente(l) { return !!l.muestra && !l.tecnico; }
    function listas(f) { return f.lineas.filter(lineaLista); }
    function completa(f) { return listas(f).length > 0 && !f.lineas.some(lineaParcial) && (!f.extra || !!f.servicioPk); }
    function parcial(f) {
        if (f.lineas.some(lineaParcial)) return true;
        return !!f.extra && !completa(f) && (!!f.servicioPk || f.lineas.some(function (l) { return l.muestra || l.tecnico; }));
    }
    /* Los ensayos de la cotización y los adicionales ya elegidos (un «Añadir ensayo» sin elegir no cuenta). */
    function reales() { return filas.filter(function (f) { return !f.extra || !!f.servicioPk; }); }
    /* Control rotulado de la cabecera de un ensayo («Técnico para las 6 filas»): la cabecera es un grupo, no otra fila. */
    function rotulado(texto, control) {
        var d = el('div', 'min-w-0');
        var l = el('p', 'text-[10px] font-black uppercase tracking-wide text-slate-500 mb-1', texto);
        d.appendChild(l); d.appendChild(control);
        d._rotulo = l;
        return d;
    }
    function nFilas(n) { return n + ' fila' + (n === 1 ? '' : 's'); }

    function uniforme(f) {
        var conMuestra = f.lineas.filter(function (l) { return l.muestra; });
        return conMuestra.every(function (l) { return l.tecnico === conMuestra[0].tecnico && l.fecha === conMuestra[0].fecha; });
    }
    /* Filas nuevas llenas en orden con las muestras de la recepción y la entrega programada. */
    function lineasEnOrden(cantidad, desde) {
        var fecha = $('fecha_entrega_programada').value || '';
        var lista = [];
        for (var k = 0; k < cantidad; k++) {
            var m = muestras[(desde || 0) + k];
            lista.push({ muestra: m ? m.id : '', tecnico: '', fecha: fecha });
        }
        return lista;
    }

    /* Ensayos adicionales (HU-LIMS-48): filas que el cliente no tenía en la cotización, con buscador del catálogo. */
    var contadorExtra = 0;
    function nuevaExtra() {
        contadorExtra += 1;
        return { id: 'x' + contadorExtra, extra: true, uid: contadorExtra, servicioPk: null, nombre: '', norma: '', metodo: '',
                 cantidad: 1, lineas: lineasEnOrden(1), tecnico: '', fecha: $('fecha_entrega_programada').value || '' };
    }

    function crearBuscador(f, tr) {
        var c = el('div', 'min-w-0 relative');
        var temporizador = null, panelRef = null;
        function pintar() {
            c.textContent = '';
            if (panelRef) { panelRef.remove(); panelRef = null; }
            if (f.servicioPk) {
                var fila = el('div', 'flex items-start gap-2');
                var tx = el('div', 'min-w-0 flex-1');
                tx.appendChild(el('p', 'text-sm font-black text-slate-800 leading-tight', f.nombre));
                tx.appendChild(el('p', 'text-[11px] font-mono text-blue-600 mt-0.5 break-words', [f.norma, f.metodo].filter(Boolean).join(' · ') || 'Sin norma'));
                tx.appendChild(el('p', 'text-[10px] font-black uppercase text-violet-700 mt-0.5', 'Adicional · fuera de la cotización'));
                var inc = el('button', 'mt-1 text-[10px] font-black uppercase text-slate-500 underline hover:text-blue-700', 'Registrar incidencia');
                inc.type = 'button';
                inc.addEventListener('click', function () {
                    incidencias.push({ detalle: 'Ensayo adicional agregado: ' + f.nombre + (f.norma ? ' (' + f.norma + ')' : '') + '.', fecha: ahoraLocal(), cliente: '', responsable: '', autorizada: false });
                    incAbierta = incidencias.length - 1; pintarIncidencias(); cambio();
                });
                tx.appendChild(inc);
                fila.appendChild(tx);
                var cambiar = el('button', 'p-1.5 rounded-lg text-slate-400 hover:text-blue-600'); cambiar.type = 'button'; cambiar.title = 'Cambiar de ensayo'; cambiar.setAttribute('aria-label', 'Cambiar de ensayo');
                var i1 = document.createElement('i'); i1.setAttribute('data-lucide', 'pencil'); i1.className = 'w-4 h-4'; cambiar.appendChild(i1);
                cambiar.addEventListener('click', function () { f.servicioPk = null; f.nombre = ''; f.norma = ''; f.metodo = ''; pintar(); estadoFila(tr, f); cambio(); });
                fila.appendChild(cambiar);
                fila.appendChild(botonQuitar());
                c.appendChild(fila);
            } else {
                var caja = el('div', 'flex items-center gap-2');
                var inp = el('input', 'se-campo flex-1'); inp.type = 'search'; inp.placeholder = 'Elige o busca un ensayo…'; inp.autocomplete = 'off';
                inp.setAttribute('aria-label', 'Buscar ensayo');
                caja.appendChild(inp); caja.appendChild(botonQuitar());
                c.appendChild(caja);
                var panel = el('div', 'fixed z-[9995] hidden bg-white border border-slate-200 rounded-xl shadow-2xl overflow-y-auto');
                document.body.appendChild(panel); panelRef = panel;      // en el body: así «fixed» se mide contra la pantalla
                // El panel es fijo: se abre hacia abajo o hacia arriba, donde haya más sitio, para ver la lista completa.
                function ubicar() {
                    var r = inp.getBoundingClientRect();
                    var abajo = window.innerHeight - r.bottom - 12, arriba = r.top - 12;
                    var hacia = abajo >= 300 || abajo >= arriba ? 'abajo' : 'arriba';
                    var alto = Math.max(160, Math.min(hacia === 'abajo' ? abajo : arriba, 420));
                    panel.style.left = r.left + 'px'; panel.style.width = Math.max(r.width, 360) + 'px'; panel.style.maxHeight = alto + 'px';
                    if (hacia === 'abajo') { panel.style.top = (r.bottom + 4) + 'px'; panel.style.bottom = 'auto'; }
                    else { panel.style.bottom = (window.innerHeight - r.top + 4) + 'px'; panel.style.top = 'auto'; }
                }
                var cerrarAlMover = function () { panel.classList.add('hidden'); };
                window.addEventListener('resize', cerrarAlMover);
                function buscar() {
                    var q = inp.value.trim();
                    fetch(cfg.serviciosUrl + '?q=' + encodeURIComponent(q), { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
                        .then(function (r) { return r.json(); })
                        .then(function (d) {
                            panel.textContent = ''; panel.classList.remove('hidden'); ubicar();
                            var lista = d.resultados || [];
                            if (!lista.length) { panel.appendChild(el('p', 'px-3 py-3 text-xs text-slate-500', q ? 'Sin resultados para «' + q + '».' : 'El catálogo no tiene ensayos.')); return; }
                            lista.forEach(function (r) {
                                var b = el('button', 'block w-full text-left px-3 py-2 hover:bg-blue-50 border-b border-slate-50'); b.type = 'button';
                                b.appendChild(el('span', 'block text-xs font-black text-slate-800', r.nombre));
                                b.appendChild(el('span', 'block text-[11px] font-mono text-blue-600', [r.codigo, r.norma, r.metodo].filter(Boolean).join(' · ') + (r.acreditado ? ' · Acreditado' : '')));
                                b.addEventListener('click', function () {
                                    f.servicioPk = r.id; f.nombre = r.nombre; f.norma = r.norma || ''; f.metodo = r.metodo || '';
                                    pintar(); estadoFila(tr, f); cambio();
                                });
                                panel.appendChild(b);
                            });
                        }).catch(function () { panel.textContent = ''; panel.classList.remove('hidden'); panel.appendChild(el('p', 'px-3 py-3 text-xs text-rose-600', 'No se pudo buscar. Intenta de nuevo.')); });
                }
                inp.addEventListener('input', function () { clearTimeout(temporizador); temporizador = setTimeout(buscar, 250); });
                inp.addEventListener('focus', buscar);      // al entrar se ve la lista de servicios, sin escribir
                inp.addEventListener('click', buscar);
                inp.addEventListener('keydown', function (e) { if (e.key === 'Escape') panel.classList.add('hidden'); });
                var zona = document.getElementById('se-filas'); zona = zona && zona.parentNode;
                if (zona) zona.addEventListener('scroll', cerrarAlMover, { passive: true });
                document.addEventListener('click', function cerrarFuera(e) {
                    if (!c.isConnected) { panel.remove(); document.removeEventListener('click', cerrarFuera); return; }
                    if (!c.contains(e.target) && !panel.contains(e.target)) panel.classList.add('hidden');
                });
                setTimeout(function () { inp.focus(); }, 0);
            }
            icono();
        }
        function botonQuitar() {
            var q = el('button', 'p-1.5 rounded-lg text-slate-400 hover:text-rose-600'); q.type = 'button'; q.title = 'Quitar este ensayo adicional'; q.setAttribute('aria-label', q.title);
            var ic = document.createElement('i'); ic.setAttribute('data-lucide', 'trash-2'); ic.className = 'w-4 h-4'; q.appendChild(ic);
            q.addEventListener('click', function () { if (panelRef) { panelRef.remove(); panelRef = null; } filas = filas.filter(function (x) { return x !== f; }); pintarFilas(); cambio(); });
            return q;
        }
        pintar();
        return c;
    }

    function pintarFilas() {
        var cont = $('se-filas');
        cont.textContent = '';
        var hay = filas.length > 0;
        $('se-vacio').classList.toggle('hidden', hay || cargando);
        if (!hay && !cargando && cargadaId) $('se-vacio').classList.remove('hidden');
        $('se-cabecera').classList.toggle('hidden', !hay);
        if (hay) $('se-cabecera').classList.add('xl:grid'); else $('se-cabecera').classList.remove('xl:grid');
        $('se-masivo').classList.toggle('hidden', !hay);
        $('se-masivo').classList.toggle('flex', hay);
        filas.forEach(function (f) { cont.appendChild(crearFila(f)); });
        $('se-extra').classList.toggle('hidden', !cargadaId || cargando || !muestras.length);
        icono();
    }

    function estadoFila(tr, f) {
        tr.classList.remove('se-fila-lista', 'se-fila-parcial', 'se-fila-vacia');
        tr.classList.add(completa(f) ? 'se-fila-lista' : parcial(f) ? 'se-fila-parcial' : 'se-fila-vacia');
    }

    function crearFila(f) {
        var caja = el('div', '');
        caja.dataset.id = f.id;
        var tr = el('div', 'se-grupo px-4 py-3 bg-slate-100 border-b border-slate-200 grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-[minmax(0,2.2fr)_minmax(0,1.4fr)_minmax(0,1.3fr)_190px] gap-x-4 gap-y-2 items-end');
        estadoFila(tr, f);

        var c1;
        if (f.extra) {
            c1 = crearBuscador(f, tr);
        } else {
            c1 = el('div', 'min-w-0');
            c1.appendChild(el('p', 'text-sm font-black text-slate-800 leading-tight', f.nombre));
            var sub = [f.norma, f.metodo].filter(Boolean).join(' · ');
            c1.appendChild(el('p', 'text-[11px] font-mono text-blue-600 mt-0.5 break-words', sub || 'Sin norma'));
        }
        tr.appendChild(c1);

        // Cuántas filas tiene (las de la cotización). Las filas se ven siempre: lo que se elige aquí se ve en todas.
        var c2 = el('div', 'min-w-0');
        var resumenFilas = el('p', 'text-xs font-bold text-slate-700', '');
        c2.appendChild(resumenFilas);
        tr.appendChild(c2);

        // Cabecera del ensayo: «Técnico/Entrega para las N filas» llenan al instante todas sus filas.
        var sel = el('select', 'se-campo'); sel.title = 'Técnico para todas las filas de este ensayo';
        sel.addEventListener('change', function () {
            if (sel.value === 'varios') return;
            f.tecnico = sel.value; f.lineas.forEach(function (l) { l.tecnico = sel.value; });
            pintarLineas(); cambio();
        });
        var rotTec = rotulado('', sel); tr.appendChild(rotTec);
        var fe = el('input', 'se-campo'); fe.type = 'date'; fe.title = 'Entrega para todas las filas de este ensayo';
        fe.addEventListener('change', function () {
            f.fecha = fe.value; if (fe.value) f.lineas.forEach(function (l) { l.fecha = fe.value; });
            pintarLineas(); cambio();
        });
        var rotFe = rotulado('', fe); tr.appendChild(rotFe);
        caja.appendChild(tr);

        var detalle = el('div', 'pb-2 bg-white');
        caja.appendChild(detalle);

        function cabecera() {
            var conMuestra = f.lineas.filter(function (l) { return l.muestra; }).length;
            resumenFilas.textContent = nFilas(f.lineas.length) +
                (f.extra ? '' : ' · ' + (f.cantidad || f.lineas.length) + ' en la cotización') +
                (conMuestra < f.lineas.length ? ' · ' + (f.lineas.length - conMuestra) + ' sin muestra' : '');
            var para = f.lineas.length === 1 ? 'la fila' : 'las ' + f.lineas.length + ' filas';
            rotTec._rotulo.textContent = 'Técnico para ' + para;
            rotFe._rotulo.textContent = 'Entrega para ' + para;
            var u = uniforme(f), primera = f.lineas.find(function (l) { return l.muestra; }) || f.lineas[0] || {};
            opcionesTecnico(sel, u ? primera.tecnico : '', '— Técnico —');
            if (!u) { var ov = el('option', '', '— Varios —'); ov.value = 'varios'; sel.insertBefore(ov, sel.firstChild); sel.value = 'varios'; }
            fe.value = u ? (primera.fecha || '') : '';
            estadoFila(tr, f);
        }

        function pintarLineas() {
            detalle.textContent = '';
            cabecera();
            f.lineas.forEach(function (l, k) {
                var r = el('div', 'px-4 py-1.5 grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-[minmax(0,2.2fr)_minmax(0,1.4fr)_minmax(0,1.3fr)_190px] gap-x-4 gap-y-1 items-center border-b border-slate-100 last:border-b-0' +
                            (lineaParcial(l) ? ' bg-amber-50' : ''));
                r.dataset.linea = k;
                // Cada fila es una unidad del servicio de la cabecera aplicada a una muestra (Decisión Gerente 2026-12-10).
                r.appendChild(el('p', 'pl-4 text-[11px] font-bold text-slate-500', 'Fila ' + (k + 1) + ' de ' + f.lineas.length));
                var sm = el('select', 'se-campo'); sm.style.fontSize = '11px'; sm.style.paddingLeft = sm.style.paddingRight = '.5rem';
                var o0 = el('option', '', '— Sin muestra —'); o0.value = ''; sm.appendChild(o0);
                muestras.forEach(function (m) {
                    var o = el('option', '', m.codigo); o.value = m.id; o.title = [m.tipo, m.idCliente && ('ID cliente ' + m.idCliente), m.descripcion].filter(Boolean).join(' · '); sm.appendChild(o);
                });
                sm.value = l.muestra || '';
                sm.addEventListener('change', function () { l.muestra = sm.value; pintarLineas(); cambio(); });
                r.appendChild(sm);
                var st = el('select', 'se-campo'); opcionesTecnico(st, l.tecnico);
                st.addEventListener('change', function () { l.tecnico = st.value; cabecera(); cambio(); r.classList.toggle('bg-amber-50', lineaParcial(l)); });
                r.appendChild(st);
                var c = el('div', 'flex items-center gap-2');
                var fl = el('input', 'se-campo min-w-0 flex-1'); fl.type = 'date'; fl.value = l.fecha;
                fl.addEventListener('change', function () { l.fecha = fl.value; cabecera(); cambio(); r.classList.toggle('bg-amber-50', lineaParcial(l)); });
                c.appendChild(fl);
                r.appendChild(c);
                detalle.appendChild(r);
            });
            icono();
        }

        tr._refrescar = pintarLineas;
        caja._refrescar = pintarLineas;
        pintarLineas();
        return caja;
    }

    /* ---------- Acciones masivas ---------- */

    function refrescarFilas() { Array.prototype.forEach.call($('se-filas').children, function (tr) { if (tr._refrescar) tr._refrescar(); }); }

    $('se-extra-agregar').addEventListener('click', function () {
        filas.push(nuevaExtra());
        pintarFilas(); cambio();
        var ultima = $('se-filas').lastElementChild;
        if (ultima && ultima.scrollIntoView) ultima.scrollIntoView({ block: 'center', behavior: 'smooth' });
    });

    /* «Técnico/Entrega para todos»: al elegir se aplica al instante y se ve en todas las filas (el botón lo repite). */
    $('se-tec-todos').addEventListener('change', function () { if (this.value) $('se-aplicar-todos').click(); });
    $('se-fecha-todos').addEventListener('change', function () { if (this.value) $('se-aplicar-todos').click(); });
    $('se-aplicar-todos').addEventListener('click', function () {
        var t = $('se-tec-todos').value, d = $('se-fecha-todos').value || $('fecha_entrega_programada').value;
        filas.forEach(function (f) {
            if (t) f.tecnico = t; if (d) f.fecha = d;
            f.lineas.forEach(function (l) { if (t) l.tecnico = t; if (d) l.fecha = d; });
        });
        refrescarFilas(); cambio();
    });
    /* «Todas las muestras»: las filas sin muestra se llenan en orden con las que aún no tiene ese ensayo. */
    $('se-todas-muestras').addEventListener('click', function () {
        filas.forEach(function (f) {
            var usadas = f.lineas.map(function (l) { return String(l.muestra); });
            var libres = muestras.filter(function (m) { return usadas.indexOf(String(m.id)) < 0; });
            f.lineas.forEach(function (l) { if (!l.muestra && libres.length) l.muestra = libres.shift().id; });
        });
        refrescarFilas(); cambio();
    });

    /* La fecha de cada ensayo arranca en la entrega programada si aún está vacía. */
    function fechaPorDefecto() {
        var d = $('fecha_entrega_programada').value;
        if (!d) return;
        var cambiado = false;
        filas.forEach(function (f) {
            if (!f.fecha) { f.fecha = d; cambiado = true; }
            f.lineas.forEach(function (l) { if (!l.fecha) { l.fecha = d; cambiado = true; } });
        });
        if (cambiado) { refrescarFilas(); }
    }

    /* ---------- Resumen y envío ---------- */

    function resumen() {
        var listos = filas.filter(completa), parciales = filas.filter(parcial);
        var listas = listos;
        var lineas = listas.reduce(function (n, f) { return n + f.lineas.filter(lineaLista).length; }, 0);
        $('se-resumen').textContent = filas.length
            ? reales().length + ' ensayo' + (reales().length === 1 ? '' : 's') + ' por asignar · ' + listas.length + ' listo' + (listas.length === 1 ? '' : 's') +
              (muestras.length ? ' · ' + muestras.length + ' muestra' + (muestras.length === 1 ? '' : 's') + ' en la recepción' : '')
            : asignados.length ? 'Todos los ensayos están asignados. Puedes corregir técnico o entrega abajo.' : 'Elige una cotización para ver sus ensayos.';
        var partes = [];
        if (lineas) partes.push(lineas + ' línea' + (lineas === 1 ? '' : 's') + ' de ensayo por guardar');
        if (parciales.length) partes.push(parciales.length + ' ensayo' + (parciales.length === 1 ? '' : 's') + ' incompleto' + (parciales.length === 1 ? '' : 's'));
        var pendientes = filas.reduce(function (n, f) { return n + f.lineas.filter(lineaPendiente).length; }, 0);
        if (pendientes) partes.push(pendientes + ' fila' + (pendientes === 1 ? '' : 's') + ' sin técnico (no se guarda' + (pendientes === 1 ? '' : 'n') + ')');
        var cambios = asignados.filter(function (g) { return g.lineas.some(function (l) { return l.dirty || l.quitar; }); }).length;
        if (cambios) partes.push(cambios + ' ensayo' + (cambios === 1 ? '' : 's') + ' asignado' + (cambios === 1 ? '' : 's') + ' con cambios');
        var inc = incidencias.filter(function (i) { return (i.detalle || '').trim(); }).length;
        if (inc) partes.push(inc + ' incidencia' + (inc === 1 ? '' : 's'));
        var e = $('se-estado');
        e.textContent = partes.length ? partes.join(' · ') : 'Sin cambios';
        e.className = 'text-xs font-bold ' + (parciales.length ? 'text-amber-700' : lineas ? 'text-emerald-700' : 'text-slate-500');
        var c = $('se-inc-contador');
        c.textContent = incidencias.length; c.classList.toggle('hidden', !incidencias.length);
        pintarPagina(listas, parciales, lineas, inc);
    }

    function pintarPagina(listas, parciales, lineas, inc) {
        var cont = $('se-pagina-lista');
        cont.textContent = '';
        var visibles = filas.filter(function (f) { return completa(f) || parcial(f); });
        $('se-pagina-vacio').classList.toggle('hidden', visibles.length > 0);
        $('se-abrir').disabled = !filas.length && !muestras.length && !asignados.length;
        $('se-pagina-resumen').textContent = !$('id_cotizacion').value ? 'Elige una cotización para asignar sus ensayos.'
            : (lineas ? lineas + ' línea' + (lineas === 1 ? '' : 's') + ' de ensayo por guardar' : 'Aún no asignaste ensayos') +
              (inc ? ' · ' + inc + ' incidencia' + (inc === 1 ? '' : 's') : '');
        visibles.forEach(function (f) {
            var ok = completa(f);
            var fila = el('div', 'px-4 py-3 flex flex-wrap items-center gap-x-6 gap-y-1 ' + (ok ? 'se-fila-lista' : 'se-fila-parcial'));
            fila.appendChild(el('span', 'text-sm font-black text-slate-800 min-w-[220px] flex-1', f.nombre || 'Ensayo adicional'));
            var lst = f.lineas.filter(lineaLista);
            var tecs = {}; lst.forEach(function (l) { tecs[l.tecnico] = true; });
            var tn = Object.keys(tecs).length > 1 ? 'Varios técnicos' : (lst[0] ? (tecnicos.find(function (x) { return String(x.id) === String(lst[0].tecnico); }) || {}).nombre : '');
            [lst.length + ' línea' + (lst.length === 1 ? '' : 's'), tn || 'Sin técnico', lst[0] ? lst[0].fecha : 'Sin fecha'].forEach(function (x, i) {
                fila.appendChild(el('span', 'text-xs font-semibold ' + (!ok && i > 0 ? 'text-amber-700' : 'text-slate-600'), x));
            });
            cont.appendChild(fila);
        });
    }

    function oculto(n, v) { var i = document.createElement('input'); i.type = 'hidden'; i.name = n; i.value = v == null ? '' : v; return i; }

    form.addEventListener('submit', function (ev) {
        var envio = $('se-envio');
        envio.textContent = '';
        if (!$('id_cotizacion').value) { ev.preventDefault(); cerrarModal(); $('se-estado').textContent = 'Elige una cotización.'; $('se-estado').className = 'text-xs font-bold text-rose-700'; return; }
        if (!$('fecha_entrega_programada').value) { ev.preventDefault(); cerrarModal(); $('fecha_entrega_programada').focus(); $('se-estado').textContent = 'Indica la entrega programada (o el plazo en días).'; $('se-estado').className = 'text-xs font-bold text-rose-700'; return; }
        var incompletos = filas.filter(parcial);
        if (incompletos.length) {
            ev.preventDefault();
            abrirModal();
            $('se-estado').textContent = 'Completa o vacía: ' + incompletos.map(function (f) { return f.nombre || 'Ensayo adicional'; }).join(' · ');
            $('se-estado').className = 'text-xs font-bold text-rose-700';
            var tr = $('se-filas').querySelector('[data-id="' + incompletos[0].id + '"]');
            if (tr && tr.scrollIntoView) tr.scrollIntoView({ block: 'center', behavior: 'smooth' });
            return;
        }
        // Una línea por fila con muestra, técnico y entrega (cada fila con su propio técnico y entrega).
        filas.filter(completa).forEach(function (f) {
            f.lineas.filter(lineaLista).forEach(function (l) {
                envio.appendChild(oculto('muestra_id[]', l.muestra));
                envio.appendChild(oculto('servicio_id[]', f.extra ? 'x' + f.servicioPk : f.id));
                envio.appendChild(oculto('norma[]', f.norma));
                envio.appendChild(oculto('metodo[]', f.metodo));
                envio.appendChild(oculto('tecnico_id[]', l.tecnico));
                envio.appendChild(oculto('entrega_detalle[]', l.fecha));
            });
        });
        asignados.forEach(function (g) {
            g.lineas.forEach(function (l) {
                if (l.bloqueado) return;
                if (l.quitar) { envio.appendChild(oculto('quitar_detalle_id[]', l.detalle)); return; }
                if (!l.dirty || !l.tecnico || !l.fecha) return;
                envio.appendChild(oculto('edit_detalle_id[]', l.detalle));
                envio.appendChild(oculto('edit_tecnico_id[]', l.tecnico));
                envio.appendChild(oculto('edit_entrega[]', l.fecha));
            });
        });
        incidencias.forEach(function (i) {
            if (!(i.detalle || '').trim()) return;
            envio.appendChild(oculto('incidencia_detalle[]', i.detalle));
            envio.appendChild(oculto('incidencia_fecha[]', i.fecha));
            envio.appendChild(oculto('incidencia_cliente[]', i.cliente));
            envio.appendChild(oculto('incidencia_responsable_id[]', i.responsable));
            envio.appendChild(oculto('incidencia_autorizado[]', i.autorizada ? 'true' : 'false'));
        });
        $('se-guardar').disabled = true;
    });

    /* ---------- Incidencias ---------- */

    function pintarPrevias() {
        var c = $('se-inc-previas'); c.textContent = '';
        previas.forEach(function (i) {
            var d = el('button', 'block w-full text-left rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs');
            d.type = 'button';
            var pd = el('p', 'font-bold text-slate-700 whitespace-pre-line line-clamp-2', i.detalle);
            d.addEventListener('click', function () { pd.classList.toggle('line-clamp-2'); });
            d.appendChild(pd);
            d.appendChild(el('p', 'text-[11px] text-slate-500 mt-0.5', [i.fecha, i.cliente && ('Cliente: ' + i.cliente), i.responsable && ('Lab: ' + i.responsable), i.autorizada ? 'Autorizada' : 'Sin autorizar'].filter(Boolean).join(' · ')));
            c.appendChild(d);
        });
        vacioIncidencias();
    }

    function vacioIncidencias() {
        $('se-inc-vacio').classList.toggle('hidden', previas.length > 0 || incidencias.length > 0);
    }

    function campoInc(etiqueta, nodo) {
        var w = el('div', ''); w.appendChild(el('span', 'se-label', etiqueta)); w.appendChild(nodo); return w;
    }

    var incAbierta = -1;     // índice de la incidencia desplegada (una a la vez)

    function resumenFecha(v) {
        if (!v) return '';
        var m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})/.exec(v);
        return m ? m[3] + '/' + m[2] + '/' + m[1] + ' ' + m[4] : v;
    }

    function pintarIncidencias() {
        var c = $('se-inc-lista'); c.textContent = '';
        incidencias.forEach(function (inc, idx) {
            var abierta = idx === incAbierta;
            var caja = el('div', 'rounded-xl border ' + (abierta ? 'border-blue-300 shadow-sm' : 'border-slate-200') + ' bg-white');
            var cab = el('button', 'w-full flex items-start gap-2 px-3 py-2.5 text-left');
            cab.type = 'button'; cab.setAttribute('aria-expanded', abierta ? 'true' : 'false');
            cab.appendChild(el('span', 'text-[10px] font-mono text-slate-400 pt-0.5', String(previas.length + idx + 1).padStart(2, '0')));
            var cuerpoCab = el('span', 'flex-1 min-w-0');
            var titulo = (inc.detalle || '').trim() || 'Incidencia sin detalle';
            var tituloEl = el('span', 'block text-xs font-bold text-slate-800 ' + (abierta ? 'whitespace-pre-line' : 'truncate'), titulo);
            cuerpoCab.appendChild(tituloEl);
            if (!abierta) cuerpoCab.appendChild(el('span', 'block text-[11px] text-slate-500 truncate',
                [resumenFecha(inc.fecha), inc.cliente && ('Cliente: ' + inc.cliente), inc.autorizada ? 'Autorizada' : ''].filter(Boolean).join(' · ')));
            cab.appendChild(cuerpoCab);
            var fl = document.createElement('i'); fl.setAttribute('data-lucide', abierta ? 'chevron-up' : 'chevron-down'); fl.className = 'w-4 h-4 text-slate-400 shrink-0 mt-0.5';
            cab.appendChild(fl);
            cab.addEventListener('click', function () { incAbierta = abierta ? -1 : idx; pintarIncidencias(); });
            caja.appendChild(cab);

            if (abierta) {
                var cuerpo = el('div', 'px-3 pb-3 space-y-2 border-t border-slate-100 pt-3');
                var ta = el('textarea', 'se-campo'); ta.rows = 3; ta.placeholder = 'Detalle de la incidencia…'; ta.value = inc.detalle || '';
                ta.addEventListener('input', function () { inc.detalle = ta.value; tituloEl.textContent = ta.value.trim() || 'Incidencia sin detalle'; cambio(); });
                var fe = el('input', 'se-campo'); fe.type = 'datetime-local'; fe.value = inc.fecha || ahoraLocal();
                inc.fecha = fe.value;
                fe.addEventListener('change', function () { inc.fecha = fe.value; cambio(); });
                var cl = el('input', 'se-campo'); cl.placeholder = 'Representante del cliente'; cl.value = inc.cliente || '';
                cl.addEventListener('input', function () { inc.cliente = cl.value; cambio(); });
                var rs = el('select', 'se-campo'); opcionesTecnico(rs, inc.responsable, '— Responsable lab (JL/SL) —');
                rs.addEventListener('change', function () { inc.responsable = rs.value; cambio(); });
                var pie = el('div', 'flex items-center justify-between');
                var au = el('label', 'flex items-center gap-2 text-[11px] font-black uppercase text-slate-600');
                var ck = document.createElement('input'); ck.type = 'checkbox'; ck.checked = !!inc.autorizada;
                ck.addEventListener('change', function () { inc.autorizada = ck.checked; cambio(); });
                au.appendChild(ck); au.appendChild(document.createTextNode('Autorizar'));
                var q = el('button', 'p-1.5 text-slate-400 hover:text-rose-600'); q.type = 'button'; q.setAttribute('aria-label', 'Quitar incidencia');
                var ic = document.createElement('i'); ic.setAttribute('data-lucide', 'trash-2'); ic.className = 'w-4 h-4'; q.appendChild(ic);
                q.addEventListener('click', function () { incidencias.splice(idx, 1); incAbierta = -1; pintarIncidencias(); cambio(); });
                pie.appendChild(au); pie.appendChild(q);
                [ta, campoInc('Fecha y hora', fe), campoInc('Cliente', cl), campoInc('Responsable', rs), pie].forEach(function (n) { cuerpo.appendChild(n); });
                caja.appendChild(cuerpo);
                setTimeout(function () { if (!inc.detalle) ta.focus(); }, 0);
            }
            c.appendChild(caja);
        });
        vacioIncidencias();
        icono();
    }

    $('se-inc-agregar').addEventListener('click', function () {
        incidencias.push({ detalle: '', fecha: ahoraLocal(), cliente: '', responsable: '', autorizada: false });
        incAbierta = incidencias.length - 1;      // la nueva se abre y las demás se pliegan
        pintarIncidencias(); cambio();
        var lista = $('se-inc-lista'); if (lista.parentNode) lista.parentNode.scrollTop = lista.parentNode.scrollHeight;
    });

    /* ---------- Cabecera: plazo → entrega, cotización ---------- */

    function calcularEntrega() {
        var base = $('fecha_solicitud').value, dias = parseInt($('dias_plazo').value, 10);
        if (base && !isNaN(dias)) {
            var d = new Date(base + 'T00:00:00'); d.setDate(d.getDate() + dias);
            $('fecha_entrega_programada').value = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
            fechaPorDefecto(); cambio();
        }
    }
    $('fecha_solicitud').addEventListener('change', calcularEntrega);
    $('dias_plazo').addEventListener('input', calcularEntrega);
    $('fecha_entrega_programada').addEventListener('change', function () { fechaPorDefecto(); cambio(); });

    function iniciar() {
        $('se-abrir').addEventListener('click', abrirModal);
        $('se-cerrar').addEventListener('click', cerrarModal);
        $('se-listo').addEventListener('click', cerrarModal);
        opcionesTecnico($('se-tec-todos'), '', '— Elegir técnico —');
        pintarPrevias();
        var sel = $('id_cotizacion');
        var sinOpciones = sel.options.length === 1 && !sel.options[0].value;
        function alElegir(v) {
            if (!v) return;
            var hayTrabajo = filas.some(function (f) { return f.tecnico || f.lineas.some(function (l) { return l.tecnico; }); });
            if (hayTrabajo && !window.confirm('Cambiar de cotización descarta lo que ya asignaste en esta pantalla. ¿Continuar?')) {
                if (tsCotizacion) tsCotizacion.setValue(sel.dataset.anterior || '', true);
                return;
            }
            sel.dataset.anterior = v;
            cargarCotizacion(v).then(function () { fechaPorDefecto(); abrirModal(); });
        }
        if (sinOpciones) { sel.disabled = true; }
        else if (window.TomSelect) {
            tsCotizacion = new TomSelect(sel, {
                create: false, allowEmptyOption: false, maxOptions: 500, searchField: ['text'],
                placeholder: 'Buscar cotización, oferta o cliente…',
                onChange: alElegir,
            });
        } else { sel.addEventListener('change', function () { alElegir(sel.value); }); }
        if (sel.value && !sinOpciones) { sel.dataset.anterior = sel.value; cargarCotizacion(sel.value).then(function () { fechaPorDefecto(); cambio(); abrirModal(); }); }
        icono();
    }

    window.SolicitudEnsayo = { restaurarBorrador: restaurarBorrador };
    document.addEventListener('DOMContentLoaded', iniciar);
})();
