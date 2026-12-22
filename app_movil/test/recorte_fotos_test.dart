// Recorte de las fotos del ensayo con las referencias de la prensa (lib/fotos/).
// Mismas imágenes sintéticas que tests/js/detector-ensayo.test.js de la web.
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:image/image.dart' as img;
import 'package:vicaf/fotos/detector_ensayo.dart';
import 'package:vicaf/fotos/recorte_ensayo.dart';

typedef Rgb = ({Uint8List a, int w, int h});

Rgb _lienzo(int w, int h, List<int> fondo) {
  final a = Uint8List(w * h * 3);
  for (var i = 0; i < w * h; i++) {
    a[3 * i] = fondo[0];
    a[3 * i + 1] = fondo[1];
    a[3 * i + 2] = fondo[2];
  }
  return (a: a, w: w, h: h);
}

void _rect(Rgb f, int l, int t, int r, int b, List<int> c) {
  for (var y = t; y < b; y++) {
    for (var x = l; x < r; x++) {
      final k = 3 * (y * f.w + x);
      f.a[k] = c[0];
      f.a[k + 1] = c[1];
      f.a[k + 2] = c[2];
    }
  }
}

const _rojo = [190, 40, 35];

Rgb _probeta() {
  final f = _lienzo(600, 1000, [70, 70, 75]);
  _rect(f, 0, 120, 600, 160, [235, 235, 235]); // cinta blanca
  _rect(f, 60, 160, 540, 200, _rojo); // placa superior
  _rect(f, 200, 200, 400, 700, [160, 160, 155]); // probeta
  _rect(f, 60, 700, 540, 750, _rojo); // placa inferior
  return f;
}

Rgb _visor() {
  final f = _lienzo(1000, 600, [200, 200, 200]);
  for (final t in [120, 290]) {
    _rect(f, 300, t, 700, t + 120, [30, 60, 170]);
    _rect(f, 315, t + 15, 685, t + 105, [20, 20, 20]);
  }
  for (var i = 0; i < 5; i++) {
    _rect(f, 340 + i * 68, 150, 385 + i * 68, 215, [240, 40, 30]);
  }
  return f;
}

Uint8List _png(Rgb f) =>
    img.encodePng(img.Image.fromBytes(width: f.w, height: f.h, bytes: f.a.buffer, order: img.ChannelOrder.rgb));

void main() {
  test('la probeta queda entre las dos placas rojas', () {
    final f = _probeta();
    final c = placas(f.a, f.w, f.h)!;
    expect(c.t, inInclusiveRange(160, 200));
    expect(c.b, 700);
    expect(c.l <= 200 && c.r >= 400, isTrue);
  });

  test('el visor superior se reconoce por su marco azul y los dígitos encendidos', () {
    final f = _visor();
    final c = visorMarco(f.a, f.w, f.h)!;
    expect(c.t < 150 && c.b > 215 && c.b < 290, isTrue);
    expect(c.l < 340 && c.r > 680, isTrue);
  });

  test('no confunde la probeta con el visor ni al revés', () {
    final p = _probeta(), v = _visor();
    expect(visorMarco(p.a, p.w, p.h), isNull);
    expect(visorEncendido(p.a, p.w, p.h), isNull);
    expect(placas(v.a, v.w, v.h), isNull);
  });

  test('sin referencias no hay recorte y la foto sigue igual', () async {
    final f = _lienzo(400, 300, [120, 130, 140]);
    expect(detectarEnPixeles(f.a, f.w, f.h, 'probeta'), isNull);
    expect(detectarEnPixeles(f.a, f.w, f.h, 'pizarra'), isNull);
    final bytes = _png(f);
    final rec = await recortarFotoEnsayo(bytes, 'antes', 4, 7);
    expect(rec.detectada, isFalse);
    expect(rec.bytes, equals(bytes));
  });

  test('recorta la probeta con la proporción del recuadro', () async {
    final rec = await recortarFotoEnsayo(_png(_probeta()), 'antes', 4, 7);
    expect(rec.detectada, isTrue);
    expect(rec.otraClase, isNull);
    final foto = img.decodeJpg(rec.bytes)!;
    expect(foto.width / foto.height, closeTo(4 / 7, 0.02));
  });

  test('el display en el recuadro de la probeta se avisa y se puede pasar a «carga»', () async {
    final bytes = _png(_visor());
    final rec = await recortarFotoEnsayo(bytes, 'antes', 4, 7);
    expect(rec.otraClase, 'visor');
    final movida = await recortarConCaja(bytes, rec.caja!, 'visor', 18, 7);
    final foto = img.decodeJpg(movida.bytes)!;
    expect(foto.width / foto.height, closeTo(18 / 7, 0.02));
  });

  test('«durante» no se compara con el visor', () async {
    final rec = await recortarFotoEnsayo(_png(_visor()), 'durante', 4, 7);
    expect(rec.otraClase, isNull);
  });
}
