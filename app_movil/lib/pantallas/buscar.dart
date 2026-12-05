import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../formatos.dart';
import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'hilo.dart';

/// Buscar en mis cuentas: la misma búsqueda y los mismos filtros que la web (cuenta, carpeta,
/// remitente, fechas, adjuntos y su tipo, estado, etiqueta), de 20 en 20.
class PantallaBuscar extends StatefulWidget {
  const PantallaBuscar({super.key, this.cuentas = const []});
  final List<Cuenta> cuentas;

  @override
  State<PantallaBuscar> createState() => _PantallaBuscarState();
}

class _PantallaBuscarState extends State<PantallaBuscar> {
  final _q = TextEditingController();
  final _resultados = <ResultadoBusqueda>[];
  final _filtros = <String, String>{};
  int _pagina = 0, _total = 0;
  bool _hayMas = false, _cargando = false, _buscado = false;
  ApiError? _error;
  List<Etiqueta> _etiquetas = [];

  static const _carpetas = {
    'entrada': 'Entrada',
    'enviados': 'Enviados',
    'archivados': 'Archivados',
    'papelera': 'Papelera',
    'spam': 'No deseado',
  };
  static const _tipos = {'pdf': 'PDF', 'excel': 'Excel', 'word': 'Word', 'imagen': 'Imagen', 'cad': 'CAD', 'zip': 'Comprimido'};

