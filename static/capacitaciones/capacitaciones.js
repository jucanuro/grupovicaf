// Capacitaciones VICAF: comportamiento mínimo (la CSP no admite scripts en línea).
(function () {
  'use strict';
  // Confirmación antes de una acción que cambia algo importante.
  document.addEventListener('submit', function (e) {
    var f = e.target;
    var texto = f.getAttribute('data-confirmar');
    if (texto && !window.confirm(texto)) e.preventDefault();
  });
  // «Convocar a todos los activos» marca o desmarca la lista.
  var todos = document.querySelector('input[name=todos]');
  if (todos) {
    todos.addEventListener('change', function () {
      document.querySelectorAll('input[name=convocados]').forEach(function (c) { c.checked = todos.checked; });
    });
  }
  // Convocar con etiquetas y autocompletado. Las casillas del formulario siguen siendo la fuente de verdad
  // (lo que se envía); sin JavaScript se ve la lista de casillas de siempre.
  var tags = document.querySelector('[data-tags]');
  if (tags) {
    var checks = Array.prototype.slice.call(document.querySelectorAll('input[name=convocados], input[name=del_lims]'));
    var lista = tags.querySelector('[data-tags-lista]');
    var entrada = tags.querySelector('[data-tags-input]');
    var sug = tags.querySelector('[data-tags-sug]');
    var aviso = tags.querySelector('[data-tags-aviso]');
    var contador = document.querySelector('[data-contar-convocados]');
    var sinJs = document.querySelector('[data-sin-js]');
    var activo = -1;
    var norm = function (t) { return (t || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, ''); };
    var desconocidos = [];
    tags.hidden = false;
    if (sinJs) sinJs.hidden = true;
    var chip = function (texto, sub, clase, alQuitar) {
      var s = document.createElement('span');
      s.className = 'tag' + (clase ? ' ' + clase : '');
      s.title = sub || '';
      s.appendChild(document.createTextNode(texto));
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'tag__x'; b.setAttribute('aria-label', 'Quitar ' + texto); b.textContent = '×';
      b.addEventListener('click', function () { alQuitar(); pintar(); entrada.focus(); });
      s.appendChild(b);
      return s;
    };
    var pintar = function () {
      lista.innerHTML = '';
      var n = 0;
      checks.forEach(function (c) {
        if (!c.checked) return;
        n++;
        var lims = c.dataset.lims === '1';
        lista.appendChild(chip(c.dataset.nombre, lims ? c.dataset.correo + ' · del LIMS: se agrega al personal de capacitaciones' : c.dataset.correo,
          lims ? 'tag--nuevo' : '', function () { c.checked = false; if (todos) todos.checked = false; }));
      });
      desconocidos.forEach(function (correo, i) {
        lista.appendChild(chip(correo, 'No está en el personal', 'tag--error', function () { desconocidos.splice(i, 1); }));
      });
      if (contador) contador.textContent = n === 1 ? '1 convocado' : n + ' convocados';
      aviso.hidden = !desconocidos.length;
      aviso.textContent = desconocidos.length ? 'Los correos en rojo no están en el personal: no se convocarán. ' +
        'Dalos de alta primero en Personal.' : '';
    };
    var cerrar = function () { sug.hidden = true; sug.innerHTML = ''; activo = -1; entrada.setAttribute('aria-expanded', 'false'); };
    var elegir = function (c) { c.checked = true; entrada.value = ''; cerrar(); pintar(); entrada.focus(); };
    var buscarSug = function () {
      var q = norm(entrada.value.trim());
      sug.innerHTML = ''; activo = -1;
      if (!q) { cerrar(); return; }
      var hallados = checks.filter(function (c) {
        return !c.checked && norm(c.dataset.nombre + ' ' + c.dataset.correo + ' ' + c.dataset.cargo).indexOf(q) !== -1;
      }).slice(0, 8);
      if (!hallados.length) {
        var li = document.createElement('li'); li.className = 'tags__vacio'; li.textContent = 'Sin coincidencias en el personal activo';
        sug.appendChild(li);
      }
      hallados.forEach(function (c, i) {
        var li = document.createElement('li');
        li.setAttribute('role', 'option'); li.id = 'tags-op-' + i;
        var b = document.createElement('b'); b.textContent = c.dataset.nombre;
        var sm = document.createElement('small'); sm.textContent = (c.dataset.cargo ? c.dataset.cargo + ' · ' : '') + c.dataset.correo +
          (c.dataset.lims === '1' ? ' · del LIMS (se agrega al personal)' : '');
        li.appendChild(b); li.appendChild(sm);
        li.addEventListener('mousedown', function (e) { e.preventDefault(); elegir(c); });
        li._check = c;
        sug.appendChild(li);
      });
      sug.hidden = false; entrada.setAttribute('aria-expanded', 'true');
    };
    var marcar = function (i) {
      var ops = sug.querySelectorAll('li[role=option]');
      if (!ops.length) return;
      activo = (i + ops.length) % ops.length;
      ops.forEach(function (o, k) { o.classList.toggle('on', k === activo); });
      entrada.setAttribute('aria-activedescendant', ops[activo].id);
    };
    var agregarCorreos = function (texto) {
      texto.split(/[\s,;]+/).forEach(function (t) {
        t = t.trim().toLowerCase();
        if (!t) return;
        var c = checks.find(function (x) { return x.dataset.correo.toLowerCase() === t; });
        if (c) c.checked = true;
        else if (t.indexOf('@') !== -1 && desconocidos.indexOf(t) === -1) desconocidos.push(t);
      });
      entrada.value = ''; cerrar(); pintar();
    };
    entrada.addEventListener('input', buscarSug);
    entrada.addEventListener('paste', function (e) {
      var t = (e.clipboardData || window.clipboardData).getData('text');
      if (/[@].*[\s,;]|[\s,;].*[@]/.test(t) || /^\S+@\S+$/.test(t.trim())) { e.preventDefault(); agregarCorreos(t); }
    });
    entrada.addEventListener('keydown', function (e) {
      var ops = sug.querySelectorAll('li[role=option]');
      if (e.key === 'ArrowDown') { e.preventDefault(); marcar(activo + 1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); marcar(activo - 1); }
      else if (e.key === 'Enter' || e.key === ',' || e.key === 'Tab') {
        if (activo >= 0 && ops[activo]) { e.preventDefault(); elegir(ops[activo]._check); }
        else if (entrada.value.indexOf('@') !== -1) { e.preventDefault(); agregarCorreos(entrada.value); }
        else if (ops.length === 1 && e.key === 'Enter') { e.preventDefault(); elegir(ops[0]._check); }
        else if (e.key === 'Enter') e.preventDefault();
      } else if (e.key === 'Escape') cerrar();
      else if (e.key === 'Backspace' && !entrada.value) {
        if (desconocidos.length) desconocidos.pop();
        else { var marcados = checks.filter(function (c) { return c.checked; }); if (marcados.length) marcados[marcados.length - 1].checked = false; }
        pintar();
      }
    });
    entrada.addEventListener('blur', function () { setTimeout(cerrar, 120); });
    tags.querySelector('[data-tags-caja]').addEventListener('click', function () { entrada.focus(); });
    if (todos) todos.addEventListener('change', pintar);
    pintar();
  }
  // Configuración: el peso de conocimiento es el resto.
  var conoc = document.querySelector('[data-conocimiento]');
  var pesoR = document.getElementById('id_peso_reaccion');
  if (conoc && pesoR) {
    pesoR.addEventListener('input', function () {
      var n = parseInt(pesoR.value, 10);
      conoc.value = isNaN(n) ? '' : String(100 - n);
    });
  }
  // Filtros plegados en el celular (salvo que haya alguno puesto).
  if (window.matchMedia && window.matchMedia('(max-width: 700px)').matches) {
    document.querySelectorAll('details[data-filtros]').forEach(function (d) {
      if (d.querySelector('summary').textContent.indexOf('activos') === -1) d.open = false;
    });
  }
  // Alta de personal: al elegir a alguien del LIMS se llenan nombre y correo con su ficha (siguen editables los demás).
  var ficha = document.querySelector('select[data-ficha-lims]');
  if (ficha) {
    var nombreF = document.getElementById('id_nombre');
    var correoF = document.getElementById('id_correo');
    var aplicarFicha = function (cambio) {
      var op = ficha.options[ficha.selectedIndex];
      var elegido = op && op.value;
      if (nombreF) {
        nombreF.readOnly = !!elegido;
        nombreF.title = elegido ? 'Se toma de su ficha del LIMS' : '';
        if (elegido) nombreF.value = op.dataset.nombre || '';
        else if (cambio) nombreF.value = '';
      }
      if (correoF && cambio) correoF.value = elegido ? (op.dataset.correo || '') : '';
    };
    ficha.addEventListener('change', function () { aplicarFicha(true); });
    aplicarFicha(false);
  }
  // Imprimir / Guardar PDF (FOR-008).
  document.querySelectorAll('[data-imprimir]').forEach(function (b) {
    b.addEventListener('click', function () { window.print(); });
  });
  // Seguimiento de una capacitación: filtros rápidos y búsqueda (piloto `trackRows`).
  var tabla = document.querySelector('[data-seguimiento]');
  if (tabla) {
    var grupo = 'todos';
    var buscarP = document.querySelector('[data-buscar-persona]');
    var selGrupo = document.querySelector('[data-grupo-select]');
    var sinCoinc = document.querySelector('[data-sin-coincidencias]');
    var filtrar = function () {
      var q = buscarP ? buscarP.value.trim().toLowerCase() : '';
      var n = 0;
      tabla.querySelectorAll('tbody tr').forEach(function (tr) {
        var ok = (' ' + tr.getAttribute('data-grupos') + ' ').indexOf(' ' + grupo + ' ') !== -1 &&
          (!q || (tr.getAttribute('data-texto') || '').indexOf(q) !== -1);
        tr.hidden = !ok;
        if (ok) n++;
      });
      if (sinCoinc) sinCoinc.hidden = n > 0;
      document.querySelectorAll('[data-grupo]').forEach(function (b) {
        b.classList.toggle('on', b.getAttribute('data-grupo') === grupo);
      });
      if (selGrupo) selGrupo.value = grupo;
    };
    document.querySelectorAll('[data-grupo]').forEach(function (b) {
      b.addEventListener('click', function () { grupo = b.getAttribute('data-grupo'); filtrar(); });
    });
    if (selGrupo) selGrupo.addEventListener('change', function () { grupo = selGrupo.value; filtrar(); });
    if (buscarP) buscarP.addEventListener('input', filtrar);
  }
  // «Todos» en los asistentes de la ejecución (como el piloto).
  document.querySelectorAll('input[data-marcar-todos]').forEach(function (t) {
    t.addEventListener('change', function () {
      document.querySelectorAll('input[name="' + t.getAttribute('data-marcar-todos') + '"]').forEach(function (c) {
        c.checked = t.checked;
      });
    });
  });
  // Editor de examen: muestra los campos del tipo elegido.
  document.querySelectorAll('.editor .pregunta').forEach(function (p) {
    var sel = p.querySelector('select[data-tipo]');
    if (!sel) return;
    var aplicar = function () { p.setAttribute('data-tipo', sel.value); };
    sel.addEventListener('change', aplicar);
    aplicar();
  });
  // Diálogos (cancelar, ampliar plazo).
  document.querySelectorAll('[data-abrir]').forEach(function (b) {
    b.addEventListener('click', function () {
      var d = document.getElementById(b.getAttribute('data-abrir'));
      if (d && d.showModal) d.showModal();
    });
  });
  document.querySelectorAll('[data-cerrar]').forEach(function (b) {
    b.addEventListener('click', function () { var d = b.closest('dialog'); if (d) d.close(); });
  });
  // Ampliar plazo: lleva la convocatoria elegida al formulario del diálogo.
  document.querySelectorAll('[data-ampliar]').forEach(function (b) {
    b.addEventListener('click', function () {
      var d = document.getElementById('dlg-ampliar');
      var f = d && d.querySelector('form');
      if (!f) return;
      f.action = b.getAttribute('data-ampliar');
      var n = d.querySelector('[data-nombre]');
      if (n) n.textContent = b.getAttribute('data-persona') || '';
      d.showModal();
    });
  });
  // Fotos de la sesión como etiquetas: cada selección se suma a las anteriores y cada foto se quita con ×.
  // El <input type=file multiple> sigue siendo lo que se envía (se rearma con DataTransfer).
  document.querySelectorAll('[data-fotos-caja]').forEach(function (caja) {
    var input = caja.querySelector('input[type=file][data-fotos]');
    var lista = caja.querySelector('[data-fotos-lista]');
    var boton = caja.querySelector('[data-fotos-boton]');
    var contador = caja.querySelector('[data-fotos-contador]');
    var enviar = caja.closest('form') && caja.closest('form').querySelector('[data-fotos-enviar]');
    if (!input || typeof DataTransfer === 'undefined') return;
    try { new DataTransfer(); } catch (e) { return; }
    var elegidas = [];
    var urls = [];
    input.classList.add('oculto');
    boton.hidden = false;
    if (enviar) enviar.hidden = true;  // aparece al elegir fotos
    var peso = function (n) { return n < 1048576 ? Math.max(1, Math.round(n / 1024)) + ' KB' : (n / 1048576).toFixed(1) + ' MB'; };
    var sincronizar = function () {
      var dt = new DataTransfer();
      elegidas.forEach(function (f) { dt.items.add(f); });
      input.files = dt.files;
    };
    var pintar = function () {
      urls.forEach(function (u) { URL.revokeObjectURL(u); });
      urls = [];
      lista.innerHTML = '';
      elegidas.forEach(function (f, i) {
        var t = document.createElement('span');
        t.className = 'foto-tag';
        var img = document.createElement('img');
        var u = URL.createObjectURL(f); urls.push(u);
        img.src = u; img.alt = '';
        t.appendChild(img);
        var txt = document.createElement('span');
        txt.textContent = f.name;
        txt.title = f.name;
        var sm = document.createElement('small'); sm.textContent = peso(f.size);
        txt.appendChild(sm);
        t.appendChild(txt);
        var x = document.createElement('button');
        x.type = 'button'; x.className = 'tag__x'; x.textContent = '×';
        x.setAttribute('aria-label', 'Quitar ' + f.name);
        x.addEventListener('click', function () { elegidas.splice(i, 1); sincronizar(); pintar(); boton.focus(); });
        t.appendChild(x);
        lista.appendChild(t);
      });
      var n = elegidas.length;
      contador.textContent = n ? (n === 1 ? '1 foto elegida' : n + ' fotos elegidas') : '';
      if (enviar) enviar.hidden = !n;
    };
    input.addEventListener('change', function () {
      Array.prototype.forEach.call(input.files, function (f) {
        var repetida = elegidas.some(function (g) { return g.name === f.name && g.size === f.size && g.lastModified === f.lastModified; });
        if (!repetida) elegidas.push(f);
      });
      sincronizar();
      pintar();
    });
  });
  // Un solo envío del examen (doble toque en el celular).
  document.querySelectorAll('form[data-un-envio]').forEach(function (f) {
    f.addEventListener('submit', function () {
      var b = f.querySelector('button[type=submit]');
      if (b) { setTimeout(function () { b.disabled = true; b.textContent = 'Enviando…'; }, 0); }
    });
  });
  // «Eliminar» desde el plan abre el diálogo de la ficha (pide motivo).
  if (location.hash === '#eliminar') {
    var dlgE = document.getElementById('dlg-eliminar');
    if (dlgE && dlgE.showModal) dlgE.showModal();
  }
})();
