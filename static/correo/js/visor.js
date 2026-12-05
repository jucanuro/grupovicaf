(function () {
    'use strict';
    // «Cerrar»: la pestaña se abrió desde el correo; si el navegador no deja cerrarla, vuelve atrás.
    document.querySelectorAll('[data-cerrar]').forEach(function (boton) {
        boton.addEventListener('click', function () {
            window.close();
            setTimeout(function () { if (!window.closed) { history.length > 1 ? history.back() : null; } }, 150);
        });
    });
})();
