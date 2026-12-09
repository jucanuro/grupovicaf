import '../modelos/dashboard.dart';
import 'cliente.dart';

/// Llamadas del LIMS (api/dashboard.py y, después, muestras). Sin reglas propias: todo sale del servidor.
class LimsApi {
  LimsApi(this.c);
  final ApiCliente c;

  /// [periodo]: mes, 6m, 12m o rango (con [desde] y [hasta]).
  Future<Dashboard> dashboard({String periodo = '6m', DateTime? desde, DateTime? hasta}) async {
    String fecha(DateTime d) => d.toIso8601String().substring(0, 10);
    final query = {
      'periodo': periodo,
      if (periodo == 'rango' && desde != null) 'desde': fecha(desde),
      if (periodo == 'rango' && hasta != null) 'hasta': fecha(hasta),
    };
    return Dashboard.json(await c.get('lims/dashboard/', query: query) as Map<String, dynamic>);
  }
}
