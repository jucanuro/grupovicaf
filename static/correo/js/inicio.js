/* Inicio por módulos (HU-LIMS-59): buscador de módulos (Ctrl+K), sin dependencias. */
(function () {
    var input = document.getElementById('im-buscar');
    var grid = document.getElementById('im-grid');
    if (!input || !grid) return;
    var vacio = document.getElementById('im-vacio');
    var tarjetas = Array.prototype.slice.call(grid.children);

    function normal(t) {
        return (t || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
    }
    function filtrar() {
        var q = normal(input.value.trim());
        var visibles = 0;
        tarjetas.forEach(function (t) {
            var ok = !q || normal(t.getAttribute('data-buscar')).indexOf(q) !== -1;
            t.hidden = !ok;
            t.classList.toggle('im__t--coincide', !!q && ok);
            if (ok) visibles++;
        });
        if (vacio) vacio.hidden = visibles !== 0;
    }
    input.addEventListener('input', filtrar);
    input.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') { input.value = ''; filtrar(); input.blur(); }
        if (e.key === 'Enter') {
            var primero = tarjetas.filter(function (t) { return !t.hidden; })[0];
            var enlace = primero && (primero.tagName === 'A' ? primero : primero.querySelector('.im__ir[href]'));
            if (enlace) window.open(enlace.href, '_blank', 'noopener');
        }
    });
    document.addEventListener('keydown', function (e) {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); input.focus(); input.select(); }
    });
})();
