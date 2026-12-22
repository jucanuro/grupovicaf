// Detectores de las fotos del ensayo de compresión (equipo de VICAF).
//
// Misma regla que la web (static/js/detector_ensayo.js), adaptada del programa
// de escritorio «REC FOTOS VICAF» del laboratorio: si cambia una, cambiar la
// otra. Trabaja sobre los píxeles RGB de la foto achicada (lado mayor 1000) y
// devuelve la caja del contenido sin girar la foto, o null si no encuentra sus
// referencias:
//
//   probeta  las dos placas rojas de la prensa (o, en toma cercana, la
//            superior bajo la cinta blanca). Fotos antes, durante y después.
//   pizarra  la superficie clara de la pizarra y la placa roja bajo la cinta.
//   visor    los dígitos rojos encendidos del visor superior y su marco azul.
import 'dart:math' as m;
import 'dart:typed_data';

class Caja {
  const Caja(this.l, this.t, this.r, this.b);
  final int l, t, r, b;
  int get ancho => r - l;
  int get alto => b - t;
  Caja inflar(int p) => Caja(l - p, t - p, r + p, b + p);
  Caja? dentroDe(int w, int h) {
    final c = Caja(m.max(0, l), m.max(0, t), m.min(w, r), m.min(h, b));
    return (c.r <= c.l || c.b <= c.t) ? null : c;
  }

  @override
  String toString() => 'Caja($l, $t, $r, $b)';
}

/// Qué muestra cada recuadro del registro.
const Map<String, String> claseDeTipo = {
  'antes': 'probeta',
  'durante': 'probeta',
  'despues': 'probeta',
  'antes_pizarra': 'pizarra',
  'despues_pizarra': 'pizarra',
  'carga': 'visor',
};

/// «durante» es la probeta cargada: puede salir el visor en la toma, no se compara.
const Set<String> sinComparar = {'durante'};

/// Si no aparece lo esperado, se prueba la otra clase (probeta ↔ visor).
const Map<String, String> _alterna = {'probeta': 'visor', 'visor': 'probeta'};

int _r(num v) => v.round();
int _abs(int v) => v < 0 ? -v : v;

class Deteccion {
  const Deteccion(this.clase, this.caja);
  final String clase;
  final Caja caja;
}

/// Corre el detector de `clase` (y la alterna si `alterna`). rgb: 3 bytes por píxel.
Deteccion? detectarEnPixeles(Uint8List rgb, int w, int h, String clase, {bool alterna = true}) {
  Caja? intentar(String c) {
    try {
      switch (c) {
        case 'probeta':
          return placas(rgb, w, h) ?? tomaCercana(rgb, w, h);
        case 'pizarra':
          return pizarra(rgb, w, h);
        case 'visor':
          return visorEncendido(rgb, w, h) ?? visorMarco(rgb, w, h);
      }
    } on RangeError {
      return null;
    }
    return null;
  }

  final c = intentar(clase);
  if (c != null) return Deteccion(clase, c);
  final otra = _alterna[clase];
  if (alterna && otra != null) {
    final c2 = intentar(otra);
    if (c2 != null) return Deteccion(otra, c2);
  }
  return null;
}

/// La probeta queda entre las caras internas: 13 % de cada lado y 5 % arriba y abajo.
Caja ajustarProbeta(Caja c) {
  final lado = _r(c.ancho * 0.13), vert = _r(c.alto * 0.05);
  return Caja(c.l + lado, c.t + vert, c.r - lado, c.b - vert);
}

int _px(Uint8List rgb, int i) => i >= 0 && i < rgb.length ? rgb[i] : 0;