  Future<void> _buscar({bool mas = false}) async {
    final q = _q.text.trim();
    if (q.isEmpty && _filtros.isEmpty) return;
    FocusScope.of(context).unfocus();
    setState(() {
      _cargando = true;
      _error = null;
      if (!mas) _resultados.clear();
    });
    try {
      final r = await context.correo.buscarCon({if (q.isNotEmpty) 'q': q, ..._filtros}, pagina: mas ? _pagina + 1 : 1);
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

  void _poner(String clave, String? valor) {
    setState(() => valor == null || valor.isEmpty ? _filtros.remove(clave) : _filtros[clave] = valor);
    _buscar();
  }

  Future<void> _elegir(String clave, String titulo, Map<String, String> opciones, IconData icono) async {
    final v = await elegirOpcion<String>(
      context,
      titulo: titulo,
      actual: _filtros[clave],
      opciones: [
        for (final e in opciones.entries) Opcion(e.key, e.value, icono),
        if (_filtros.containsKey(clave)) Opcion('', 'Cualquiera', Icons.close_rounded, color: context.col.suave),
      ],
    );
    if (v != null) _poner(clave, v);
  }

  Future<void> _fecha(String clave) async {
    final ahora = DateTime.now();
    final d = await showDatePicker(context: context, firstDate: DateTime(2015), lastDate: ahora, initialDate: ahora);
    if (d == null) return;
    _poner(clave, '${d.year}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}');
  }

  Future<void> _etiqueta() async {
    if (_etiquetas.isEmpty) {
      try {
        _etiquetas = await context.correo.etiquetas();
      } on ApiError catch (e) {
        if (mounted) avisar(context, e.mensaje, error: true);
        return;
      }
    }
    if (!mounted) return;
    await _elegir('etiqueta', 'Etiqueta', {for (final e in _etiquetas) '${e.id}': e.nombre}, Icons.sell_rounded);
  }

  Widget _chip(String clave, String texto, IconData icono, VoidCallback alPulsar, {String? valor}) {
    final c = context.col;
    final activo = _filtros.containsKey(clave);
    return Padding(
      padding: const EdgeInsets.only(right: 8),
      child: FilterChip(
        avatar: Icon(icono, size: 17, color: activo ? c.acento : c.suave),
        showCheckmark: false,
        selected: activo,
        label: Text(activo ? (valor ?? _filtros[clave]!) : texto),
        onSelected: (_) => activo ? _poner(clave, null) : alPulsar(),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final f = _filtros;
    return Scaffold(
      appBar: AppBar(
        titleSpacing: 0,
        title: TextField(
          controller: _q,
          autofocus: true,
          textInputAction: TextInputAction.search,
          onSubmitted: (_) => _buscar(),
          decoration: InputDecoration(
            hintText: 'Buscar en el correo',
            prefixIcon: const Icon(Icons.search_rounded),
            suffixIcon: IconButton(tooltip: 'Buscar', onPressed: _buscar, icon: const Icon(Icons.arrow_forward_rounded)),
          ),
        ),
        actions: const [SizedBox(width: 12)],
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(52),
          child: SizedBox(
            height: 52,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.fromLTRB(12, 6, 12, 6),
              children: [
                if (widget.cuentas.length > 1)
                  _chip(
                    'cuenta',
                    'Cuenta',
                    Icons.alternate_email_rounded,
                    () => _elegir('cuenta', 'Cuenta', {
                      for (final k in widget.cuentas) k.slug: k.direccion,
                    }, Icons.alternate_email_rounded),
                  ),
                _chip(
                  'carpeta',
                  'Carpeta',
                  Icons.folder_rounded,
                  () => _elegir('carpeta', 'Carpeta', _carpetas, Icons.folder_rounded),
                  valor: _carpetas[f['carpeta']],
                ),
                _chip('adjunto', 'Con adjuntos', Icons.attach_file_rounded, () => _poner('adjunto', '1'), valor: 'Con adjuntos'),
                _chip(
                  'tipo_archivo',
                  'Tipo de archivo',
                  Icons.description_rounded,
                  () => _elegir('tipo_archivo', 'Tipo de archivo', _tipos, Icons.description_rounded),
                  valor: _tipos[f['tipo_archivo']],
                ),
                _chip('desde', 'Desde', Icons.event_rounded, () => _fecha('desde'), valor: 'Desde ${f['desde']}'),
                _chip('hasta', 'Hasta', Icons.event_available_rounded, () => _fecha('hasta'), valor: 'Hasta ${f['hasta']}'),
                _chip(
                  'estado',
                  'Estado',
                  Icons.flag_rounded,
                  () => _elegir('estado', 'Estado', Asignacion.estados, Icons.flag_rounded),
                  valor: Asignacion.estados[f['estado']],
                ),
                _chip(
                  'responsable',
                  'Sin responsable',
                  Icons.person_off_rounded,
                  () => _poner('responsable', 'ninguno'),
                  valor: 'Sin responsable',
                ),
                _chip(
                  'etiqueta',
                  'Etiqueta',
                  Icons.sell_rounded,
                  _etiqueta,
                  valor: _etiquetas.where((e) => '${e.id}' == f['etiqueta']).firstOrNull?.nombre,
                ),
              ],
            ),
          ),
        ),
      ),
      body: Builder(
        builder: (_) {
          if (_error != null && _resultados.isEmpty) {
            return Vacio(icono: Icons.error_outline_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _buscar);
          }
          if (_cargando && _resultados.isEmpty) return const EsqueletoBandeja(filas: 5);
          if (!_buscado) {
            return const Vacio(
              icono: Icons.manage_search_rounded,
              titulo: 'Busca por asunto, texto, remitente o adjunto',
              texto: 'O usa los filtros de arriba. Solo en tus cuentas.',
            );
          }
          if (_resultados.isEmpty) return const Vacio(icono: Icons.search_off_rounded, titulo: 'Sin resultados');
          return ListView.builder(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 24),
            itemCount: _resultados.length + 1,
            itemBuilder: (_, i) {
              if (i == _resultados.length) {
                return Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    children: [
                      Text('Mostrando 1–${_resultados.length} de $_total', style: TextStyle(fontSize: 12.5, color: c.suave)),
                      if (_hayMas) ...[
                        const SizedBox(height: 10),
                        FilledButton.tonalIcon(
                          onPressed: _cargando ? null : () => _buscar(mas: true),
                          icon: const Icon(Icons.expand_more_rounded),
                          label: Text(_cargando ? 'Cargando…' : 'Cargar más'),
                        ),
                      ],
                    ],
                  ),
                );
              }
              final r = _resultados[i];
              return Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Card(
                  child: ListTile(
                    contentPadding: const EdgeInsets.fromLTRB(14, 6, 14, 6),
                    leading: Avatar(r.de),
                    title: Row(
                      children: [
                        Expanded(
                          child: Text(
                            r.de.visible,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(fontWeight: r.leido ? FontWeight.w500 : FontWeight.w800),
                          ),
                        ),
                        if (r.adjuntos) Icon(Icons.attach_file_rounded, size: 15, color: c.suave),
                        Text(fechaCorta(r.fecha), style: TextStyle(fontSize: 12, color: c.suave)),
                      ],
                    ),
                    subtitle: Text('${r.asunto}\n${r.extracto}', maxLines: 2, overflow: TextOverflow.ellipsis),
                    isThreeLine: true,
                    onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => PantallaHilo(hiloId: r.hiloId))),
                  ),
                ),
              );
            },
          );
        },
      ),
    );
  }
}
