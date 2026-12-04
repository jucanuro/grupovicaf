import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../formatos.dart';
import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'hilo.dart';

/// Buscar en mis cuentas (HU-APP-08): la misma búsqueda que la web, de 20 en 20.
class PantallaBuscar extends StatefulWidget {
  const PantallaBuscar({super.key});

  @override
  State<PantallaBuscar> createState() => _PantallaBuscarState();
}

class _PantallaBuscarState extends State<PantallaBuscar> {
  final _q = TextEditingController();
  final _resultados = <ResultadoBusqueda>[];
  int _pagina = 0, _total = 0;
  bool _hayMas = false, _cargando = false, _buscado = false;
  ApiError? _error;

  Future<void> _buscar({bool mas = false}) async {
    final q = _q.text.trim();
    if (q.isEmpty) return;
    setState(() {
      _cargando = true;
      _error = null;
      if (!mas) _resultados.clear();
    });
    try {
      final r = await context.correo.buscar(q, pagina: mas ? _pagina + 1 : 1);
      if (!mounted) return;
      setState(() {
        _pagina = mas ? _pagina + 1 : 1;
        _total = r.total;
        _hayMas = r.hayMas;
        _resultados.addAll(r.resultados);
        _buscado = true;
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _cargando = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Scaffold(
      appBar: AppBar(
        titleSpacing: 0,
        title: TextField(
          controller: _q,
          autofocus: true,
          textInputAction: TextInputAction.search,
          onSubmitted: (_) => _buscar(),
          decoration: const InputDecoration(border: InputBorder.none, hintText: 'Buscar en el correo'),
        ),
        actions: [IconButton(tooltip: 'Buscar', onPressed: _buscar, icon: const Icon(Icons.search))],
      ),
      body: Builder(builder: (_) {
        if (_error != null && _resultados.isEmpty) {
          return Vacio(icono: Icons.error_outline, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _buscar);
        }
        if (_cargando && _resultados.isEmpty) return const EsqueletoBandeja(filas: 5);
        if (!_buscado) {
          return const Vacio(
            icono: Icons.manage_search,
            titulo: 'Busca por asunto, texto, remitente o nombre de adjunto',
            texto: 'Solo en tus cuentas. Papelera y No deseado no entran.',
          );
        }
        if (_resultados.isEmpty) return const Vacio(icono: Icons.search_off, titulo: 'Sin resultados');
        return ListView.separated(
          itemCount: _resultados.length + 1,
          separatorBuilder: (_, _) => Divider(height: 1, indent: 68, color: c.borde),
          itemBuilder: (_, i) {
            if (i == _resultados.length) {
              return Padding(
                padding: const EdgeInsets.all(16),
                child: Column(children: [
                  Text('Mostrando 1–${_resultados.length} de $_total',
                      style: TextStyle(fontSize: 12.5, color: c.suave)),
                  if (_hayMas) ...[
                    const SizedBox(height: 10),
                    OutlinedButton(
                      onPressed: _cargando ? null : () => _buscar(mas: true),
                      child: Text(_cargando ? 'Cargando…' : 'Cargar más'),
                    ),
                  ],
                ]),
              );
            }
            final r = _resultados[i];
            return ListTile(
              minTileHeight: 56,
              leading: Avatar(r.de),
              title: Row(children: [
                Expanded(
                  child: Text(r.de.visible, maxLines: 1, overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontWeight: r.leido ? FontWeight.w500 : FontWeight.w700)),
                ),
                Text(fechaCorta(r.fecha), style: TextStyle(fontSize: 12, color: c.suave)),
              ]),
              subtitle: Text('${r.asunto}\n${r.extracto}', maxLines: 2, overflow: TextOverflow.ellipsis),
              isThreeLine: true,
              onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => PantallaHilo(hiloId: r.hiloId))),
            );
          },
        );
      }),
    );
  }
}
