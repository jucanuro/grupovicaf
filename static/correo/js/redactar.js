/* Correo VICAF: editor (Quill 2), autoguardado, destinatarios, adjuntos,
   cotizaciones del LIMS y firmas. Sirve también al formulario de firmas. */
(function () {
    'use strict';

    var form = document.getElementById('form-redactar') || document.querySelector('[data-form-firma]');
    if (!form) { return; }
    var esCorreo = form.id === 'form-redactar';
    var respaldo = document.getElementById('cuerpo-html');
    var contenedor = form.querySelector('[data-editor]');
    var csrf = form.querySelector('input[name="csrfmiddlewaretoken"]').value;
    var quill = null;
    var sucio = false;
    var $ = function (sel) { return form.querySelector(sel) || document.querySelector(sel); };

    var pedir = function (url, opciones) {
        opciones = opciones || {};
        opciones.headers = Object.assign({ 'X-CSRFToken': csrf, 'x-requested-with': 'fetch' }, opciones.headers || {});
        opciones.credentials = 'same-origin';
        return fetch(url, opciones).then(function (r) {
            return r.json().catch(function () { return {}; }).then(function (datos) {
                if (!r.ok) { throw new Error(datos.error || 'No se pudo completar la acción (' + r.status + ').'); }
                return datos;
            });
        });
    };
    var peso = function (n) {
        if (n < 1024) { return n + ' B'; }
        if (n < 1048576) { return (n / 1024).toFixed(0) + ' KB'; }
        return (n / 1048576).toFixed(1) + ' MB';
    };
    var crear = function (etiqueta, atributos, texto) {
        var el = document.createElement(etiqueta);
        Object.keys(atributos || {}).forEach(function (k) { el.setAttribute(k, atributos[k]); });
        if (texto) { el.textContent = texto; }
        return el;
    };

    // ------------------------------------------------------------ editor
    var FUENTES = [['', 'Plus Jakarta Sans'], ['Arial', 'Arial'], ['Verdana', 'Verdana'], ['Tahoma', 'Tahoma'],
        ['Georgia', 'Georgia'], ['Times New Roman', 'Times New Roman'], ['Courier New', 'Courier New']];
    var TAMANOS = [['12px', 'Pequeño'], ['', 'Normal'], ['18px', 'Grande'], ['24px', 'Muy grande'], ['32px', 'Enorme']];

    var barra = function () {
        var t = crear('div', { 'class': 'editor__barra', role: 'toolbar', 'aria-label': 'Formato' });
        var grupo = function () { var g = crear('span', { 'class': 'ql-formats' }); t.appendChild(g); return g; };
        var selector = function (g, clase, opciones, etiqueta) {
            var s = crear('select', { 'class': clase, 'aria-label': etiqueta });
            opciones.forEach(function (o) {
                var op = crear('option', o[0] ? { value: o[0] } : { selected: 'selected' }, o[1]);
                s.appendChild(op);
            });
            g.appendChild(s);
        };
        var boton = function (g, clase, valor, etiqueta) {
            var b = crear('button', { type: 'button', 'class': clase, 'aria-label': etiqueta, title: etiqueta });
            if (valor) { b.value = valor; }
            g.appendChild(b);
        };
        var g = grupo();
        selector(g, 'ql-font', FUENTES, 'Fuente');
        selector(g, 'ql-size', TAMANOS, 'Tamaño');
        g = grupo();
        boton(g, 'ql-bold', '', 'Negrita'); boton(g, 'ql-italic', '', 'Cursiva');
        boton(g, 'ql-underline', '', 'Subrayado'); boton(g, 'ql-strike', '', 'Tachado');
        g = grupo();
        var s = crear('select', { 'class': 'ql-color', 'aria-label': 'Color de texto' }); g.appendChild(s);
        s = crear('select', { 'class': 'ql-background', 'aria-label': 'Resaltado' }); g.appendChild(s);
        g = grupo();
        boton(g, 'ql-list', 'ordered', 'Lista numerada'); boton(g, 'ql-list', 'bullet', 'Lista con viñetas');
        selector(g, 'ql-align', [['', 'Izquierda'], ['center', 'Centro'], ['right', 'Derecha'], ['justify', 'Justificado']], 'Alineación');
        g = grupo();
        boton(g, 'ql-link', '', 'Enlace'); boton(g, 'ql-image', '', 'Insertar imagen');
        boton(g, 'ql-clean', '', 'Quitar formato');
        return t;
    };

    var html = function () {
        if (!quill) { return respaldo.value; }
        var salida = quill.getSemanticHTML();
        // Quill 2.0.3 convierte todos los espacios en &nbsp;: se devuelven a espacios normales.
        salida = salida.replace(/&nbsp;/g, ' ').replace(/<p><\/p>/g, '<p><br></p>');
        return salida;
    };
    // Un enlace pegado o escrito queda como link (pedido de Raquel, 2026-12-17): Quill no lo hace solo.
    var URL_SUELTA = /(^|[\s(\[<"'])((?:https?:\/\/|www\.)[^\s<>"]+)/gi;
    var enlazar = function (todo) {
        if (!quill) { return; }
        var texto = quill.getText();
        var sel = quill.getSelection();
        var m;
        URL_SUELTA.lastIndex = 0;
        while ((m = URL_SUELTA.exec(texto)) !== null) {
            var url = m[2].replace(/[.,;:!?)\]}'"]+$/, '');
            var inicio = m.index + m[1].length;
            var fin = inicio + url.length;
            // Mientras se escribe, la URL que termina en el cursor todavía puede crecer.
            if (!todo && sel && sel.length === 0 && sel.index === fin) { continue; }
            if (quill.getFormat(inicio, url.length).link) { continue; }
            var destino = /^www\./i.test(url) ? 'https://' + url : url;
            quill.formatText(inicio, url.length, 'link', destino, 'silent');
        }
    };
    var sincronizar = function () { enlazar(true); respaldo.value = html(); };

    var subirImagen = function () {
        var input = crear('input', { type: 'file', accept: 'image/png,image/jpeg,image/gif,image/webp' });
        input.addEventListener('change', function () {
            var archivo = input.files[0];
            if (!archivo) { return; }
            var rango = quill.getSelection(true);
            if (!esCorreo) {
                // Firma: la imagen va dentro del HTML (data:), sin adjunto.
                if (archivo.size > 200 * 1024) { window.alert('Usa una imagen de menos de 200 KB para la firma.'); return; }
                var lector = new FileReader();
                lector.onload = function () { quill.insertEmbed(rango.index, 'image', lector.result, 'user'); };
                lector.readAsDataURL(archivo);
                return;
            }
            var datos = new FormData();
            datos.append('archivo', archivo);
            datos.append('incrustado', '1');
            pedir(form.dataset.adjuntos, { method: 'POST', body: datos }).then(function (r) {
                quill.insertEmbed(rango.index, 'image', r.url, 'user');
                pintarPeso(r);
            }).catch(function (err) { avisar(err.message); });
        });
        input.click();
    };

    if (window.Quill && contenedor) {
        var Quill = window.Quill;
        var Fuente = Quill.import('attributors/style/font');
        Fuente.whitelist = FUENTES.map(function (f) { return f[0]; }).filter(Boolean);
        Quill.register(Fuente, true);
        var Tamano = Quill.import('attributors/style/size');
        Tamano.whitelist = TAMANOS.map(function (t) { return t[0]; }).filter(Boolean);
        Quill.register(Tamano, true);
        Quill.register(Quill.import('attributors/style/align'), true);
        Quill.register(Quill.import('attributors/style/color'), true);
        Quill.register(Quill.import('attributors/style/background'), true);

        var herramientas = barra();
        contenedor.parentNode.insertBefore(herramientas, contenedor);
        quill = new Quill(contenedor, {
            theme: 'snow',
            placeholder: esCorreo ? 'Escribe tu mensaje…' : 'Nombre, cargo, teléfono…',
            modules: { toolbar: { container: herramientas, handlers: { image: subirImagen } } }
        });
        quill.clipboard.dangerouslyPasteHTML(0, respaldo.value || '', 'silent');
        quill.setSelection(0, 0, 'silent');
        quill.root.setAttribute('aria-label', esCorreo ? 'Cuerpo del mensaje' : 'Firma');
        quill.root.setAttribute('role', 'textbox');
        quill.root.setAttribute('aria-multiline', 'true');
        respaldo.hidden = true;
        respaldo.classList.add('oculto');
        // En la ventana flotante la barra de formato va abajo, junto a Enviar (como Gmail).
        var barraAcciones = form.querySelector('.redactor__barra');
        if (form.classList.contains('redactor--flotante') && barraAcciones) {
            var pie = crear('div', { 'class': 'redactor__pie' });
            pie.appendChild(herramientas);
            pie.appendChild(barraAcciones);
            form.appendChild(pie);
        }
        quill.on('text-change', function (delta, antes, fuente) {
            sucio = true;
            if (fuente === 'user') { window.setTimeout(function () { enlazar(false); }, 0); }
        });
    }

    form.addEventListener('submit', function () { sincronizar(); sucio = false; });

    if (!esCorreo) { return; }

    // ------------------------------------------------------- autoguardado
    var estado = document.querySelector('[data-estado-guardado]');
    form.addEventListener('input', function () { sucio = true; });
    // Ventana flotante (HU-LIMS-60): el marco cuenta a la bandeja el asunto y el estado de guardado.
    var flotante = document.querySelector('[data-redactar-flotante]');
    var avisarMarco = function () {
        if (!flotante || window.parent === window) { return; }
        var asunto = form.querySelector('input[name="asunto"]');
        window.parent.postMessage({
            tipo: 'vicaf-redactar', evento: 'estado', pk: form.dataset.pk,
            asunto: asunto ? asunto.value : '', estado: estado ? estado.textContent : ''
        }, window.location.origin);
    };
    var guardar = function (alSalir) {
        if (!sucio) { return Promise.resolve(); }
        sincronizar();
        sucio = false;
        if (estado) { estado.textContent = 'Guardando…'; }
        avisarMarco();
        return pedir(form.dataset.guardar, { method: 'POST', body: new FormData(form), keepalive: !!alSalir })
            .then(function (r) {
                if (estado) { estado.textContent = 'Guardado ' + r.guardado; }
                avisarMarco();
            })
            .catch(function () {
                sucio = true;
                if (estado) { estado.textContent = 'Sin guardar'; }
                avisarMarco();
            });
    };
    window.setInterval(guardar, 15000);
    document.addEventListener('visibilitychange', function () { if (document.visibilityState === 'hidden') { guardar(true); } });
    // Al cambiar de página (o cerrar la ventana flotante) se guarda lo último escrito.
    window.addEventListener('pagehide', function () { guardar(true); });
    window.vicafRedactar = { guardar: function () { return guardar(false); }, pk: form.dataset.pk };
    if (flotante) {
        var campoAsunto = form.querySelector('input[name="asunto"]');
        if (campoAsunto) { campoAsunto.addEventListener('input', avisarMarco); }
        avisarMarco();
    }

    // ---------------------------------------------------------- adjuntos
    var aviso = document.querySelector('[data-aviso-adjuntos]');
    var avisar = function (texto) { if (aviso) { aviso.textContent = texto || ''; } };
    var barraPeso = document.querySelector('[data-peso]');
    var textoPeso = document.querySelector('[data-peso-texto]');
    var listaAdj = document.querySelector('[data-lista-adjuntos]');
    var estadoAdj = { total: barraPeso ? Number(barraPeso.value) : 0, maximo: barraPeso ? Number(barraPeso.max) : 0, n: 0 };

    var pintarPeso = function (r) {
        estadoAdj.total = r.total; estadoAdj.maximo = r.maximo;
        if (barraPeso) { barraPeso.max = r.maximo; barraPeso.value = r.total; }
        if (textoPeso) { textoPeso.textContent = peso(r.total) + ' de ' + peso(r.maximo); }
    };
    // Etiqueta de tipo por extensión (misma tabla que correo/tipos_archivo.py).
    var TIPOS = [
        ['pdf', 'PDF', ['pdf']], ['excel', 'XLS', ['xls', 'xlsx', 'xlsm', 'xlsb', 'csv', 'ods']],
        ['word', 'DOC', ['doc', 'docx', 'docm', 'rtf', 'odt']], ['ppt', 'PPT', ['ppt', 'pptx', 'pps', 'ppsx', 'odp']],
        ['imagen', 'IMG', ['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'svg', 'heic', 'tif', 'tiff']],
        ['zip', 'ZIP', ['zip', 'rar', '7z', 'tar', 'gz']], ['texto', 'TXT', ['txt', 'log', 'md']],
        ['xml', 'XML', ['xml', 'json']], ['cad', 'CAD', ['dwg', 'dxf']], ['correo', 'EML', ['eml', 'msg']]
    ];
    var etiquetaTipo = function (nombre) {
        var ext = (/\.([^.]+)$/.exec(nombre || '') || [])[1];
        ext = (ext || '').toLowerCase();
        var tipo = TIPOS.filter(function (t) { return t[2].indexOf(ext) !== -1; })[0];
        var el = crear('span', { 'class': 'tipo tipo--' + (tipo ? tipo[0] : 'otro'), 'aria-hidden': 'true' },
            tipo ? tipo[1] : (ext && ext.length <= 4 ? ext.toUpperCase() : 'ARCH'));
        return el;
    };
    var pintarAdjuntos = function (r) {
        pintarPeso(r);
        estadoAdj.n = r.adjuntos.length;
        listaAdj.textContent = '';
        r.adjuntos.forEach(function (a) {
            var li = crear('li', { 'class': 'adjunto', 'data-id': a.id });
            var enlace = crear('a', { 'class': 'adjunto__nombre', href: a.url, download: '' }, a.nombre);
            var pesoEl = crear('span', { 'class': 'adjunto__peso mono' }, peso(a.tamano));
            var quitar = crear('button', { type: 'button', 'class': 'boton-icono boton-icono--chico', 'aria-label': 'Quitar ' + a.nombre, title: 'Quitar' }, '×');
            quitar.addEventListener('click', function () {
                pedir(form.dataset.quitar.replace('/0/', '/' + a.id + '/'), { method: 'POST' })
                    .then(pintarAdjuntos).catch(function (err) { avisar(err.message); });
            });
            li.appendChild(etiquetaTipo(a.nombre)); li.appendChild(enlace); li.appendChild(pesoEl); li.appendChild(quitar);
            listaAdj.appendChild(li);
        });
    };
    if (listaAdj) {
        pedir(form.dataset.adjuntos).then(pintarAdjuntos).catch(function () { /* queda la lista del servidor */ });
    }

    var subir = document.querySelector('[data-subir]');
    var subirArchivos = function (archivos) {
            var siguiente = function () {
                var archivo = archivos.shift();
                if (!archivo) { avisar(''); return; }
                if (estadoAdj.total + archivo.size > estadoAdj.maximo) {
                    avisar('«' + archivo.name + '» no cabe: el límite es ' + peso(estadoAdj.maximo) + ' por correo.');
                    return;
                }
                avisar('Subiendo «' + archivo.name + '»…');
                var datos = new FormData();
                datos.append('archivo', archivo);
                pedir(form.dataset.adjuntos, { method: 'POST', body: datos })
                    .then(function (r) { pintarAdjuntos(r); siguiente(); })
                    .catch(function (err) { avisar(err.message); });
            };
            siguiente();
    };
    if (subir) {
        subir.addEventListener('change', function () {
            var archivos = Array.prototype.slice.call(subir.files);
            subir.value = '';
            subirArchivos(archivos);
        });
        // Arrastrar archivos sobre el correo los adjunta (también sobre el editor).
        var zona = document.querySelector('[data-zona-soltar]');
        var conArchivos = function (e) { return e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types, 'Files') >= 0; };
        var profundidad = 0;
        form.addEventListener('dragenter', function (e) {
            if (!conArchivos(e)) { return; }
            profundidad += 1;
            if (zona) { zona.hidden = false; }
        }, true);
        form.addEventListener('dragleave', function (e) {
            if (!conArchivos(e)) { return; }
            profundidad = Math.max(0, profundidad - 1);
            if (zona && !profundidad) { zona.hidden = true; }
        }, true);
        form.addEventListener('dragover', function (e) { if (conArchivos(e)) { e.preventDefault(); } }, true);
        form.addEventListener('drop', function (e) {
            if (!conArchivos(e)) { return; }
            e.preventDefault();
            e.stopPropagation();
            profundidad = 0;
            if (zona) { zona.hidden = true; }
            subirArchivos(Array.prototype.slice.call(e.dataTransfer.files));
        }, true);
    }

    // ------------------------------------------------------ cotizaciones
    var dialogo = document.querySelector('[data-dialogo-cotizaciones]');
    var abrirCot = document.querySelector('[data-abrir-cotizaciones]');
    if (dialogo && abrirCot) {
        var buscador = dialogo.querySelector('[data-buscar-cotizacion]');
        var resultados = dialogo.querySelector('[data-resultados-cotizacion]');
        var espera = null;
        var buscarCot = function () {
            pedir(form.dataset.cotizaciones + '?q=' + encodeURIComponent(buscador.value.trim())).then(function (r) {
                resultados.textContent = '';
                if (!r.resultados.length) { resultados.appendChild(crear('li', { 'class': 'nota' }, 'Sin resultados.')); }
                r.resultados.forEach(function (c) {
                    var li = crear('li');
                    var b = crear('button', { type: 'button', 'class': 'resultado-cot' });
                    b.appendChild(crear('strong', {}, c.numero));
                    b.appendChild(crear('span', {}, c.cliente + (c.asunto ? ' · ' + c.asunto : '')));
                    b.appendChild(crear('small', { 'class': 'mono' }, c.fecha + ' · ' + c.estado));
                    b.addEventListener('click', function () { adjuntarCot(c); });
                    li.appendChild(b);
                    resultados.appendChild(li);
                });
            }).catch(function (err) { resultados.textContent = err.message; });
        };
        var adjuntarCot = function (c) {
            dialogo.close();
            var antes = estadoAdj.n;
            var datos = new FormData();
            datos.append('cotizacion', c.id);
            avisar('Generando el PDF de la cotización ' + c.numero + '…');
            pedir(form.dataset.cotizacion, { method: 'POST', body: datos }).then(function () {
                var intentos = 0;
                var revisar = function () {
                    intentos += 1;
                    pedir(form.dataset.adjuntos).then(function (r) {
                        if (r.adjuntos.length > antes) { pintarAdjuntos(r); avisar('Cotización ' + c.numero + ' adjunta.'); }
                        else if (intentos < 20) { window.setTimeout(revisar, 2000); }
                        else { avisar('La cotización tarda más de lo normal; revisa en un momento.'); }
                    });
                };
                window.setTimeout(revisar, 1500);
            }).catch(function (err) { avisar(err.message); });
        };
        abrirCot.addEventListener('click', function () {
            dialogo.showModal();
            buscador.focus();
            buscarCot();
        });
        buscador.addEventListener('input', function () {
            window.clearTimeout(espera);
            espera = window.setTimeout(buscarCot, 250);
        });
        dialogo.querySelector('[data-cerrar]').addEventListener('click', function () { dialogo.close(); });
    }

    // ------------------------------------------------------------- firmas
    var selFirma = document.querySelector('[data-insertar-firma]');
    var bloqueFirma = document.querySelector('[data-firma-bloque]');
    var marcoFirma = bloqueFirma && bloqueFirma.querySelector('[data-firma-marco]');
    // La firma se ve como una tarjeta del tamaño de la firma (sin el recuadro blanco a todo el ancho),
    // sobre el fondo del tema, y se achica si no cabe. Lo que se envía no cambia.
    var ajustarMarco = function () {
        var d;
        try { d = marcoFirma.contentDocument; } catch (e) { return; /* otro origen */ }
        if (!d || !d.body) { return; }
        var raiz = d.documentElement;
        var cuerpo = d.body;
        var oscuro = document.documentElement.classList.contains('dark');
        // Mismo esquema de color que la página: si no, el navegador pinta el marco de blanco.
        raiz.style.colorScheme = oscuro ? 'dark' : 'light';
        // El fondo de <html> debe ser el de la página: si queda transparente, toma el blanco del <body>.
        var fondo = 'transparent';
        for (var el = bloqueFirma; el && el.nodeType === 1; el = el.parentNode) {
            var c = window.getComputedStyle(el).backgroundColor;
            if (c && c !== 'transparent' && !/rgba\(.*,\s*0\)$/.test(c)) { fondo = c; break; }
        }
        raiz.style.background = fondo;
        cuerpo.style.color = '#0F172A';
        cuerpo.style.display = 'inline-block';
        cuerpo.style.margin = '0';
        cuerpo.style.padding = '4px 12px 12px';
        cuerpo.style.background = '#ffffff';
        cuerpo.style.borderRadius = '10px';
        cuerpo.style.boxShadow = oscuro ? '0 0 0 1px #2A3A52' : '0 0 0 1px #E2E8F0';
        raiz.style.zoom = '';
        var ancho = cuerpo.offsetWidth + 2;
        var disponible = marcoFirma.clientWidth;
        var escala = ancho > disponible ? Math.max(0.5, disponible / ancho) : 1;
        if (escala < 1) { raiz.style.zoom = escala.toFixed(3); }
        marcoFirma.style.height = Math.ceil((cuerpo.offsetHeight + 4) * escala) + 'px';
    };
    document.addEventListener('vicaf:tema', function () { if (marcoFirma) { ajustarMarco(); } });
    window.addEventListener('resize', function () { if (marcoFirma) { ajustarMarco(); } });
    var cambiarBloque = function (datos, alTerminar) {
        var cuerpo = new FormData();
        Object.keys(datos).forEach(function (k) { cuerpo.append(k, datos[k]); });
        pedir(bloqueFirma.getAttribute('data-url-firma'), { method: 'POST', body: cuerpo }).then(alTerminar).catch(function (e) {
            window.alert(e.message);
        });
    };
    if (marcoFirma) { marcoFirma.addEventListener('load', ajustarMarco); }
    if (bloqueFirma) {
        bloqueFirma.querySelector('[data-quitar-firma-bloque]').addEventListener('click', function () {
            cambiarBloque({ quitar: '1' }, function () { bloqueFirma.hidden = true; });
        });
    }
    if (selFirma && quill) {
        selFirma.addEventListener('change', function () {
            var opcion = selFirma.options[selFirma.selectedIndex];
            if (opcion && opcion.getAttribute('data-rica') && bloqueFirma) {
                // Firma con plantilla: va como bloque aparte, sin pasar por el editor.
                cambiarBloque({ firma_id: selFirma.value }, function () {
                    bloqueFirma.hidden = false;
                    marcoFirma.contentWindow.location.reload();
                });
            } else {
                var fuente = document.querySelector('textarea[data-firma-html="' + selFirma.value + '"]');
                if (fuente) {
                    var rango = quill.getSelection() || { index: quill.getLength() };
                    quill.clipboard.dangerouslyPasteHTML(rango.index, fuente.value, 'user');
                }
            }
            selFirma.value = '';
        });
    }

    // ------------------------------------------------- plantillas de respuesta
    // Se insertan con los datos del requerimiento del correo (cliente, cantidad, fechas) ya rellenados.
    var selPlantilla = document.querySelector('[data-insertar-plantilla]');
    if (selPlantilla && quill) {
        selPlantilla.addEventListener('change', function () {
            if (!selPlantilla.value) { return; }
            var url = selPlantilla.getAttribute('data-url-plantilla').replace(/0\/$/, selPlantilla.value + '/');
            var hilo = selPlantilla.getAttribute('data-hilo');
            if (hilo) { url += '?hilo=' + encodeURIComponent(hilo); }
            fetch(url, { credentials: 'same-origin' }).then(function (r) { return r.json(); }).then(function (datos) {
                var rango = quill.getSelection() || { index: 0 };
                quill.clipboard.dangerouslyPasteHTML(rango.index, datos.html || '', 'user');
                var asunto = document.querySelector('input[name="asunto"]');
                if (asunto && !asunto.value.trim() && datos.asunto) { asunto.value = datos.asunto; asunto.dispatchEvent(new Event('input', { bubbles: true })); }
            }).catch(function () { window.alert('No se pudo cargar la plantilla.'); });
            selPlantilla.value = '';
        });
    }

    // ------------------------------- destinatarios como «chips» + autocompletado
    // El campo visible solo sirve para escribir; lo que se envía y autoguarda es
    // un input oculto con el mismo `name` («Nombre <correo>, …»). Sin JS, el
    // campo de texto sigue funcionando como antes.
    var CORREO = /^[^\s@<>(),;:"]+@[^\s@<>(),;:"]+\.[^\s@<>(),;:"]+$/;
    var trocear = function (texto) {
        return (String(texto || '').match(/(?:"[^"]*"|<[^>]*>|[^,;"<])+/g) || [])
            .map(function (t) { return t.trim(); }).filter(Boolean);
    };
    var leer = function (t) {
        var m = t.match(/^(.*)<([^>]*)>\s*$/);
        var nombre = m ? m[1].replace(/"/g, '').trim() : '';
        var correo = (m ? m[2] : t.replace(/"/g, '')).trim().toLowerCase();
        return { nombre: nombre, correo: correo };
    };
    var formatear = function (p) {
        var nombre = (p.nombre || '').replace(/"/g, '').trim();
        if (!nombre) { return p.correo; }
        return (/[,;<>@]/.test(nombre) ? '"' + nombre + '"' : nombre) + ' <' + p.correo + '>';
    };
    var campos = [];
    var filas = {};   // CC y CCO: mostrar/ocultar su fila (abajo).
    var arrastre = null;
    var TIPO_ARRASTRE = 'application/x-vicaf-destinatarios';
    // Fichas elegidas (clic, Ctrl/Cmd+clic, Mayús+clic) para arrastrarlas a otro campo, como Gmail.
    var marcarElegidas = function () {
        campos.forEach(function (c) {
            Array.prototype.forEach.call(c.fichas.children, function (f) {
                var si = c.elegidas.indexOf(f.dataset.correo) >= 0;
                f.classList.toggle('ficha--elegida', si);
                f.setAttribute('aria-selected', si ? 'true' : 'false');
            });
        });
    };
    var soltarSeleccion = function (salvo) {
        campos.forEach(function (c) { if (c !== salvo) { c.elegidas = []; } });
    };
    // Pasa los correos de un campo a otro, sin repetir los que ya estaban allí.
    var mover = function (origen, destino, correos) {
        if (!origen || origen === destino || !correos.length) { return; }
        var pasan = origen.personas.filter(function (p) { return correos.indexOf(p.correo) >= 0; });
        origen.personas = origen.personas.filter(function (p) { return correos.indexOf(p.correo) < 0; });
        pasan.forEach(function (p) {
            if (!destino.personas.some(function (q) { return q.correo === p.correo; })) { destino.personas.push(p); }
        });
        soltarSeleccion(null);   // Tras soltar no queda nada elegido (como Gmail).
        if (filas[destino.nombre]) { filas[destino.nombre].mostrar(false); filas[destino.nombre].auto = false; }
        origen.cambio();
        destino.cambio();
    };
    var empezarArrastre = function () {
        form.classList.add('redactor--arrastrando');
        // Las filas CC/CCO ocultas se abren mientras se arrastra, para poder soltar ahí.
        Object.keys(filas).forEach(function (k) {
            if (!filas[k].visible()) { filas[k].mostrar(false); filas[k].auto = true; }
        });
    };
    var terminarArrastre = function () {
        arrastre = null;
        form.classList.remove('redactor--arrastrando');
        campos.forEach(function (c) { c.caja.classList.remove('destinatarios--soltar'); });
        Object.keys(filas).forEach(function (k) {
            var f = filas[k];
            if (f.auto && !f.oculto.value.trim()) { f.ocultar(); }
            f.auto = false;
        });
    };
    document.addEventListener('mousedown', function (e) {
        if (!e.target.closest || !e.target.closest('.ficha')) {
            if (campos.some(function (c) { return c.elegidas.length; })) { soltarSeleccion(null); marcarElegidas(); }
        }
    });
    var elegidos = function () {
        var todos = [];
        campos.forEach(function (c) { c.personas.forEach(function (p) { todos.push(p.correo); }); });
        return todos;
    };
    var iniciales = function (p) {
        var base = (p.nombre || p.correo.split('@')[0]).replace(/[^\p{L}\p{N} ._-]/gu, ' ');
        var partes = base.split(/[\s._-]+/).filter(Boolean);
        return ((partes[0] || '?').charAt(0) + (partes.length > 1 ? partes[partes.length - 1].charAt(0) : '')).toUpperCase();
    };

    document.querySelectorAll('[data-autocompletar]').forEach(function (input) {
        var caja = input.closest('.autocompletar');
        var lista = document.getElementById(input.getAttribute('aria-controls'));
        var oculto = crear('input', { type: 'hidden', name: input.name });
        input.removeAttribute('name');
        caja.appendChild(oculto);
        caja.classList.add('destinatarios');
        var fichas = crear('span', { 'class': 'destinatarios__fichas' });
        caja.insertBefore(fichas, input);
        var campo = { input: input, personas: [], elegidas: [], fichas: fichas, caja: caja, nombre: oculto.name };
        campos.push(campo);
        var etiqueta = (document.querySelector('label[for="' + input.id + '"]') || {}).textContent || '';
        var opciones = [];
        var activa = -1;
        var espera = null;
        var ultimaConsulta = null;

        var volcar = function () {
            var textos = campo.personas.map(formatear);
            if (input.value.trim()) { textos.push(input.value.trim()); }
            oculto.value = textos.join(', ');
            input.placeholder = campo.personas.length ? '' : (input.dataset.placeholder || '');
        };
        var pintar = function () {
            fichas.textContent = '';
            campo.personas.forEach(function (p, i) {
                var valido = CORREO.test(p.correo);
                var elegida = campo.elegidas.indexOf(p.correo) >= 0;
                var ficha = crear('span', {
                    'class': 'ficha' + (valido ? '' : ' ficha--invalida') + (elegida ? ' ficha--elegida' : ''),
                    tabindex: '-1', 'data-correo': p.correo, draggable: 'true', 'aria-selected': elegida ? 'true' : 'false',
                    title: (valido ? p.correo : p.correo + ' no es un correo válido') + ' · arrastra para pasarlo a otro campo',
                });
                ficha.appendChild(crear('span', { 'class': 'ficha__texto' }, p.nombre || p.correo));
                var quitar = crear('button', {
                    type: 'button', 'class': 'ficha__quitar', tabindex: '-1',
                    'aria-label': 'Quitar ' + (p.nombre ? p.nombre + ' (' + p.correo + ')' : p.correo) + ' de ' + etiqueta,
                }, '×');
                quitar.addEventListener('click', function () { borrar(i); input.focus(); });
                ficha.appendChild(quitar);
                ficha.addEventListener('click', function (e) {
                    if (e.target.closest('.ficha__quitar')) { return; }
                    if (e.shiftKey && campo.ancla) {
                        var a = campo.personas.findIndex(function (q) { return q.correo === campo.ancla; });
                        if (a < 0) { a = i; }
                        campo.elegidas = campo.personas.slice(Math.min(a, i), Math.max(a, i) + 1).map(function (q) { return q.correo; });
                    } else if (e.ctrlKey || e.metaKey) {
                        var k = campo.elegidas.indexOf(p.correo);
                        if (k >= 0) { campo.elegidas.splice(k, 1); } else { campo.elegidas.push(p.correo); }
                        campo.ancla = p.correo;
                    } else {
                        campo.elegidas = [p.correo];
                        campo.ancla = p.correo;
                    }
                    soltarSeleccion(campo);
                    marcarElegidas();
                });
                ficha.addEventListener('dragstart', function (e) {
                    if (campo.elegidas.indexOf(p.correo) < 0) { soltarSeleccion(null); campo.elegidas = [p.correo]; marcarElegidas(); }
                    var van = campo.personas.filter(function (q) { return campo.elegidas.indexOf(q.correo) >= 0; });
                    arrastre = { origen: campo, correos: van.map(function (q) { return q.correo; }) };
                    e.dataTransfer.effectAllowed = 'move';
                    e.dataTransfer.setData(TIPO_ARRASTRE, arrastre.correos.join(','));
                    e.dataTransfer.setData('text/plain', van.map(formatear).join(', '));
                    if (van.length > 1 && e.dataTransfer.setDragImage) {
                        var imagen = crear('span', { 'class': 'ficha ficha--elegida ficha--fantasma' }, van.length + ' destinatarios');
                        document.body.appendChild(imagen);
                        e.dataTransfer.setDragImage(imagen, 12, 14);
                        window.setTimeout(function () { imagen.remove(); }, 0);
                    }
                    // Abrir CC/CCO cambia el diseño: se hace después de que el navegador tomó la imagen.
                    window.setTimeout(empezarArrastre, 0);
                });
                ficha.addEventListener('dragend', terminarArrastre);
                ficha.addEventListener('keydown', function (e) {
                    var varias = campo.elegidas.length > 1 && campo.elegidas.indexOf(p.correo) >= 0;
                    if ((e.key === 'Backspace' || e.key === 'Delete') && varias) {
                        e.preventDefault();
                        campo.personas = campo.personas.filter(function (q) { return campo.elegidas.indexOf(q.correo) < 0; });
                        campo.elegidas = [];
                        cambio();
                        input.focus();
                    } else if (e.key === 'Backspace' || e.key === 'Delete') {
                        e.preventDefault(); borrar(i);
                        var resto = fichas.children;
                        if (resto.length) { resto[Math.min(i, resto.length - 1)].focus(); } else { input.focus(); }
                    } else if (e.key === 'ArrowLeft' && ficha.previousSibling) { e.preventDefault(); ficha.previousSibling.focus(); }
                    else if (e.key === 'ArrowRight') { e.preventDefault(); (ficha.nextSibling || input).focus(); }
                    else if (e.key === 'Enter' || e.key === 'F2') { e.preventDefault(); editar(i); }
                });
                ficha.addEventListener('dblclick', function () { editar(i); });
                fichas.appendChild(ficha);
            });
            volcar();
        };
        var cambio = function () { sucio = true; pintar(); };
        campo.cambio = cambio;
        // Soltar fichas de otro campo aquí (la caja o su etiqueta «Para», «CC», «CCO»).
        var zonas = [caja];
        var rotulo = document.querySelector('label[for="' + input.id + '"]');
        if (rotulo) { zonas.push(rotulo); }
        zonas.forEach(function (zona) {
            zona.addEventListener('dragover', function (e) {
                if (!arrastre || arrastre.origen === campo) { return; }
                e.preventDefault();
                e.dataTransfer.dropEffect = 'move';
                caja.classList.add('destinatarios--soltar');
            });
            zona.addEventListener('dragleave', function (e) {
                if (!zona.contains(e.relatedTarget)) { caja.classList.remove('destinatarios--soltar'); }
            });
            zona.addEventListener('drop', function (e) {
                if (!arrastre) { return; }
                e.preventDefault();
                var a = arrastre;
                terminarArrastre();
                mover(a.origen, campo, a.correos);
            });
        });
        var borrar = function (i) { campo.personas.splice(i, 1); cambio(); };
        var editar = function (i) {
            var p = campo.personas.splice(i, 1)[0];
            if (input.value.trim()) { agregarTexto(input.value); }
            input.value = formatear(p);
            cambio();
            input.focus();
            input.select();
        };
        var agregar = function (p) {
            if (!p.correo) { return; }
            var ya = campo.personas.some(function (q) { return q.correo === p.correo; });
            if (!ya) { campo.personas.push(p); }
        };
        var agregarTexto = function (texto) {
            trocear(texto).forEach(function (t) { agregar(leer(t)); });
        };
        var confirmar = function () {
            if (!input.value.trim()) { return false; }
            agregarTexto(input.value);
            input.value = '';
            cambio();
            return true;
        };
        campo.confirmar = confirmar;

        var cerrar = function () {
            lista.hidden = true; activa = -1;
            input.setAttribute('aria-expanded', 'false');
            input.removeAttribute('aria-activedescendant');
        };
        var elegir = function (o) {
            agregar({ nombre: o.nombre, correo: o.correo });
            input.value = '';
            cambio();
            cerrar();
            input.focus();
        };
        var buscar = function () {
            var q = input.value.trim();
            var url = form.dataset.contactos + '?q=' + encodeURIComponent(q) + '&excluir=' + encodeURIComponent(elegidos().join(','));
            ultimaConsulta = url;
            pedir(url).then(function (r) {
                if (url !== ultimaConsulta || document.activeElement !== input) { return; }
                opciones = r.resultados || [];
                lista.textContent = '';
                if (!opciones.length) { cerrar(); return; }
                if (!q) { lista.appendChild(crear('li', { role: 'presentation', 'class': 'sugerencias__titulo' }, 'Contactos recientes')); }
                opciones.forEach(function (o, i) {
                    var li = crear('li', { role: 'option', id: lista.id + '-' + i, 'aria-selected': 'false', 'class': 'sugerencia' });
                    li.appendChild(crear('span', { 'class': 'avatar avatar--' + (o.tipo || 'reciente'), 'aria-hidden': 'true' }, iniciales(o)));
                    var texto = crear('span', { 'class': 'sugerencia__texto' });
                    texto.appendChild(crear('strong', {}, o.nombre || o.correo));
                    texto.appendChild(crear('span', { 'class': 'mono' }, o.correo));
                    li.appendChild(texto);
                    if (o.detalle) { li.appendChild(crear('small', { 'class': 'sugerencia__detalle' }, o.detalle)); }
                    li.addEventListener('mousedown', function (e) { e.preventDefault(); elegir(o); });
                    lista.appendChild(li);
                });
                // El título no es una opción: los índices de `opciones` van tras él.
                if (!q) { lista.firstChild.id = lista.id + '-t'; }
                lista.hidden = false;
                input.setAttribute('aria-expanded', 'true');
                marcar(q ? 0 : -1);
            }).catch(cerrar);
        };
        var opcionLi = function (i) { return lista.querySelector('#' + lista.id + '-' + i); };
        var marcar = function (i) {
            activa = i;
            Array.prototype.forEach.call(lista.querySelectorAll('[role="option"]'), function (li) { li.setAttribute('aria-selected', 'false'); });
            var li = i >= 0 ? opcionLi(i) : null;
            if (li) {
                li.setAttribute('aria-selected', 'true');
                input.setAttribute('aria-activedescendant', li.id);
                li.scrollIntoView({ block: 'nearest' });
            } else { input.removeAttribute('aria-activedescendant'); }
        };
        var programar = function () { window.clearTimeout(espera); espera = window.setTimeout(buscar, 150); };

        input.addEventListener('input', function () {
            if (/[,;]/.test(input.value) && !/"[^"]*$/.test(input.value)) {
                var partes = trocear(input.value);
                var cola = /[,;]\s*$/.test(input.value) ? '' : partes.pop() || '';
                partes.forEach(function (t) { agregar(leer(t)); });
                input.value = cola;
                cambio();
            } else { volcar(); }
            programar();
        });
        input.addEventListener('focus', function () { caja.classList.add('destinatarios--foco'); if (!input.value.trim()) { programar(); } });
        input.addEventListener('paste', function (e) {
            var texto = (e.clipboardData || window.clipboardData).getData('text');
            if (trocear(texto).length > 1) { e.preventDefault(); agregarTexto(input.value + ',' + texto); input.value = ''; cambio(); cerrar(); }
        });
        input.addEventListener('keydown', function (e) {
            var abierta = !lista.hidden && opciones.length;
            if (e.key === 'ArrowDown' && abierta) { e.preventDefault(); marcar(Math.min(activa + 1, opciones.length - 1)); }
            else if (e.key === 'ArrowUp' && abierta) { e.preventDefault(); marcar(Math.max(activa - 1, 0)); }
            else if ((e.key === 'Enter' || e.key === 'Tab') && abierta && activa >= 0) { e.preventDefault(); elegir(opciones[activa]); }
            else if (e.key === 'Enter') { e.preventDefault(); if (confirmar()) { cerrar(); programar(); } }
            else if (e.key === 'Escape' && abierta) { e.preventDefault(); cerrar(); }
            else if ((e.key === 'Backspace' || e.key === 'ArrowLeft') && !input.value && fichas.lastChild) {
                e.preventDefault(); fichas.lastChild.focus();
            }
        });
        input.addEventListener('blur', function () {
            caja.classList.remove('destinatarios--foco');
            window.setTimeout(function () { cerrar(); }, 150);
            confirmar();
        });
        caja.addEventListener('mousedown', function (e) {
            if (e.target === caja || e.target === fichas) { e.preventDefault(); input.focus(); }
        });

        input.dataset.placeholder = input.getAttribute('placeholder') || '';
        agregarTexto(input.value);
        input.value = '';
        pintar();
    });
    form.addEventListener('submit', function () { campos.forEach(function (c) { c.confirmar(); }); }, true);

    // CC y CCO ocultos hasta pedirlos (o si ya traen direcciones), como en Outlook.
    document.querySelectorAll('[data-mostrar-campo]').forEach(function (boton) {
        var campo = boton.dataset.mostrarCampo;
        var partes = form.querySelectorAll('[data-fila-campo="' + campo + '"]');
        var oculto = form.querySelector('input[type="hidden"][name="' + campo + '"]');
        var mostrar = function (enfocar) {
            partes.forEach(function (el) { el.hidden = false; });
            boton.hidden = true;
            if (enfocar) { document.getElementById('r-' + campo).focus(); }
        };
        if (oculto) {
            filas[campo] = {
                oculto: oculto, mostrar: mostrar, auto: false,
                visible: function () { return boton.hidden; },
                ocultar: function () { partes.forEach(function (el) { el.hidden = true; }); boton.hidden = false; },
            };
        }
        if (oculto && oculto.value.trim()) { mostrar(false); }
        else { partes.forEach(function (el) { el.hidden = true; }); }
        boton.addEventListener('click', function () { mostrar(true); });
    });

    // Ctrl+Enter envía (como Outlook).
    form.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
            e.preventDefault();
            if (form.requestSubmit) { form.requestSubmit(); } else { form.submit(); }
        }
    });
})();
