import 'package:flutter/foundation.dart';

import '../api/cliente.dart';
import '../api/correo_api.dart';
import '../modelos/correo.dart';

/// Estado de la bandeja: cuentas, carpeta elegida y páginas de 20 que se van sumando
/// con «Cargar más» (sin scroll infinito; Decisión Gerente 2026-12-03).
class BandejaEstado extends ChangeNotifier {
  BandejaEstado(this.api);
  final CorreoApi api;

  List<Cuenta> cuentas = [];
  Cuenta? cuenta;
  Carpeta? carpeta;
  final List<FilaHilo> filas = [];
  int pagina = 0, total = 0;
  bool hayMas = false;
  bool cargando = false, cargandoMas = false;
  ApiError? error;

  /// «Mostrando 1–20 de 143»
  String get mostrando => filas.isEmpty ? '' : 'Mostrando 1–${filas.length} de $total';

  Future<void> iniciar() async {
    cargando = true;
    error = null;
    notifyListeners();
    try {
      cuentas = await api.cuentas();
      if (cuentas.isEmpty) {
        cuenta = null;
        carpeta = null;
        filas.clear();
        cargando = false;
        notifyListeners();
        return;
      }
      // Conserva la carpeta abierta si sigue existiendo.
      cuenta = cuentas.where((c) => c.slug == cuenta?.slug).firstOrNull ?? cuentas.first;
      carpeta = cuenta!.carpetas.where((k) => k.id == carpeta?.id).firstOrNull ?? cuenta!.entrada;
      await _primeraPagina();
    } on ApiError catch (e) {
      error = e;
      cargando = false;
      notifyListeners();
    }
  }

  Future<void> abrir(Cuenta c, Carpeta k) async {
    cuenta = c;
    carpeta = k;
    filas.clear();
    cargando = true;
    error = null;
    notifyListeners();
    try {
      await _primeraPagina();
    } on ApiError catch (e) {
      error = e;
      cargando = false;
      notifyListeners();
    }
  }

  /// Deslizar hacia abajo: vuelve a la página 1 y refresca los contadores.
  Future<void> refrescar() => iniciar();

  Future<void> _primeraPagina() async {
    final p = await api.hilos(cuenta!.slug, carpeta!.id);
    filas
      ..clear()
      ..addAll(p.resultados);
    _aplicar(p);
    cargando = false;
    notifyListeners();
  }

  Future<void> cargarMas() async {
    if (!hayMas || cargandoMas) return;
    cargandoMas = true;
    notifyListeners();
    try {
      final p = await api.hilos(cuenta!.slug, carpeta!.id, pagina: pagina + 1);
      // Si entró correo nuevo entre páginas, una fila puede repetirse: se salta.
      final vistos = filas.map((f) => f.id).toSet();
      filas.addAll(p.resultados.where((f) => !vistos.contains(f.id)));
      _aplicar(p);
    } on ApiError catch (e) {
      error = e;
    } finally {
      cargandoMas = false;
      notifyListeners();
    }
  }

  void _aplicar(PaginaHilos p) {
    pagina = p.pagina;
    total = p.total;
    hayMas = p.hayMas;
  }

  /// Al volver de leer un hilo: se ve leído sin recargar.
  void marcarLeida(int hiloId) {
    final i = filas.indexWhere((f) => f.id == hiloId);
    if (i >= 0 && filas[i].noLeido) {
      filas[i] = filas[i].leida();
      notifyListeners();
    }
  }
}
