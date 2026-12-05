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

  /// Filtro rápido de la bandeja (los mismos de la web): todos, mios, sin_asignar, vencidos, alta.
  String filtro = 'todos';
  int? etiqueta;
  static const filtros = {
    'todos': <String, String>{},
    'mios': {'asignado': 'yo'},
    'sin_asignar': {'asignado': 'ninguno'},
    'vencidos': {'vencidos': '1'},
    'alta': {'prioridad': 'alta'},
  };
  Map<String, String> get _filtros => {...filtros[filtro]!, if (etiqueta != null) 'etiqueta': '$etiqueta'};

  /// Conversaciones marcadas (pulsación larga): la barra de arriba cambia a acciones en bloque.
  final Set<int> seleccion = {};
  bool get seleccionando => seleccion.isNotEmpty;

  void alternarSeleccion(int id) {
    seleccion.contains(id) ? seleccion.remove(id) : seleccion.add(id);
    notifyListeners();
  }

  void limpiarSeleccion() {
    seleccion.clear();
    notifyListeners();
  }

  Future<void> filtrar(String f, {int? etiqueta, bool quitarEtiqueta = false}) async {
    filtro = f;
    if (etiqueta != null) this.etiqueta = etiqueta;
    if (quitarEtiqueta) this.etiqueta = null;
    if (cuenta == null || carpeta == null) return;
    await abrir(cuenta!, carpeta!);
  }

  /// Archivar, eliminar, spam, mover… sobre las filas `ids`. Las que salen de la carpeta se quitan
  /// de la lista al instante; leído/no leído y fijar se reflejan sin recargar. Devuelve el texto del servidor.
  Future<String> accion(String accion, List<int> ids, {int? destino}) async {
    final texto = await api.accion(accion, hilos: ids, origen: carpeta?.id, destino: destino);
    seleccion.clear();
    if (accion == 'leido' || accion == 'no_leido') {
      for (var i = 0; i < filas.length; i++) {
        if (ids.contains(filas[i].id)) filas[i] = filas[i].leida(accion == 'leido');
      }
    } else if (accion == 'fijar' || accion == 'desfijar') {
      await _primeraPagina();
    } else {
      filas.removeWhere((f) => ids.contains(f.id));
      total = (total - ids.length).clamp(0, total);
    }
    notifyListeners();
    _refrescarContadores();
    return texto;
  }

  Future<void> _refrescarContadores() async {
    try {
      cuentas = await api.cuentas();
      cuenta = cuentas.where((c) => c.slug == cuenta?.slug).firstOrNull ?? cuenta;
      carpeta = cuenta?.carpetas.where((k) => k.id == carpeta?.id).firstOrNull ?? carpeta;
      notifyListeners();
    } on ApiError {
      // Los contadores se ponen al día en el próximo refresco.
    }
  }

  int get noLeidosTotal => cuentas.fold(0, (a, c) => a + c.noLeidos);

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
    if (c.slug != cuenta?.slug || k.id != carpeta?.id) seleccion.clear();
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
    final p = await api.hilos(cuenta!.slug, carpeta!.id, filtros: _filtros);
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
      final p = await api.hilos(cuenta!.slug, carpeta!.id, pagina: pagina + 1, filtros: _filtros);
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
