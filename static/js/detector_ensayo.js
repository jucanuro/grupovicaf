/* Detectores de las fotos del ensayo de compresión (equipo de VICAF).
 *
 * Adaptado del programa de escritorio «REC FOTOS VICAF» (RecorteLab,
 * Detector.vb) que usa el laboratorio para recortar en lote. Aquí corre en el
 * navegador, al tomar o elegir cada foto, sin librerías ni internet. Reconoce
 * las referencias fijas de la prensa del laboratorio:
 *
 *   probeta  placas rojas de la prensa (con tolerancia a una ligera
 *            inclinación); en tomas cercanas, la placa superior bajo la cinta
 *            blanca. Fotos «antes», «durante» y «después».
 *   pizarra  superficie clara de la pizarra y la placa roja bajo la cinta
 *            blanca. Fotos «antes/después con pizarra».
 *   visor    los dígitos rojos encendidos del visor superior y su marco azul.
 *            Foto «carga en el display».
 *
 * Cada detector devuelve la caja del contenido (sin girar la foto) o null si
 * no encuentra sus referencias; el marco con la proporción del recuadro lo
 * arma CentradoFoto. Los umbrales son los del programa original: si cambia el
 * equipo, la iluminación o la pizarra, hay que recalibrarlos con fotos reales.
 *
 * clasificar(): si la foto no es de la clase esperada (probeta ↔ visor), dice
 * cuál parece ser, para avisar que quizá va en otro recuadro.
 */