// ---- Probeta: dos placas rojas de la prensa ----
Caja? placas(Uint8List rgb, int w, int h) {
  final n = w * h;
  final mascara = Uint8List(n);
  for (var i = 0; i < n; i++) {
    final r = rgb[i * 3], g = rgb[i * 3 + 1], b = rgb[i * 3 + 2];
    mascara[i] = (r > 34 && r - g > 18 && r - b > 15 && g - b < 34 && r > g * 1.19 && (g - b < 16 || g - b < (r - g) * 0.68)) ? 1 : 0;
  }
  // Una guarda vertical ocupa muchas más filas que una placa horizontal.
  final ventana = m.max(5, _r(h * 0.17));
  final sumas = Int32List(h + 1);
  for (var x = 0; x < w; x++) {
    for (var y = 0; y < h; y++) {
      sumas[y + 1] = sumas[y] + mascara[y * w + x];
    }
    for (var y = 0; y < h; y++) {
      if (mascara[y * w + x] == 0) continue;
      final a0 = m.max(0, y - ventana), a1 = m.min(h, y + ventana + 1);
      if (sumas[y] - sumas[a0] > ventana * 0.66 || sumas[a1] - sumas[y + 1] > ventana * 0.66) mascara[y * w + x] = 0;
    }
  }
  var x0 = 0, x1 = w, baseY = 0;
  for (var paso = 0; paso < 2; paso++) {
    final inferior = paso == 0;
    final mid = (x0 + x1) ~/ 2, span = x1 - x0;
    var mejor = 0.0, mejorY = -1, mejorPend = 0.0;
    final stride = m.max(1, w ~/ 240);
    final desv = Int32List(w);
    final filaIni = inferior ? _r(h * 0.58) : 0;
    final filaFin = inferior ? h - 1 : m.min(_r(h * 0.62), baseY - _r(span * 0.43));
    for (var a = -8; a <= 8; a++) {
      final pend = a * 0.02;
      for (var x = x0; x < x1; x++) {
        desv[x] = _r((x - mid) * pend);
      }
      for (var y = filaIni; y <= filaFin; y++) {
        var hits = 0, dentro = 0, cinta = 0;
        for (var x = x0; x < x1; x += stride) {
          final yy = y + desv[x];
          if (yy < 0 || yy >= h || mascara[yy * w + x] == 0) continue;
          hits++;
          if (_abs(x - mid) < span * 0.16) dentro++;
          if (!inferior) {
            final int arriba = yy - m.max<int>(2, _r(span * 0.045));
            if (arriba >= 0) {
              final k = 3 * (arriba * w + x);
              if (rgb[k + 1] > 100 && _abs(rgb[k] - rgb[k + 1]) < 42) cinta++;
            }
          }
        }
        if (hits * stride < span * (inferior ? 0.26 : 0.40) || dentro * stride < span * 0.135) continue;
        final puntaje = (hits + 0.68 * cinta) * stride / span - pend.abs() * 0.28;
        if (puntaje > mejor) {
          mejor = puntaje;
          mejorY = y;
          mejorPend = pend;
        }
      }
    }
    if (mejorY < 0) return null;
    final radio = m.max(2, _r(span * (inferior ? 0.075 : 0.044)));
    final bordes = <int>[];
    var iniCorrida = -1, previo = -1, mayor = 0, lo = 0, hi = 0;
    for (var x = x0; x < x1; x++) {
      final yc = mejorY + _r((x - mid) * mejorPend);
      var cuenta = 0, borde = -1;
      for (var y = m.max(0, yc - radio); y <= m.min(h - 1, yc + radio); y++) {
        if (mascara[y * w + x] != 0) {
          cuenta++;
          if (inferior && borde < 0) borde = y;
          if (!inferior) borde = y + 1;
        }
      }
      if (cuenta < m.max(1, _r(radio * (inferior ? 0.32 : 0.18)))) continue;
      if (_abs(x - mid) < span * 0.245) bordes.add(borde);
      if (iniCorrida < 0 || x - previo > m.max(3, span * 0.046)) iniCorrida = x;
      previo = x;
      if (x - iniCorrida + 1 > mayor && x >= mid - span * 0.08 && iniCorrida <= mid + span * 0.08) {
        mayor = x - iniCorrida + 1;
        lo = iniCorrida;
        hi = x + 1;
      }
    }
    if (mayor < span * 0.26 || bordes.length < span * 0.12) return null;
    bordes.sort();
    if (inferior) {
      x0 = m.max(0, lo - m.max(1, _r(mayor * 0.01)));
      x1 = m.min(w, hi + m.max(1, _r(mayor * 0.01)));
      baseY = bordes[bordes.length ~/ 4];
    } else {
      final arribaY = bordes[(bordes.length * 3) ~/ 4];
      if (baseY - arribaY < span * 0.35) return null;
      return Caja(x0, arribaY, x1, baseY);
    }
  }
  return null;
}

// Toma cercana: la placa superior a todo el ancho y la inferior fuera de la foto.
Caja? tomaCercana(Uint8List rgb, int w, int h) {
  final finales = <int>[];
  var cinta = 0;
  for (var x = 0; x < w; x++) {
    var borde = -1, blancos = 0, hits = 0;
    for (var y = 0; y <= _r(h * 0.27); y++) {
      final k = 3 * (y * w + x), r = rgb[k], g = rgb[k + 1], b = rgb[k + 2];
      if (r > 70 && r - g > 28 && r - b > 20 && g - b < 40) {
        hits++;
        borde = y + 1;
      } else if (borde < 0 && g > 115 && _abs(g - r) < 40 && _abs(g - b) < 42) {
        blancos++;
      } else if (borde >= 0 && y - borde > h * 0.009) {
        break;
      }
    }
    if (hits >= h * 0.009 && hits < h * 0.10 && borde > 0) {
      finales.add(borde);
      if (blancos >= h * 0.008) cinta++;
    }
  }
  if (finales.length < w * 0.71 || cinta < w * 0.43) return null;
  finales.sort();
  final n = finales.length;
  if (finales[(n * 3) ~/ 4] - finales[n ~/ 4] > 0.09 * h) return null;
  return Caja(0, finales[n ~/ 2], w, h);
}

