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
  // Convocar: buscar en la lista y contar seleccionados.
  var buscar = document.querySelector('[data-filtrar-personas]');
  var lista = document.querySelector('[data-personas]');
  var contador = document.querySelector('[data-contar-convocados]');
  if (lista) {
    var contar = function () {
      if (contador) contador.textContent = lista.querySelectorAll('input:checked').length + ' seleccionados';
    };
    lista.addEventListener('change', contar);
    if (todos) todos.addEventListener('change', contar);
    contar();
    if (buscar) {
      buscar.addEventListener('input', function () {
        var q = buscar.value.trim().toLowerCase();
        lista.querySelectorAll('label').forEach(function (l) {
          l.hidden = q && l.textContent.toLowerCase().indexOf(q) === -1;
        });
      });
      buscar.addEventListener('keydown', function (e) { if (e.key === 'Enter') e.preventDefault(); });
    }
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
  // Un solo envío del examen (doble toque en el celular).
  document.querySelectorAll('form[data-un-envio]').forEach(function (f) {
    f.addEventListener('submit', function () {
      var b = f.querySelector('button[type=submit]');
      if (b) { setTimeout(function () { b.disabled = true; b.textContent = 'Enviando…'; }, 0); }
    });
  });
})();