(function (global) {
    'use strict';

    var LIMITE = 1000;          // lado mayor del análisis, como el original
    var LIMITE_VISOR = 640;     // segundo intento para el visor

    var round = Math.round, max = Math.max, min = Math.min, abs = Math.abs, floor = Math.floor;

    // ---- Cajas (izquierda, arriba, derecha, abajo; derecha/abajo exclusivos) ----
    function caja(l, t, r, b) { return { l: l, t: t, r: r, b: b }; }
    function ancho(c) { return c.r - c.l; }
    function alto(c) { return c.b - c.t; }
    function inflar(c, p) { return caja(c.l - p, c.t - p, c.r + p, c.b + p); }
    function recortarA(c, w, h) {
        var r = caja(max(0, c.l), max(0, c.t), min(w, c.r), min(h, c.b));
        return (r.r <= r.l || r.b <= r.t) ? null : r;
    }

    function ordenar(lista) { return lista.sort(function (a, b) { return a - b; }); }

    // ---- Probeta: dos placas rojas de la prensa ----
    function placas(rgb, w, h) {
        var n = w * h, i, x, y;
        var mascara = new Uint8Array(n);
        for (i = 0; i < n; i++) {
            var r = rgb[i * 3], g = rgb[i * 3 + 1], b = rgb[i * 3 + 2];
            mascara[i] = (r > 34 && r - g > 18 && r - b > 15 && g - b < 34 && r > g * 1.19 &&
                (g - b < 16 || g - b < (r - g) * 0.68)) ? 1 : 0;
        }
        // Una guarda vertical ocupa muchas más filas que una placa horizontal:
        // se quitan solo las corridas persistentes.
        var ventana = max(5, round(h * 0.17));
        var sumas = new Int32Array(h + 1);
        for (x = 0; x < w; x++) {
            for (y = 0; y < h; y++) sumas[y + 1] = sumas[y] + mascara[y * w + x];
            for (y = 0; y < h; y++) {
                if (!mascara[y * w + x]) continue;
                var a0 = max(0, y - ventana), a1 = min(h, y + ventana + 1);
                if (sumas[y] - sumas[a0] > ventana * 0.66 || sumas[a1] - sumas[y + 1] > ventana * 0.66) mascara[y * w + x] = 0;
            }
        }
        var x0 = 0, x1 = w, baseY = 0;
        for (var paso = 0; paso < 2; paso++) {
            var inferior = paso === 0;
            var mid = floor((x0 + x1) / 2), span = x1 - x0;
            var mejor = 0, mejorY = -1, mejorPend = 0;
            var stride = max(1, floor(w / 240));
            var desv = new Int32Array(w);
            var filaIni = inferior ? round(h * 0.58) : 0;
            var filaFin = inferior ? h - 1 : min(round(h * 0.62), baseY - round(span * 0.43));
            for (var a = -8; a <= 8; a++) {
                var pend = a * 0.02;
                for (x = x0; x < x1; x++) desv[x] = round((x - mid) * pend);
                for (y = filaIni; y <= filaFin; y++) {
                    var hits = 0, dentro = 0, cinta = 0;
                    for (x = x0; x < x1; x += stride) {
                        var yy = y + desv[x];
                        if (yy < 0 || yy >= h || !mascara[yy * w + x]) continue;
                        hits++;
                        if (abs(x - mid) < span * 0.16) dentro++;
                        if (!inferior) {
                            var arriba = yy - max(2, round(span * 0.045));
                            if (arriba >= 0) {
                                var k = 3 * (arriba * w + x);
                                if (rgb[k + 1] > 100 && abs(rgb[k] - rgb[k + 1]) < 42) cinta++;
                            }
                        }
                    }
                    if (hits * stride < span * (inferior ? 0.26 : 0.40) || dentro * stride < span * 0.135) continue;
                    var puntaje = (hits + 0.68 * cinta) * stride / span - abs(pend) * 0.28;
                    if (puntaje > mejor) { mejor = puntaje; mejorY = y; mejorPend = pend; }
                }
            }
            if (mejorY < 0) return null;
            var radio = max(2, round(span * (inferior ? 0.075 : 0.044)));
            var bordes = [];
            var iniCorrida = -1, previo = -1, mayor = 0, lo = 0, hi = 0;
            for (x = x0; x < x1; x++) {
                var yc = mejorY + round((x - mid) * mejorPend);
                var cuenta = 0, borde = -1;
                for (y = max(0, yc - radio); y <= min(h - 1, yc + radio); y++) {
                    if (mascara[y * w + x]) {
                        cuenta++;
                        if (inferior && borde < 0) borde = y;
                        if (!inferior) borde = y + 1;
                    }
                }
                if (cuenta < max(1, round(radio * (inferior ? 0.32 : 0.18)))) continue;
                if (abs(x - mid) < span * 0.245) bordes.push(borde);
                if (iniCorrida < 0 || x - previo > max(3, span * 0.046)) iniCorrida = x;
                previo = x;
                if (x - iniCorrida + 1 > mayor && x >= mid - span * 0.08 && iniCorrida <= mid + span * 0.08) {
                    mayor = x - iniCorrida + 1; lo = iniCorrida; hi = x + 1;
                }
            }
            if (mayor < span * 0.26 || bordes.length < span * 0.12) return null;
            ordenar(bordes);
            if (inferior) {
                x0 = max(0, lo - max(1, round(mayor * 0.01)));
                x1 = min(w, hi + max(1, round(mayor * 0.01)));
                baseY = bordes[floor(bordes.length / 4)];
            } else {
                var arribaY = bordes[floor(bordes.length * 3 / 4)];
                if (baseY - arribaY < span * 0.35) return null;
                return caja(x0, arribaY, x1, baseY);
            }
        }
        return null;
    }

    // Toma cercana: la placa superior a todo el ancho y la inferior fuera de la foto.
    function tomaCercana(rgb, w, h) {
        var finales = [], cinta = 0;
        for (var x = 0; x < w; x++) {
            var borde = -1, blancos = 0, hits = 0;
            for (var y = 0; y <= round(h * 0.27); y++) {
                var k = 3 * (y * w + x), r = rgb[k], g = rgb[k + 1], b = rgb[k + 2];
                if (r > 70 && r - g > 28 && r - b > 20 && g - b < 40) {
                    hits++; borde = y + 1;
                } else if (borde < 0 && g > 115 && abs(g - r) < 40 && abs(g - b) < 42) {
                    blancos++;
                } else if (borde >= 0 && y - borde > h * 0.009) {
                    break;
                }
            }
            if (hits >= h * 0.009 && hits < h * 0.10 && borde > 0) {
                finales.push(borde);
                if (blancos >= h * 0.008) cinta++;
            }
        }
        if (finales.length < w * 0.71 || cinta < w * 0.43) return null;
        ordenar(finales);
        var n = finales.length;
        if (finales[floor(n * 3 / 4)] - finales[floor(n / 4)] > 0.09 * h) return null;
        return caja(0, finales[floor(n / 2)], w, h);
    }

    // ---- Pizarra: superficie clara + placa roja bajo la cinta blanca ----
    function pizarra(rgb, w, h) {
        var d = max(2, round(w * 0.008));
        var izq = -1, der = -1, x, y, k;
        for (var signo = -1; signo <= 1; signo += 2) {
            var puntaje = 0.25;
            for (var off = round(w * 0.22); off <= floor(w / 2) - d - 1; off++) {
                x = floor(w / 2) + off * signo;
                var votos = 0, filas = 0;
                for (y = round(h * 0.71); y <= round(h * 0.9); y++) {
                    k = 3 * (y * w + x - d * signo);
                    var j = 3 * (y * w + x + d * signo);
                    var g = rgb[k + 1];
                    if (g >= 65 && abs(g - rgb[k]) < 42 && abs(g - rgb[k + 2]) < 46 && g - rgb[j + 1] >= 12) votos++;
                    filas++;
                }
                if (votos / filas > puntaje) {
                    puntaje = votos / filas;
                    if (signo === -1) izq = x; else der = x;
                }
            }
        }
        var bw = der - izq;
        if (izq < 0 || der < 0 || bw < w * 0.55) return null;
        var mid = floor((izq + der) / 2), mitad = round(bw * 0.26);
        var abajo = -1, fuerte = 0.22;
        for (y = round(h * 0.83); y <= h - d - 1; y++) {
            var hits = 0;
            for (x = izq + floor(bw / 8); x <= der - floor(bw / 8); x++) {
                k = 3 * ((y - d) * w + x) + 1;
                if (rgb[k] > 62 && rgb[k] - rgb[k + 6 * d * w] > 28) hits++;
            }
            var merito = hits / bw + 0.5 * (y / h - 0.9);
            if (merito > fuerte) { fuerte = merito; abajo = y + d; }
        }
        if (abajo < 0) return null;
        var arriba = -1, mejor = 0.34;
        var subida = max(3, round(bw * 0.04));
        for (var pend = -7; pend <= 7; pend++) {
            for (y = max(subida + floor(mitad / 5), round(h * 0.12)); y <= min(round(h * 0.49), abajo - round(bw * 0.93)); y++) {
                var hitsP = 0, n = 0;
                for (x = -mitad; x <= mitad; x += max(1, floor(bw / 120))) {
                    var yy = y + round(x * pend * 0.025);
                    k = 3 * (yy * w + mid + x);
                    var jj = k - 3 * w * subida;
                    var r = rgb[k], gg = rgb[k + 1], b = rgb[k + 2];
                    if (r > 54 && r - gg >= 20 && r - b >= 14 && rgb[jj + 1] > 95 && rgb[jj + 1] - gg > 19 && abs(rgb[jj] - rgb[jj + 1]) < 44) hitsP++;
                    n++;
                }
                var m = hitsP / n;
                if (m > mejor) {
                    mejor = m;
                    arriba = y - round(abs(pend) * 0.025 * bw * 0.36) - round(bw * 0.014);
                }
            }
        }
        if (arriba < 0) return null;
        var margen = round(bw * 0.066);
        return recortarA(caja(izq - margen, arriba, der + margen, abajo + d), w, h);
    }

    // ---- Visor: dígitos rojos encendidos y marco azul ----
    function digitosRojos(rgb, w, c) {
        var activos = 0, cw = ancho(c), ch = alto(c);
        for (var x = c.l + floor(cw / 12); x <= c.r - 1 - floor(cw / 12); x++) {
            var cuenta = 0;
            for (var y = c.t + floor(ch / 6); y <= c.b - 1 - floor(ch / 6); y++) {
                var k = 3 * (y * w + x), r = rgb[k], g = rgb[k + 1], b = rgb[k + 2];
                if (r >= 155 && r - g > 34 && r - b > 40) cuenta++;
            }
            if (cuenta >= max(1, ch * 0.035)) activos++;
        }
        return activos >= cw * 0.095;
    }

    function visorEncendido(rgb, w, h) {
        var bandas = [], primero = -1, ultimo = -1, lo = w, hi = 0, x, y, k;
        for (y = 0; y <= h; y++) {
            var hits = 0, x0 = w, x1 = 0;
            if (y < h) {
                for (x = 0; x < w; x++) {
                    k = 3 * (y * w + x);
                    var r = rgb[k], g = rgb[k + 1], b = rgb[k + 2];
                    if (r >= 158 && g >= 86 && r - g > 16 && r - b > 22) {
                        hits++; if (x < x0) x0 = x; if (x > x1) x1 = x;
                    }
                }
            }
            if (hits >= max(3, w * 0.009) && x1 - x0 > w * 0.115) {
                if (primero < 0) primero = y;
                ultimo = y; lo = min(lo, x0); hi = max(hi, x1);
            } else if (primero >= 0 && (y === h || y - ultimo > max(2, w * 0.012))) {
                if (ultimo - primero > w * 0.035 && hi - lo > w * 0.2) bandas.push(caja(lo, primero, hi + 1, ultimo + 1));
                primero = -1; lo = w; hi = 0;
            }
        }
        for (var i = 0; i < bandas.length; i++) {
            var sup = bandas[i];
            for (var j = 0; j < bandas.length; j++) {
                var inf = bandas[j];
                var cy = sup.t + alto(sup) / 2;
                var gap = inf.t + alto(inf) / 2 - cy;
                if (gap < alto(sup) * 1.45 || gap > alto(sup) * 3.6 || gap < alto(inf) * 1.28 || gap > alto(inf) * 3.8) continue;
                if (abs(sup.r - inf.r) > gap * 0.62 || ancho(sup) < gap * 0.8 || ancho(sup) > gap * 2.75) continue;
                var borde = -1, mejor = 0.17;
                var radio = max(2, round(gap * 0.065));
                for (x = max(radio, round(sup.r - gap * 2.7)); x <= min(sup.l, round(sup.r - gap * 1.68)); x++) {
                    var hitsB = 0, n = 0;
                    for (var fila = 0; fila <= 1; fila++) {
                        for (y = max(0, round(cy + fila * gap - gap * 0.28)); y <= min(h - 1, round(cy + fila * gap + gap * 0.28)); y++) {
                            k = 3 * (y * w + x) + 1;
                            if (rgb[k - 3 * radio] - rgb[k + 3 * radio] > 20) hitsB++;
                            n++;
                        }
                    }
                    var merito = hitsB / n - 0.38 * abs((sup.r - x) / gap - 2.11);
                    if (merito > mejor) { borde = x; mejor = merito; }
                }
                if (borde < 0) continue;
                var xl = round(borde - gap * 0.13);
                var xr = max(round(sup.r + gap * 0.21), round(borde + gap * 2.39));
                var yt = min(round(cy - gap * 0.46), sup.t - round(gap * 0.09));
                var ye = max(round(cy + gap * 0.46), sup.b + round(gap * 0.09));
                if (ye >= inf.t || yt < 0) continue;
                var res = caja(max(0, xl), yt, min(w, xr), ye);
                if (digitosRojos(rgb, w, res)) return res;
            }
        }
        return null;
    }

    function cobertura(marcas) {
        var n = 0;
        for (var i = 0; i < marcas.length; i++) if (marcas[i]) n++;
        return n / marcas.length;
    }

    function puntajeMarco(rgb, w, c) {
        var cw = ancho(c), ch = alto(c);
        var cols = new Uint8Array(cw), filas = new Uint8Array(ch), abajo = new Uint8Array(cw), derecha = new Uint8Array(ch);
        var banda = max(2, round(ch * 0.21)), centro = 0, contenido = 0;
        for (var y = 0; y < ch; y++) {
            for (var x = 0; x < cw; x++) {
                var k = 3 * ((c.t + y) * w + c.l + x), r = rgb[k], g = rgb[k + 1], b = rgb[k + 2];
                if (b - r >= 8 && b - g >= 3 && b - r >= 0.09 * b) {
                    if (y < banda) cols[x] = 1;
                    if (y >= ch - banda) abajo[x] = 1;
                    if (x < banda) filas[y] = 1;
                    if (x >= cw - banda) derecha[y] = 1;
                }
                if (x >= banda && x < cw - banda && y >= banda && y < ch - banda) {
                    centro++;
                    if ((r - g > 15 && r - b > 5) || (g < 105 && b < 120 && r >= g - 12)) contenido++;
                }
            }
        }
        if (centro === 0 || contenido < centro * 0.12) return -1;
        var t = cobertura(cols), bt = cobertura(abajo), l = cobertura(filas), rt = cobertura(derecha);
        if (max(t, bt) < 0.5 || min(t, bt) < 0.2 || max(l, rt) < 0.36) return -1;
        return (t + bt + l + rt) / 4 + 0.25 * contenido / centro - 0.09 * abs(cw / ch - 3.18);
    }

    // Marco azul de los dos visores; se queda con el superior si tiene dígitos encendidos.
    function visorMarco(rgb, w, h) {
        var n = w * h, x, y, i, k;
        var blancos = new Int32Array(w);
        for (y = 0; y < h; y++) {
            for (x = 0; x < w; x++) {
                k = 3 * (y * w + x);
                if (min(rgb[k], rgb[k + 1], rgb[k + 2]) > 190) blancos[x]++;
            }
        }
        var izq = 0, der = w;
        while (izq < w * 0.35 && blancos[izq] > h * 0.94) izq++;
        while (der > w * 0.65 && blancos[der - 1] > h * 0.94) der--;
        var span = der - izq;
        var mejor = null, calidad = -1;
        var marcos = [], fuerzas = [];
        var azul = new Uint8Array(n), cola = new Int32Array(n);
        for (var pase = 0; pase <= 5; pase++) {
            for (i = 0; i < n; i++) {
                var r = rgb[3 * i], g = rgb[3 * i + 1], b = rgb[3 * i + 2];
                if (pase === 0) azul[i] = (b - r > 30 && b - g > 17 && g < 160) ? 1 : 0;
                else if (pase === 1) azul[i] = (b - r >= 17 && b - g >= 7 && b - r >= 0.15 * b) ? 1 : 0;
                else if (pase === 2) azul[i] = (b - r >= 8 && b - g >= 3 && b - r >= 0.09 * b) ? 1 : 0;
                else azul[i] = g < (pase === 3 ? 38 : (pase === 4 ? 70 : 110)) ? 1 : 0;
            }
            var alcance = pase === 0 ? 1 : 2;
            for (i = 0; i < n; i++) {
                if (!azul[i]) continue;
                var x0 = w, x1 = 0, y0 = h, y1 = 0, cab = 0, fin = 0;
                cola[fin++] = i; azul[i] = 0;
                while (cab < fin) {
                    var p = cola[cab++], px = p % w, py = (p - px) / w;
                    if (px < x0) x0 = px; if (px > x1) x1 = px;
                    if (py < y0) y0 = py; if (py > y1) y1 = py;
                    for (var yy = max(0, py - alcance); yy <= min(h - 1, py + alcance); yy++) {
                        for (var xx = max(0, px - alcance); xx <= min(w - 1, px + alcance); xx++) {
                            var q = yy * w + xx;
                            if (azul[q]) { azul[q] = 0; cola[fin++] = q; }
                        }
                    }
                }
                var dx = x1 - x0 + 1, dy = y1 - y0 + 1;
                if (dx < max(22, span * 0.06) || dx > span * 0.99 || dx < dy * 1.95 || dx > dy * 5.1) continue;
                var pad = pase <= 2 ? 0 : round(dy * 0.14);
                var c = recortarA(inflar(caja(x0, y0, x1 + 1, y1 + 1), pad), w, h);
                if (!c) continue;
                var fuerza = puntajeMarco(rgb, w, c);
                if (fuerza < 0) continue;
                marcos.push(c);
                fuerzas.push(fuerza - (pase > 2 ? 0.32 : 0) - 0.012 * pase);
            }
            // El visor superior debe tener dígitos encendidos y el inferior, debajo y alineado.
            for (var a = 0; a < marcos.length; a++) {
                var sup = marcos[a];
                if (!digitosRojos(rgb, w, sup)) continue;
                for (var bI = 0; bI < marcos.length; bI++) {
                    var inf = marcos[bI];
                    var gap = (inf.t - sup.t) / alto(sup);
                    var desv = abs(inf.l + ancho(inf) / 2 - sup.l - ancho(sup) / 2) / ancho(sup);
                    var razon = ancho(inf) / ancho(sup);
                    if (gap < 1.01 || gap > 1.98 || desv > 0.17 || razon < 0.74 || razon > 1.28) continue;
                    if (alto(inf) < alto(sup) * 0.60 || alto(inf) > alto(sup) * 1.42) continue;
                    var puntaje = fuerzas[a] + fuerzas[bI] - desv - abs(razon - 1) - 0.25 * abs(gap - 1.35);
                    if (puntaje > calidad) { calidad = puntaje; mejor = sup; }
                }
            }
            if (calidad > 1.75) break;
        }
        if (mejor) mejor = recortarA(inflar(mejor, max(2, round(alto(mejor) * 0.085))), w, h);
        return mejor;
    }

    // ---- Entrada ----
    var DETECTORES = {
        probeta: function (rgb, w, h) { return placas(rgb, w, h) || tomaCercana(rgb, w, h); },
        pizarra: pizarra,
        visor: function (rgb, w, h) { return visorEncendido(rgb, w, h) || visorMarco(rgb, w, h); },
    };
    // Si no aparece lo esperado se prueba la otra clase, como el original (probeta ↔ visor).
    var ALTERNA = { probeta: 'visor', visor: 'probeta' };

    function pixeles(fuente, limite) {
        var W = fuente.naturalWidth || fuente.width, H = fuente.naturalHeight || fuente.height;
        if (!W || !H) return null;
        var esc = min(1, limite / max(W, H));
        var w = max(1, round(W * esc)), h = max(1, round(H * esc));
        var lienzo = document.createElement('canvas');
        lienzo.width = w; lienzo.height = h;
        var ctx = lienzo.getContext('2d', { willReadFrequently: true });
        var datos;
        try {
            ctx.drawImage(fuente, 0, 0, w, h);
            datos = ctx.getImageData(0, 0, w, h).data;
        } catch (e) {
            return null;
        }
        var rgb = new Uint8Array(w * h * 3);
        for (var i = 0, j = 0; i < datos.length; i += 4, j += 3) {
            rgb[j] = datos[i]; rgb[j + 1] = datos[i + 1]; rgb[j + 2] = datos[i + 2];
        }
        return { rgb: rgb, w: w, h: h, W: W, H: H };
    }

    function intentar(clase, img) {
        try { return DETECTORES[clase](img.rgb, img.w, img.h); } catch (e) { return null; }
    }

    // La probeta queda entre las caras internas: 13 % de cada lado y 5 % arriba y abajo.
    function ajustarProbeta(c) {
        var lado = round(ancho(c) * 0.13), vert = round(alto(c) * 0.05);
        return caja(c.l + lado, c.t + vert, c.r - lado, c.b - vert);
    }

    /**
     * fuente: <img> o <canvas> cargado. clase: 'probeta' | 'pizarra' | 'visor'.
     * opciones.alterna (por defecto true): si no aparece lo esperado, prueba la otra clase.
     * Devuelve { clase, caja: {x, y, width, height} en px de la foto original } o null.
     */
    function detectar(fuente, clase, opciones) {
        if (!DETECTORES[clase]) return null;
        var alterna = !(opciones && opciones.alterna === false);
        function correr(limite) {
            var img = pixeles(fuente, limite);
            if (!img) return null;
            var real = clase, c = intentar(clase, img);
            if (!c && alterna && ALTERNA[clase]) {
                c = intentar(ALTERNA[clase], img);
                if (c) real = ALTERNA[clase];
            }
            return c ? { clase: real, c: c, img: img } : null;
        }
        var res = correr(LIMITE);
        if (!res && clase === 'visor') {
            var W = fuente.naturalWidth || fuente.width, H = fuente.naturalHeight || fuente.height;
            if (max(W, H) > LIMITE_VISOR) res = correr(LIMITE_VISOR);
        }
        if (!res) return null;
        var fx = res.img.W / res.img.w, fy = res.img.H / res.img.h;
        var c = caja(round(res.c.l * fx), round(res.c.t * fy), round(res.c.r * fx), round(res.c.b * fy));
        if (res.clase === 'probeta') c = ajustarProbeta(c);
        if (ancho(c) < 4 || alto(c) < 4) return null;
        return { clase: res.clase, caja: { x: c.l, y: c.t, width: ancho(c), height: alto(c) } };
    }

    global.DetectorEnsayo = { detectar: detectar, _interno: { placas: placas, tomaCercana: tomaCercana, pizarra: pizarra, visorEncendido: visorEncendido, visorMarco: visorMarco } };
})(window);
