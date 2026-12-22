// Recorte de las fotos del ensayo en el celular, como la web (centrado_foto.js).
//
// Decodifica la foto, la endereza según su EXIF, busca con detector_ensayo.dart
// la probeta, la pizarra o el visor del equipo del laboratorio y arma el marco
// con la proporción fija del recuadro (4:7, 18:7…). Si no encuentra sus
// referencias deja la foto como viene y el servidor la recorta al centro, como
// antes. Todo corre en otro isolate para no trabar la pantalla.
import 'dart:math' as m;

import 'package:flutter/foundation.dart';
import 'package:image/image.dart' as img;

import 'detector_ensayo.dart';

const _limite = 1000; // lado mayor del análisis, como la web
const _limiteVisor = 640; // segundo intento para el visor
const _ladoMaximo = 1600; // FotoEnsayo.LADO_MAXIMO

class RecorteFoto {
  const RecorteFoto({required this.bytes, required this.metodo, this.clase, this.otraClase, this.caja});

  /// JPEG listo para subir (recortado) o la foto original si no se detectó nada.
  final Uint8List bytes;

  /// 'equipo': marco puesto con las referencias de la prensa. 'centro': lo recorta el servidor al centro.
  final String metodo;
  final String? clase;

  /// La foto parece de otra clase (p. ej. el display en un recuadro de probeta).
  final String? otraClase;

  /// Caja del contenido en px de la foto enderezada (para volver a recortar con otra proporción).
  final Caja? caja;

  bool get detectada => metodo == 'equipo';
}

class _Pedido {
  const _Pedido(this.bytes, this.tipo, this.ancho, this.alto, this.caja);
  final Uint8List bytes;
  final String tipo;
  final int ancho, alto;
  final Caja? caja;
}

/// Analiza y recorta la foto para el recuadro `tipo` con proporción `ancho`:`alto`.
Future<RecorteFoto> recortarFotoEnsayo(Uint8List bytes, String tipo, int ancho, int alto) =>
    compute(_analizar, _Pedido(bytes, tipo, ancho, alto, null));

/// Recorta con una caja ya detectada y otra proporción (al pasar la foto a otro recuadro).
Future<RecorteFoto> recortarConCaja(Uint8List bytes, Caja caja, String clase, int ancho, int alto) =>
    compute(_conCaja, _Pedido(bytes, clase, ancho, alto, caja));

img.Image? _abrir(Uint8List bytes) {
  final foto = img.decodeImage(bytes);
  return foto == null ? null : img.bakeOrientation(foto);
}

Uint8List _rgb(img.Image foto) =>
    foto.convert(format: img.Format.uint8, numChannels: 3).getBytes(order: img.ChannelOrder.rgb);

Deteccion? _detectar(img.Image foto, String clase, bool alterna, int limite) {
  final esc = m.min(1.0, limite / m.max(foto.width, foto.height));
  final chica = esc < 1
      ? img.copyResize(foto,
          width: m.max(1, (foto.width * esc).round()),
          height: m.max(1, (foto.height * esc).round()),
          interpolation: img.Interpolation.average)
      : foto;
  final det = detectarEnPixeles(_rgb(chica), chica.width, chica.height, clase, alterna: alterna);
  if (det == null) return null;
  final fx = foto.width / chica.width, fy = foto.height / chica.height;
  final c = det.caja;
  var full = Caja((c.l * fx).round(), (c.t * fy).round(), (c.r * fx).round(), (c.b * fy).round());
  if (det.clase == 'probeta') full = ajustarProbeta(full);
  if (full.ancho < 4 || full.alto < 4) return null;
  return Deteccion(det.clase, full);
}

/// Marco de proporción `aspecto` (ancho/alto) que contiene la caja, dentro de la foto.
Caja encuadrar(Caja caja, double aspecto, int ancho, int alto) {
  var w = m.max(caja.ancho.toDouble(), caja.alto * aspecto), h = w / aspecto;
  if (w > ancho) {
    w = ancho.toDouble();
    h = w / aspecto;
  }
  if (h > alto) {
    h = alto.toDouble();
    w = h * aspecto;
  }
  final cx = caja.l + caja.ancho / 2, cy = caja.t + caja.alto / 2;
  final x = (cx - w / 2).clamp(0, ancho - w).toDouble(), y = (cy - h / 2).clamp(0, alto - h).toDouble();
  return Caja(x.round(), y.round(), (x + w).round(), (y + h).round());
}

Uint8List _recortarJpeg(img.Image foto, Caja caja, double aspecto) {
  final marco = encuadrar(caja, aspecto, foto.width, foto.height);
  var parte = img.copyCrop(foto, x: marco.l, y: marco.t, width: marco.ancho, height: marco.alto);
  if (m.max(parte.width, parte.height) > _ladoMaximo) {
    parte = parte.width >= parte.height
        ? img.copyResize(parte, width: _ladoMaximo, interpolation: img.Interpolation.average)
        : img.copyResize(parte, height: _ladoMaximo, interpolation: img.Interpolation.average);
  }
  return Uint8List.fromList(img.encodeJpg(parte, quality: 90));
}

RecorteFoto _analizar(_Pedido p) {
  final original = RecorteFoto(bytes: p.bytes, metodo: 'centro');
  final esperada = claseDeTipo[p.tipo];
  if (esperada == null) return original;
  final foto = _abrir(p.bytes);
  if (foto == null) return original;
  final alterna = !sinComparar.contains(p.tipo);
  var det = _detectar(foto, esperada, alterna, _limite);
  if (det == null && esperada == 'visor' && m.max(foto.width, foto.height) > _limiteVisor) {
    det = _detectar(foto, esperada, alterna, _limiteVisor);
  }
  if (det == null) return original;
  return RecorteFoto(
    bytes: _recortarJpeg(foto, det.caja, p.ancho / p.alto),
    metodo: 'equipo',
    clase: det.clase,
    otraClase: det.clase == esperada ? null : det.clase,
    caja: det.caja,
  );
}

RecorteFoto _conCaja(_Pedido p) {
  final foto = _abrir(p.bytes);
  if (foto == null) return RecorteFoto(bytes: p.bytes, metodo: 'centro');
  return RecorteFoto(
    bytes: _recortarJpeg(foto, p.caja!, p.ancho / p.alto),
    metodo: 'equipo',
    clase: p.tipo,
    caja: p.caja,
  );
}
