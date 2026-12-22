// Detectores de las fotos del ensayo de compresión (static/js/detector_ensayo.js).
// Imágenes sintéticas con las referencias del equipo: cinta blanca, placas rojas, marco azul del visor y dígitos rojos.
// Ejecutar con: node --test 'tests/js/*.test.js'
const test = require('node:test');
const assert = require('node:assert/strict');

global.window = global.window || {};
require('../../static/js/detector_ensayo.js');
const D = window.DetectorEnsayo._interno;

function lienzo(w, h, fondo) {
    const a = new Uint8Array(w * h * 3);
    for (let i = 0; i < w * h; i++) { a[3 * i] = fondo[0]; a[3 * i + 1] = fondo[1]; a[3 * i + 2] = fondo[2]; }
    return a;
}
function rect(a, w, l, t, r, b, c) {
    for (let y = t; y < b; y++) for (let x = l; x < r; x++) {
        const k = 3 * (y * w + x); a[k] = c[0]; a[k + 1] = c[1]; a[k + 2] = c[2];
    }
}
const ROJO = [190, 40, 35];

function fotoProbeta() {
    const w = 600, h = 1000, a = lienzo(w, h, [70, 70, 75]);
    rect(a, w, 0, 120, w, 160, [235, 235, 235]);   // cinta blanca
    rect(a, w, 60, 160, 540, 200, ROJO);           // placa superior
    rect(a, w, 200, 200, 400, 700, [160, 160, 155]); // probeta
    rect(a, w, 60, 700, 540, 750, ROJO);           // placa inferior
    return { a, w, h };
}
function fotoVisor() {
    const w = 1000, h = 600, a = lienzo(w, h, [200, 200, 200]);
    [120, 290].forEach(function (t) {
        rect(a, w, 300, t, 700, t + 120, [30, 60, 170]);
        rect(a, w, 315, t + 15, 685, t + 105, [20, 20, 20]);
    });
    for (let i = 0; i < 5; i++) rect(a, w, 340 + i * 68, 150, 385 + i * 68, 215, [240, 40, 30]);
    return { a, w, h };
}

test('la probeta queda entre las dos placas rojas', () => {
    const f = fotoProbeta();
    const c = D.placas(f.a, f.w, f.h);
    assert.ok(c, 'encuentra las placas');
    assert.ok(c.t >= 160 && c.t <= 200, 'arriba en la placa superior: ' + c.t);
    assert.equal(c.b, 700, 'abajo en la cara de la placa inferior');
    assert.ok(c.l <= 200 && c.r >= 400, 'contiene la probeta');
});

test('el visor superior se reconoce por su marco azul y los dígitos encendidos', () => {
    const f = fotoVisor();
    const c = D.visorMarco(f.a, f.w, f.h);
    assert.ok(c, 'encuentra el visor');
    assert.ok(c.t < 150 && c.b > 215 && c.b < 290, 'solo el visor superior');
    assert.ok(c.l < 340 && c.r > 680, 'con todos los dígitos');
});

test('no confunde la probeta con el visor ni al revés', () => {
    const p = fotoProbeta(), v = fotoVisor();
    assert.equal(D.visorMarco(p.a, p.w, p.h), null);
    assert.equal(D.visorEncendido(p.a, p.w, p.h), null);
    assert.equal(D.placas(v.a, v.w, v.h), null);
});

test('una foto sin referencias no da recorte', () => {
    const w = 400, h = 300, a = lienzo(w, h, [120, 130, 140]);
    assert.equal(D.placas(a, w, h), null);
    assert.equal(D.tomaCercana(a, w, h), null);
    assert.equal(D.pizarra(a, w, h), null);
    assert.equal(D.visorEncendido(a, w, h), null);
    assert.equal(D.visorMarco(a, w, h), null);
});
