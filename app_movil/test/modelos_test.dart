import 'package:flutter_test/flutter_test.dart';
import 'package:vicaf/formatos.dart';
import 'package:vicaf/modelos/correo.dart';

import 'datos.dart';

void main() {
  test('cuentas, carpetas y bandeja de entrada', () {
    final c = Cuenta.json(cuentas().first);
    expect(c.puedeGestionar, isTrue);
    expect(c.entrada!.id, 11);
    expect(c.carpetas.length, 2);
  });

  test('página de hilos', () {
    final p = PaginaHilos.json(pagina(1));
    expect(p.resultados.length, 20);
    expect(p.hayMas, isTrue);
    expect(p.resultados.first.noLeido, isTrue);
    expect(p.resultados.first.de.iniciales, 'ON');
    expect(p.resultados.first.leida().noLeido, isFalse);
  });

  test('hilo con mensajes, avisos y adjuntos', () {
    final h = Hilo.json(hilo());
    final m = h.mensajes.single;
    expect(m.sinVerificar, isTrue);
    expect(m.imagenesBloqueadas, isTrue);
    expect(m.cc.single.nombre, 'Ing. Pérez');
    expect(m.adjuntos.single.nombre, 'planos.pdf');
    expect(h.conAsignacion(null).asignacion, isNull);
  });

  test('iniciales', () {
    expect(const Persona(nombre: 'Raquel Cueva', correo: 'r@x.com').iniciales, 'RC');
    expect(const Persona(nombre: '', correo: 'frank@x.com').iniciales, 'F');
    expect(const Persona(nombre: '"Ñique, Ana"', correo: 'a@x.com').iniciales, 'ÑA');
  });

  test('fechas y tamaños', () {
    final ahora = DateTime(2026, 12, 3, 18);
    expect(fechaCorta(DateTime(2026, 12, 3, 9, 5), ahora: ahora), '09:05');
    expect(fechaCorta(DateTime(2026, 12, 2, 9), ahora: ahora), 'Ayer');
    expect(fechaCorta(DateTime(2026, 9, 15), ahora: ahora), '15 set');
    expect(fechaCorta(DateTime(2025, 1, 4), ahora: ahora), '04/01/25');
    expect(tamano(245760), '240 KB');
    expect(tamano(3 * 1024 * 1024 + 300000), '3,3 MB');
    expect(correos('a@x.com, B@y.pe;c@z.com '), ['a@x.com', 'b@y.pe', 'c@z.com']);
    expect(correoValido('obra@cliente.example'), isTrue);
    expect(correoValido('obra@'), isFalse);
  });
}