// ---- Pizarra: superficie clara + placa roja bajo la cinta blanca ----
Caja? pizarra(Uint8List rgb, int w, int h) {
  final d = m.max(2, _r(w * 0.008));
  var izq = -1, der = -1;
  for (var signo = -1; signo <= 1; signo += 2) {
    var puntaje = 0.25;
    for (var off = _r(w * 0.22); off <= w ~/ 2 - d - 1; off++) {
      final x = w ~/ 2 + off * signo;
      var votos = 0, filas = 0;
      for (var y = _r(h * 0.71); y <= _r(h * 0.9); y++) {
        final k = 3 * (y * w + x - d * signo), j = 3 * (y * w + x + d * signo);
        final g = _px(rgb, k + 1);
        if (g >= 65 && _abs(g - _px(rgb, k)) < 42 && _abs(g - _px(rgb, k + 2)) < 46 && g - _px(rgb, j + 1) >= 12) votos++;
        filas++;
      }
      if (votos / filas > puntaje) {
        puntaje = votos / filas;
        if (signo == -1) {
          izq = x;
        } else {
          der = x;
        }
      }
    }
  }
  final bw = der - izq;
  if (izq < 0 || der < 0 || bw < w * 0.55) return null;
  final mid = (izq + der) ~/ 2, mitad = _r(bw * 0.26);
  var abajo = -1;
  var fuerte = 0.22;
  for (var y = _r(h * 0.83); y <= h - d - 1; y++) {
    var hits = 0;
    for (var x = izq + bw ~/ 8; x <= der - bw ~/ 8; x++) {
      final k = 3 * ((y - d) * w + x) + 1;
      if (_px(rgb, k) > 62 && _px(rgb, k) - _px(rgb, k + 6 * d * w) > 28) hits++;
    }
    final merito = hits / bw + 0.5 * (y / h - 0.9);
    if (merito > fuerte) {
      fuerte = merito;
      abajo = y + d;
    }
  }
  if (abajo < 0) return null;
  var arriba = -1;
  var mejor = 0.34;
  final subida = m.max(3, _r(bw * 0.04));
  for (var pend = -7; pend <= 7; pend++) {
    for (var y = m.max(subida + mitad ~/ 5, _r(h * 0.12)); y <= m.min(_r(h * 0.49), abajo - _r(bw * 0.93)); y++) {
      var hitsP = 0, n = 0;
      for (var x = -mitad; x <= mitad; x += m.max(1, bw ~/ 120)) {
        final yy = y + _r(x * pend * 0.025);
        final k = 3 * (yy * w + mid + x), jj = k - 3 * w * subida;
        final r = _px(rgb, k), gg = _px(rgb, k + 1), b = _px(rgb, k + 2);
        if (r > 54 && r - gg >= 20 && r - b >= 14 && _px(rgb, jj + 1) > 95 && _px(rgb, jj + 1) - gg > 19 && _abs(_px(rgb, jj) - _px(rgb, jj + 1)) < 44) {
          hitsP++;
        }
        n++;
      }
      final mm = hitsP / n;
      if (mm > mejor) {
        mejor = mm;
        arriba = y - _r(pend.abs() * 0.025 * bw * 0.36) - _r(bw * 0.014);
      }
    }
  }
  if (arriba < 0) return null;
  final margen = _r(bw * 0.066);
  return Caja(izq - margen, arriba, der + margen, abajo + d).dentroDe(w, h);
}

// ---- Visor: dígitos rojos encendidos y marco azul ----
bool digitosRojos(Uint8List rgb, int w, Caja c) {
  var activos = 0;
  final cw = c.ancho, ch = c.alto;
  for (var x = c.l + cw ~/ 12; x <= c.r - 1 - cw ~/ 12; x++) {
    var cuenta = 0;
    for (var y = c.t + ch ~/ 6; y <= c.b - 1 - ch ~/ 6; y++) {
      final k = 3 * (y * w + x), r = rgb[k], g = rgb[k + 1], b = rgb[k + 2];
      if (r >= 155 && r - g > 34 && r - b > 40) cuenta++;
    }
    if (cuenta >= m.max(1, ch * 0.035)) activos++;
  }
  return activos >= cw * 0.095;
}

