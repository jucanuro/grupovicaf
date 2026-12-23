/* Correo VICAF · HU-LIMS-60: redactar en ventanas flotantes (escritorio, ≥ 1024 px).
   «Nuevo correo», «Responder», «Responder a todos», «Reenviar» y los borradores se
   abren abajo a la derecha sin tapar el correo que se está leyendo. Cada ventana es
   el mismo redactor de siempre (/redactar/<pk>/?flotante=1) en su propio marco, así
   que firma, plantillas, autocompletado, adjuntos y guardado automático son los
   mismos. Las ventanas abiertas se recuerdan en esta pestaña (sessionStorage) y
   vuelven al cambiar de hilo o de carpeta. En el celular todo sigue a pantalla completa. */
(function () {
    'use strict';

    var app = document.querySelector('.app[data-url-redactar]');
    if (!app) { return; }
    var escritorio = window.matchMedia('(min-width: 1024px)');
    var URL_REDACTAR = app.getAttribute('data-url-redactar');            // /redactar/
    var BORRADOR = new RegExp('^' + URL_REDACTAR.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&') + '(\\d+)/$');
    var CLAVE = 'correo.flotantes';
    var ANCHO = 560;
    var HUECO = 12;
    var MAX_ABIERTAS = 3;
    var TITULOS = { nuevo: 'Mensaje nuevo' };

    var urlBorrador = function (pk) { return URL_REDACTAR + pk + '/?flotante=1'; };
    var icono = function (d) {
        return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + d + '</svg>';
    };
    var ICONOS = {
        min: icono('<path d="M5 18h14"/>'),
        max: icono('<path d="M5 9V5h4M19 9V5h-4M5 15v4h4M19 15v4h-4"/>'),
        exp: icono('<path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/>'),
        red: icono('<path d="M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7"/>'),
        x: icono('<path d="M6 6l12 12M18 6L6 18"/>')
    };

    // ------------------------------------------------------------- avisos
    var avisar = function (texto, tipo, deshacer) {
        var caja = document.createElement('div');
        caja.className = 'avisos avisos--izq';
        caja.setAttribute('role', 'status');
        caja.setAttribute('data-aviso-flotante', '');
        var p = document.createElement('p');
        p.className = 'avisos__item avisos__item--' + (tipo || 'success');
        var span = document.createElement('span');
        span.textContent = texto;
        p.appendChild(span);
        caja.appendChild(p);
        document.body.appendChild(caja);
        var cerrar = function (ms) {
            window.setTimeout(function () { caja.classList.add('avisos--ocultar'); }, ms);
            window.setTimeout(function () { caja.remove(); }, ms + 700);
        };
        if (!deshacer || !(deshacer.segundos > 0)) { cerrar(4500); return; }
        // «Deshacer» (HU-LIMS-62): el envío espera en el servidor; si se pulsa a tiempo vuelve a Borradores
        // y se reabre en una ventana con todo lo escrito y los adjuntos.
        p.classList.add('avisos__item--deshacer');
        var boton = document.createElement('button');
        boton.type = 'button';
        boton.className = 'avisos__deshacer';
        p.appendChild(boton);
        var restan = deshacer.segundos;
        var pintar = function () { boton.textContent = 'Deshacer (' + restan + ')'; };
        pintar();
        var reloj = window.setInterval(function () {
            restan -= 1;
            if (restan > 0) { pintar(); return; }
            window.clearInterval(reloj);
            boton.remove();
            cerrar(2500);
        }, 1000);
        boton.addEventListener('click', function () {
            window.clearInterval(reloj);
            boton.disabled = true;
            boton.textContent = 'Deshaciendo…';
            fetch(deshacer.url, {
                method: 'POST', credentials: 'same-origin',
                headers: { 'X-CSRFToken': deshacer.csrf, 'x-requested-with': 'fetch' }
            }).then(function (r) { return r.json().catch(function () { return { ok: false }; }); }).then(function (d) {
                caja.remove();
                if (d.ok) {
                    abrir(urlBorrador(d.pk), String(d.pk), false);
                    avisar(d.texto || 'Envío deshecho.');
                } else {
                    avisar(d.error || 'No se pudo deshacer el envío.', 'error');
                }
            }).catch(function () {
                caja.remove();
                avisar('No se pudo deshacer el envío (sin conexión).', 'error');
            });
        });
    };

    // ------------------------------------------------------------ estado
    var dock = document.createElement('div');
    dock.className = 'flotantes';
    dock.setAttribute('data-flotantes', '');
    var velo = document.createElement('div');
    velo.className = 'flotantes__velo';
    velo.hidden = true;
    document.body.appendChild(velo);
    document.body.appendChild(dock);

    var ventanas = [];
    var recordar = function () {
        var lista = ventanas.filter(function (v) { return v.pk; }).map(function (v) { return { pk: v.pk, min: v.min }; });
        try { window.sessionStorage.setItem(CLAVE, JSON.stringify(lista)); } catch (e) { /* sin almacenamiento */ }
    };
    var recordadas = function () {
        try { return JSON.parse(window.sessionStorage.getItem(CLAVE) || '[]') || []; } catch (e) { return []; }
    };
    var buscar = function (pk) { return ventanas.filter(function (v) { return v.pk && String(v.pk) === String(pk); })[0]; };

    var pintarTitulo = function (v) {
        v.nombre.textContent = v.asunto || v.base || TITULOS.nuevo;
        v.estado.textContent = v.textoEstado || '';
        v.el.setAttribute('aria-label', 'Redactar: ' + v.nombre.textContent);
    };

    // Solo caben las que entran en la pantalla (máx. 3 abiertas); las demás se minimizan.
    var ajustar = function (prioridad) {
        var cupo = Math.max(1, Math.min(MAX_ABIERTAS, Math.floor((window.innerWidth - 32 + HUECO) / (ANCHO + HUECO))));
        var abiertas = ventanas.filter(function (v) { return !v.min; });
        while (abiertas.length > cupo) {
            var victima = abiertas.filter(function (v) { return v !== prioridad; })[0];
            minimizar(victima, true);
            abiertas = ventanas.filter(function (v) { return !v.min; });
        }
    };
    var minimizar = function (v, si) {
        if (si && v.exp) { expandir(v, false); }
        v.min = si;
        v.el.classList.toggle('flotante--min', si);
        v.btnMin.setAttribute('aria-label', si ? 'Abrir' : 'Minimizar');
        v.btnMin.title = si ? 'Abrir' : 'Minimizar';
        v.btnMin.innerHTML = si ? ICONOS.max : ICONOS.min;
        v.titulo.setAttribute('aria-expanded', si ? 'false' : 'true');
        if (!si) { ajustar(v); }
        recordar();
    };
    var expandir = function (v, si) {
        ventanas.forEach(function (o) {
            if (o !== v && o.exp) { o.exp = false; o.el.classList.remove('flotante--expandida'); }
        });
        if (si && v.min) { minimizar(v, false); }
        v.exp = si;
        v.el.classList.toggle('flotante--expandida', si);
        v.btnExp.setAttribute('aria-label', si ? 'Reducir' : 'Expandir');
        v.btnExp.title = si ? 'Reducir' : 'Expandir';
        v.btnExp.innerHTML = si ? ICONOS.red : ICONOS.exp;
        velo.hidden = !ventanas.some(function (o) { return o.exp; });
    };
    var quitar = function (v) {
        if (v.exp) { expandir(v, false); }
        ventanas = ventanas.filter(function (o) { return o !== v; });
        v.el.remove();
        recordar();
    };
    // Cerrar = guardar lo último y dejarlo en Borradores (como hoy).
    var cerrar = function (v) {
        var redactor = null;
        try { redactor = v.marco.contentWindow && v.marco.contentWindow.vicafRedactar; } catch (e) { redactor = null; }
        v.estado.textContent = 'Guardando…';
        var guardado = redactor ? redactor.guardar() : Promise.resolve();
        var limite = new Promise(function (listo) { window.setTimeout(listo, 4000); });
        Promise.race([guardado, limite]).catch(function () { /* el borrador ya estaba guardado */ }).then(function () {
            quitar(v);
            if (v.pk) { avisar('El borrador quedó en Borradores.'); }
        });
    };

    // Al cargar el marco: si es el redactor, se toma su número; si no (enviado, error, sesión vencida), se cierra.
    var leerMarco = function (v) {
        var doc = null;
        try { doc = v.marco.contentDocument; } catch (e) { doc = null; }
        if (doc && doc.location && doc.location.href === 'about:blank') { return; }  // el marco aún no carga
        var raiz = doc && doc.querySelector('[data-redactar-flotante]');
        if (raiz) {
            var pk = raiz.getAttribute('data-pk');
            var otra = buscar(pk);
            if (otra && otra !== v) { quitar(v); minimizar(otra, false); return; }
            v.pk = pk;
            v.base = raiz.getAttribute('data-titulo');
            var asunto = doc.querySelector('#form-redactar input[name="asunto"]');
            v.asunto = asunto ? asunto.value : '';
            pintarTitulo(v);
            recordar();
            return;
        }
        if (doc && doc.querySelector('[data-flotante-listo]')) { return; }  // lo avisa por mensaje
        quitar(v);
        avisar(v.pk ? 'Ese borrador ya no está disponible (quizá ya se envió).' : 'No se pudo abrir el redactor.', 'error');
    };

    var abrir = function (src, pk, min) {
        var ya = pk && buscar(pk);
        if (ya) { minimizar(ya, false); return ya; }
        var el = document.createElement('section');
        el.className = 'flotante';
        el.setAttribute('role', 'dialog');
        el.setAttribute('data-flotante', '');
        el.innerHTML = '<header class="flotante__cab">'
            + '<button type="button" class="flotante__titulo" data-flotante-titulo aria-expanded="true"><strong></strong><small></small></button>'
            + '<button type="button" class="flotante__boton" data-flotante-min aria-label="Minimizar" title="Minimizar">' + ICONOS.min + '</button>'
            + '<button type="button" class="flotante__boton" data-flotante-exp aria-label="Expandir" title="Expandir">' + ICONOS.exp + '</button>'
            + '<button type="button" class="flotante__boton" data-flotante-cerrar aria-label="Cerrar (queda en Borradores)" title="Cerrar · queda en Borradores">' + ICONOS.x + '</button>'
            + '</header>';
        var marco = document.createElement('iframe');
        marco.className = 'flotante__marco';
        marco.title = 'Redactar correo';
        marco.setAttribute('data-flotante-marco', '');
        marco.src = src;
        el.appendChild(marco);
        var v = {
            el: el, marco: marco, pk: pk ? String(pk) : null, min: false, exp: false,
            titulo: el.querySelector('[data-flotante-titulo]'),
            nombre: el.querySelector('[data-flotante-titulo] strong'),
            estado: el.querySelector('[data-flotante-titulo] small'),
            btnMin: el.querySelector('[data-flotante-min]'),
            btnExp: el.querySelector('[data-flotante-exp]'),
            base: TITULOS.nuevo, asunto: '', textoEstado: 'Abriendo…'
        };
        pintarTitulo(v);
        v.titulo.addEventListener('click', function () { minimizar(v, !v.min); });
        v.btnMin.addEventListener('click', function () { minimizar(v, !v.min); });
        v.btnExp.addEventListener('click', function () { expandir(v, !v.exp); });
        el.querySelector('[data-flotante-cerrar]').addEventListener('click', function () { cerrar(v); });
        marco.addEventListener('load', function () { leerMarco(v); });
        ventanas.push(v);
        dock.appendChild(el);
        if (min) { minimizar(v, true); } else { ajustar(v); }
        recordar();
        return v;
    };

    // El marco avisa el asunto, el estado de guardado y cuando termina (enviado o descartado).
    window.addEventListener('message', function (e) {
        if (e.origin !== window.location.origin || !e.data || e.data.tipo !== 'vicaf-redactar') { return; }
        var v = ventanas.filter(function (o) { return o.marco.contentWindow === e.source; })[0];
        if (!v) { return; }
        if (e.data.evento === 'estado') {
            if (e.data.pk) { v.pk = String(e.data.pk); }
            v.asunto = e.data.asunto || '';
            v.textoEstado = e.data.estado || '';
            pintarTitulo(v);
            recordar();
        } else if (e.data.evento === 'listo') {
            quitar(v);
            avisar(e.data.texto || 'Listo.', null, e.data.deshacer ? {
                url: e.data.deshacer, segundos: e.data.segundos, csrf: e.data.csrf
            } : null);
        }
    });
    velo.addEventListener('click', function () { ventanas.forEach(function (v) { if (v.exp) { expandir(v, false); } }); });
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') { ventanas.forEach(function (v) { if (v.exp) { expandir(v, false); } }); }
    });
    window.addEventListener('resize', function () { if (escritorio.matches) { ajustar(null); } });

    // -------------------------------------------- enlaces que abren el redactor
    var paraFlotante = function (a) {
        if (!a || a.hasAttribute('download') || (a.target && a.target !== '_self')) { return null; }
        if (a.closest('[data-no-flotante], .redactor')) { return null; }
        var u;
        try { u = new URL(a.href, window.location.href); } catch (err) { return null; }
        if (u.origin !== window.location.origin || u.searchParams.get('completo') === '1') { return null; }
        if (u.pathname === URL_REDACTAR) {
            u.searchParams.set('flotante', '1');
            return { src: u.pathname + u.search, pk: null };
        }
        var m = u.pathname.match(BORRADOR);
        return m ? { src: urlBorrador(m[1]), pk: m[1] } : null;
    };
    document.addEventListener('click', function (e) {
        if (!escritorio.matches || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) { return; }
        var destino = paraFlotante(e.target.closest('a[href]'));
        if (!destino) { return; }
        e.preventDefault();
        abrir(destino.src, destino.pk, false);
    });

    // ------------------------------------------------------------ arranque
    var enPantalla = document.querySelector('#form-redactar[data-pk]');
    var pkEnPantalla = enPantalla ? enPantalla.getAttribute('data-pk') : null;
    var aFlotante = app.getAttribute('data-redactar-a-flotante');
    // Con avisos (p. ej. un error al enviar) se queda en la pantalla para que se lean.
    if (escritorio.matches && pkEnPantalla && aFlotante && !document.querySelector('.avisos')) {
        // Un borrador abierto por enlace directo (Borradores, «Enviar al cliente» del LIMS…)
        // pasa a ventana flotante sobre la bandeja de su cuenta.
        var lista = recordadas().filter(function (r) { return String(r.pk) !== String(pkEnPantalla); });
        lista.push({ pk: pkEnPantalla, min: false });
        try {
            window.sessionStorage.setItem(CLAVE, JSON.stringify(lista));
            window.location.replace(aFlotante);
            return;
        } catch (err) { /* sin almacenamiento: queda en la pantalla de siempre */ }
    }
    if (escritorio.matches) {
        recordadas().forEach(function (r) {
            if (r && r.pk && String(r.pk) !== String(pkEnPantalla)) { abrir(urlBorrador(r.pk), r.pk, !!r.min); }
        });
    }
}());
