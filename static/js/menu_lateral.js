// Menú lateral del LIMS (templates/menu_lateral.html): barra azul de íconos con submenús flotantes
// (data-plegado="1", por defecto) o desplegada con etiquetas (data-plegado="0"); abrir/cerrar cada
// grupo en modo desplegado, buscar módulo y marcar la página actual. Lo elegido se recuerda en el navegador.
(function () {
    'use strict';

    var menu = document.getElementById('menu-lateral');
    if (!menu) return;

    var CLAVE_PLEGADO = 'vicaf.menu.rail';
    var CLAVE_GRUPOS = 'vicaf.menu.grupos_cerrados';

    function leer(clave) { try { return window.localStorage.getItem(clave); } catch (e) { return null; } }
    function guardar(clave, valor) { try { window.localStorage.setItem(clave, valor); } catch (e) { /* sin almacenamiento */ } }

    // --- Barra de íconos / menú desplegado -------------------------------
    var boton = document.getElementById('menu-lateral-plegar');

    function plegar(plegado, persistir) {
        menu.setAttribute('data-plegado', plegado ? '1' : '0');
        if (boton) {
            boton.setAttribute('aria-expanded', plegado ? 'false' : 'true');
            boton.setAttribute('title', plegado ? 'Desplegar menú' : 'Plegar menú');
        }
        // Lucide cambia <i> por <svg>: se buscan de nuevo cada vez.
        var abierto = boton && boton.querySelector('[data-icono-abierto]');
        var cerrado = boton && boton.querySelector('[data-icono-plegado]');
        if (abierto) abierto.classList.toggle('hidden', plegado);
        if (cerrado) cerrado.classList.toggle('hidden', !plegado);
        if (persistir) guardar(CLAVE_PLEGADO, plegado ? '1' : '0');
    }

    plegar(leer(CLAVE_PLEGADO) !== '0', false);
    if (boton) {
        boton.addEventListener('click', function () {
            plegar(menu.getAttribute('data-plegado') !== '1', true);
        });
    }
    function compacto() { return menu.getAttribute('data-plegado') === '1'; }

    // --- Grupos ----------------------------------------------------------
    var cerrados = (leer(CLAVE_GRUPOS) || '').split(',').filter(Boolean);
    var grupos = menu.querySelectorAll('[data-menu-grupo]');

    // Submenú flotante: se coloca a la altura del ícono, sin salirse de la pantalla.
    function colocar(grupo) {
        if (!compacto()) return;
        var titulo = grupo.querySelector('.menu-lateral__titulo');
        var items = grupo.querySelector('.menu-lateral__items');
        if (!titulo || !items) return;
        var r = titulo.getBoundingClientRect();
        var alto = items.querySelectorAll('[data-menu-item]').length * 42 + 48;
        var top = Math.max(8, Math.min(r.top, window.innerHeight - alto - 8));
        items.style.setProperty('--fly-top', top + 'px');
        items.style.setProperty('top', top + 'px');
    }
    function cerrarFlotantes(salvo) {
        grupos.forEach(function (g) { if (g !== salvo) g.removeAttribute('data-abierto'); });
    }

    grupos.forEach(function (grupo) {
        var nombre = grupo.getAttribute('data-menu-grupo');
        var titulo = grupo.querySelector('.menu-lateral__titulo');
        function poner(cerrado) {
            grupo.setAttribute('data-cerrado', cerrado ? '1' : '0');
            if (titulo) titulo.setAttribute('aria-expanded', cerrado ? 'false' : 'true');
        }
        poner(cerrados.indexOf(nombre) !== -1);
        grupo.addEventListener('mouseenter', function () { colocar(grupo); });
        grupo.addEventListener('focusin', function () { colocar(grupo); });
        if (titulo) {
            titulo.addEventListener('click', function () {
                if (compacto()) {
                    // Táctil o teclado: el submenú queda abierto hasta tocar fuera.
                    var abrir = grupo.getAttribute('data-abierto') !== '1';
                    cerrarFlotantes(grupo);
                    if (abrir) { colocar(grupo); grupo.setAttribute('data-abierto', '1'); } else { grupo.removeAttribute('data-abierto'); }
                    return;
                }
                var cerrar = grupo.getAttribute('data-cerrado') !== '1';
                poner(cerrar);
                cerrados = cerrados.filter(function (n) { return n !== nombre; });
                if (cerrar) cerrados.push(nombre);
                guardar(CLAVE_GRUPOS, cerrados.join(','));
            });
        }
    });
    document.addEventListener('click', function (e) { if (!menu.contains(e.target)) cerrarFlotantes(null); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') cerrarFlotantes(null); });

    // --- Página actual: el enlace con el prefijo más largo --------------
    var ruta = window.location.pathname;
    var mejor = null;
    var largo = 0;
    menu.querySelectorAll('[data-menu-item]').forEach(function (a) {
        var p = a.getAttribute('href');
        if (p && ruta.indexOf(p) === 0 && p.length > largo) { mejor = a; largo = p.length; }
    });
    if (mejor) {
        mejor.setAttribute('aria-current', 'page');
        var grupoActual = mejor.closest('[data-menu-grupo]');
        if (grupoActual) {
            grupoActual.setAttribute('data-cerrado', '0');
            grupoActual.setAttribute('data-activo', '1');
        }
    }

    // --- Buscar módulo (menú desplegado) ---------------------------------
    var buscar = document.getElementById('menu-lateral-buscar');
    var vacio = document.getElementById('menu-lateral-vacio');
    function normal(t) { return (t || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, ''); }
    if (buscar) {
        buscar.addEventListener('input', function () {
            var q = normal(buscar.value.trim());
            var visibles = 0;
            grupos.forEach(function (grupo) {
                var enGrupo = 0;
                grupo.querySelectorAll('[data-menu-item]').forEach(function (a) {
                    var ok = !q || normal(a.getAttribute('data-search')).indexOf(q) !== -1;
                    a.hidden = !ok;
                    if (ok) enGrupo += 1;
                });
                grupo.hidden = enGrupo === 0;
                if (q && enGrupo) grupo.setAttribute('data-cerrado', '0');
                visibles += enGrupo;
            });
            if (vacio) vacio.classList.toggle('hidden', visibles > 0);
        });
        buscar.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') {
                var primero = menu.querySelector('[data-menu-item]:not([hidden])');
                if (primero) window.location.href = primero.getAttribute('href');
            }
        });
    }
})();