Caja? visorEncendido(Uint8List rgb, int w, int h) {
  final bandas = <Caja>[];
  var primero = -1, ultimo = -1, lo = w, hi = 0;
  for (var y = 0; y <= h; y++) {
    var hits = 0, x0 = w, x1 = 0;
    if (y < h) {
      for (var x = 0; x < w; x++) {
        final k = 3 * (y * w + x), r = rgb[k], g = rgb[k + 1], b = rgb[k + 2];
        if (r >= 158 && g >= 86 && r - g > 16 && r - b > 22) {
          hits++;
          if (x < x0) x0 = x;
          if (x > x1) x1 = x;
        }
      }
    }
    if (hits >= m.max(3, w * 0.009) && x1 - x0 > w * 0.115) {
      if (primero < 0) primero = y;
      ultimo = y;
      lo = m.min(lo, x0);
      hi = m.max(hi, x1);
    } else if (primero >= 0 && (y == h || y - ultimo > m.max(2, w * 0.012))) {
      if (ultimo - primero > w * 0.035 && hi - lo > w * 0.2) bandas.add(Caja(lo, primero, hi + 1, ultimo + 1));
      primero = -1;
      lo = w;
      hi = 0;
    }
  }
  for (final sup in bandas) {
    for (final inf in bandas) {
      final cy = sup.t + sup.alto / 2;
      final gap = inf.t + inf.alto / 2 - cy;
      if (gap < sup.alto * 1.45 || gap > sup.alto * 3.6 || gap < inf.alto * 1.28 || gap > inf.alto * 3.8) continue;
      if ((sup.r - inf.r).abs() > gap * 0.62 || sup.ancho < gap * 0.8 || sup.ancho > gap * 2.75) continue;
      var borde = -1;
      var mejor = 0.17;
      final radio = m.max(2, _r(gap * 0.065));
      for (var x = m.max(radio, _r(sup.r - gap * 2.7)); x <= m.min(sup.l, _r(sup.r - gap * 1.68)); x++) {
        var hitsB = 0, n = 0;
        for (var fila = 0; fila <= 1; fila++) {
          for (var y = m.max(0, _r(cy + fila * gap - gap * 0.28)); y <= m.min(h - 1, _r(cy + fila * gap + gap * 0.28)); y++) {
            final k = 3 * (y * w + x) + 1;
            if (_px(rgb, k - 3 * radio) - _px(rgb, k + 3 * radio) > 20) hitsB++;
            n++;
          }
        }
        final merito = hitsB / n - 0.38 * ((sup.r - x) / gap - 2.11).abs();
        if (merito > mejor) {
          borde = x;
          mejor = merito;
        }
      }
      if (borde < 0) continue;
      final xl = _r(borde - gap * 0.13);
      final xr = m.max(_r(sup.r + gap * 0.21), _r(borde + gap * 2.39));
      final yt = m.min(_r(cy - gap * 0.46), sup.t - _r(gap * 0.09));
      final ye = m.max(_r(cy + gap * 0.46), sup.b + _r(gap * 0.09));
      if (ye >= inf.t || yt < 0) continue;
      final res = Caja(m.max(0, xl), yt, m.min(w, xr), ye);
      if (digitosRojos(rgb, w, res)) return res;
    }
  }
  return null;
}

double _cobertura(Uint8List marcas) {
  var n = 0;
  for (final v in marcas) {
    if (v != 0) n++;
  }
  return n / marcas.length;
}

