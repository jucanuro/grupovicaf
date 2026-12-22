/* Fin de una ventana flotante (enviado o descartado): avisa a la bandeja para
   que cierre la ventana. Si se abrió sola (sin bandeja detrás), vuelve a la bandeja. */
(function () {
    'use strict';
    var el = document.querySelector('[data-flotante-listo]');
    if (!el) { return; }
    if (window.parent !== window) {
        window.parent.postMessage({
            tipo: 'vicaf-redactar', evento: 'listo', pk: el.dataset.pk,
            accion: el.dataset.accion, texto: el.dataset.texto,
            // «Deshacer» del envío (HU-LIMS-62): la bandeja lo muestra en su aviso.
            deshacer: el.dataset.deshacer || '', segundos: Number(el.dataset.segundos || 0), csrf: el.dataset.csrf || ''
        }, window.location.origin);
    } else {
        window.location.replace(el.dataset.volver);
    }
}());