double _puntajeMarco(Uint8List rgb, int w, Caja c) {
  final cw = c.ancho, ch = c.alto;
  final cols = Uint8List(cw), filas = Uint8List(ch), abajo = Uint8List(cw), derecha = Uint8List(ch);
  final banda = m.max(2, _r(ch * 0.21));
  var centro = 0, contenido = 0;
  for (var y = 0; y < ch; y++) {
    for (var x = 0; x < cw; x++) {
      final k = 3 * ((c.t + y) * w + c.l + x), r = rgb[k], g = rgb[k + 1], b = rgb[k + 2];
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
  if (centro == 0 || contenido < centro * 0.12) return -1;
  final t = _cobertura(cols), bt = _cobertura(abajo), l = _cobertura(filas), rt = _cobertura(derecha);
  if (m.max(t, bt) < 0.5 || m.min(t, bt) < 0.2 || m.max(l, rt) < 0.36) return -1;
  return (t + bt + l + rt) / 4 + 0.25 * contenido / centro - 0.09 * (cw / ch - 3.18).abs();
}

// Marco azul de los dos visores; se queda con el superior si tiene dígitos encendidos.
Caja? visorMarco(Uint8List rgb, int w, int h) {
  final n = w * h;
  final blancos = Int32List(w);
  for (var y = 0; y < h; y++) {
    for (var x = 0; x < w; x++) {
      final k = 3 * (y * w + x);
      if (m.min(rgb[k], m.min(rgb[k + 1], rgb[k + 2])) > 190) blancos[x]++;
    }
  }
  var izq = 0, der = w;
  while (izq < w * 0.35 && blancos[izq] > h * 0.94) {
    izq++;
  }
  while (der > w * 0.65 && blancos[der - 1] > h * 0.94) {
    der--;
  }
  final span = der - izq;
  Caja? mejor;
  var calidad = -1.0;
  final marcos = <Caja>[];
  final fuerzas = <double>[];
  final azul = Uint8List(n);
  final cola = Int32List(n);
  for (var pase = 0; pase <= 5; pase++) {
    for (var i = 0; i < n; i++) {
      final r = rgb[3 * i], g = rgb[3 * i + 1], b = rgb[3 * i + 2];
      bool v;
      if (pase == 0) {
        v = b - r > 30 && b - g > 17 && g < 160;
      } else if (pase == 1) {
        v = b - r >= 17 && b - g >= 7 && b - r >= 0.15 * b;
      } else if (pase == 2) {
        v = b - r >= 8 && b - g >= 3 && b - r >= 0.09 * b;
      } else {
        v = g < (pase == 3 ? 38 : (pase == 4 ? 70 : 110));
      }
      azul[i] = v ? 1 : 0;
    }
    final alcance = pase == 0 ? 1 : 2;
    for (var i = 0; i < n; i++) {
      if (azul[i] == 0) continue;
      var x0 = w, x1 = 0, y0 = h, y1 = 0, cab = 0, fin = 0;
      cola[fin++] = i;
      azul[i] = 0;
      while (cab < fin) {
        final p = cola[cab++], px = p % w, py = p ~/ w;
        if (px < x0) x0 = px;
        if (px > x1) x1 = px;
        if (py < y0) y0 = py;
        if (py > y1) y1 = py;
        for (var yy = m.max(0, py - alcance); yy <= m.min(h - 1, py + alcance); yy++) {
          for (var xx = m.max(0, px - alcance); xx <= m.min(w - 1, px + alcance); xx++) {
            final q = yy * w + xx;
            if (azul[q] != 0) {
              azul[q] = 0;
              cola[fin++] = q;
            }
          }
        }
      }
      final dx = x1 - x0 + 1, dy = y1 - y0 + 1;
      if (dx < m.max(22, span * 0.06) || dx > span * 0.99 || dx < dy * 1.95 || dx > dy * 5.1) continue;
      final pad = pase <= 2 ? 0 : _r(dy * 0.14);
      final c = Caja(x0, y0, x1 + 1, y1 + 1).inflar(pad).dentroDe(w, h);
      if (c == null) continue;
      final fuerza = _puntajeMarco(rgb, w, c);
      if (fuerza < 0) continue;
      marcos.add(c);
      fuerzas.add(fuerza - (pase > 2 ? 0.32 : 0) - 0.012 * pase);
    }
    // El visor superior debe tener dígitos encendidos y el inferior, debajo y alineado.
    for (var a = 0; a < marcos.length; a++) {
      final sup = marcos[a];
      if (!digitosRojos(rgb, w, sup)) continue;
      for (var bI = 0; bI < marcos.length; bI++) {
        final inf = marcos[bI];
        final gap = (inf.t - sup.t) / sup.alto;
        final desv = (inf.l + inf.ancho / 2 - sup.l - sup.ancho / 2).abs() / sup.ancho;
        final razon = inf.ancho / sup.ancho;
        if (gap < 1.01 || gap > 1.98 || desv > 0.17 || razon < 0.74 || razon > 1.28) continue;
        if (inf.alto < sup.alto * 0.60 || inf.alto > sup.alto * 1.42) continue;
        final puntaje = fuerzas[a] + fuerzas[bI] - desv - (razon - 1).abs() - 0.25 * (gap - 1.35).abs();
        if (puntaje > calidad) {
          calidad = puntaje;
          mejor = sup;
        }
      }
    }
    if (calidad > 1.75) break;
  }
  if (mejor != null) mejor = mejor.inflar(m.max(2, _r(mejor.alto * 0.085))).dentroDe(w, h);
  return mejor;
}
