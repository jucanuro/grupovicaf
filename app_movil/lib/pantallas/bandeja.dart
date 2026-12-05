import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import '../widgets/fila_hilo.dart';
import 'bandeja_estado.dart';
import 'buscar.dart';
import 'hilo.dart';
import 'redactar.dart';

const iconosCarpeta = {
  'entrada': Icons.inbox_rounded,
  'salida': Icons.outbox_rounded,
  'enviados': Icons.send_rounded,
  'borradores': Icons.edit_note_rounded,
  'archivados': Icons.archive_rounded,
  'spam': Icons.report_rounded,
  'papelera': Icons.delete_rounded,
  'personal': Icons.folder_rounded,
};

/// Bandeja: buscador tipo píldora, filtros rápidos, lista con deslizar y selección múltiple.
class PantallaBandeja extends StatefulWidget {
  const PantallaBandeja({super.key, this.estado});

  /// Si la crea el inicio (para el contador de no leídos de la barra); si no, la crea aquí.
  final BandejaEstado? estado;

  @override
  State<PantallaBandeja> createState() => _PantallaBandejaState();
}

class _PantallaBandejaState extends State<PantallaBandeja> {
  BandejaEstado? _e;
  bool _propio = false;
  final _andamio = GlobalKey<ScaffoldState>();
  List<Etiqueta> _etiquetas = [];

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_e == null) {
      _e = widget.estado;
      if (_e == null) {
        _propio = true;
        _e = BandejaEstado(context.correo)..iniciar();
      }
    }
  }

  @override
  void dispose() {
    if (_propio) _e?.dispose();
    super.dispose();
  }

  bool get _gestiona => _e?.cuenta?.puedeGestionar ?? false;

  Future<void> _abrirHilo(FilaHilo f) async {
    final e = _e!;
    if (e.seleccionando) {
      e.alternarSeleccion(f.id);
      return;
    }
    if (f.borrador) {
      await _redactar(borrador: f.mensajeId);
      return;
    }
    e.marcarLeida(f.id);
    final cambio = await Navigator.push<bool>(
      context,
      MaterialPageRoute(
        builder: (_) => PantallaHilo(hiloId: f.id, carpetaId: e.carpeta?.id),
      ),
    );
    if (cambio == true && mounted) e.refrescar();
  }

  Future<void> _redactar({int? borrador}) async {
    final e = _e!;
    final cuenta = e.cuenta;
    if (cuenta == null) return;
    final enviado = await Navigator.push<bool>(
      context,
      MaterialPageRoute(
        builder: (_) =>
            PantallaRedactar(cuentas: e.cuentas.where((c) => c.puedeGestionar).toList(), cuenta: cuenta, borradorId: borrador),
      ),
    );
    if (!mounted) return;
    if (enviado == true) avisar(context, 'Enviando… queda en la Bandeja de salida hasta que salga.');
    e.refrescar();
  }

  Future<void> _accion(String accion, List<int> ids, {int? destino}) async {
    try {
      final texto = await _e!.accion(accion, ids, destino: destino);
      if (mounted) avisar(context, texto);
    } on ApiError catch (err) {
      if (mounted) avisar(context, err.mensaje, error: true);
    }
  }

  Future<bool> _deslizar(FilaHilo f, String accion) async {
    if (accion == 'eliminar' && _e!.carpeta?.tipo == 'papelera') {
      final ok = await confirmar(
        context,
        '¿Eliminar definitivamente?',
        texto: 'No se puede deshacer.',
        si: 'Eliminar',
        peligro: true,
      );
      if (!ok) return false;
    }
    await _accion(accion, [f.id]);
    return false; // la lista ya la quitó el estado
  }

  Future<void> _mas() async {
    final e = _e!;
    final ids = e.seleccion.toList();
    final tipo = e.carpeta?.tipo;
    final v = await elegirOpcion<String>(
      context,
      titulo: '${ids.length} seleccionada${ids.length == 1 ? '' : 's'}',
      opciones: [
        const Opcion('no_leido', 'Marcar como no leído', Icons.mark_email_unread_rounded),
        const Opcion('fijar', 'Fijar arriba', Icons.push_pin_rounded),
        const Opcion('desfijar', 'Quitar de fijadas', Icons.push_pin_outlined),
        if (tipo == 'spam')
          const Opcion('no_spam', 'No es correo no deseado', Icons.mark_email_read_rounded)
        else
          Opcion('spam', 'Marcar como no deseado', Icons.report_rounded, color: context.col.alerta),
        const Opcion('mover', 'Mover a…', Icons.drive_file_move_rounded),
      ],
    );
    if (v == null || !mounted) return;
    if (v == 'mover') {
      final destino = await _elegirCarpeta();
      if (destino != null) await _accion('mover', ids, destino: destino);
    } else {
      await _accion(v, ids);
    }
  }

  Future<int?> _elegirCarpeta() {
    final cuenta = _e!.cuenta!;
    return elegirOpcion<int>(
      context,
      titulo: 'Mover a',
      opciones: [
        for (final k in cuenta.carpetas.where((k) => !['salida', 'borradores'].contains(k.tipo) && k.id != _e!.carpeta?.id))
          Opcion(k.id, k.nombre, iconosCarpeta[k.tipo] ?? Icons.folder_rounded),
      ],
    );
  }

  static const _nombresFiltro = {
    'mios': 'Míos',
    'sin_asignar': 'Sin asignar',
    'vencidos': 'Vencidos',
    'alta': 'Prioridad alta',
  };

  int _activos(BandejaEstado e) => (e.filtro != 'todos' ? 1 : 0) + (e.etiqueta != null ? 1 : 0);

  /// Hoja con todos los filtros a la vista (en lugar de una fila que se desliza).
  Future<void> _filtros() async {
    final e = _e!;
    if (_etiquetas.isEmpty) {
      try {
        _etiquetas = await context.correo.etiquetas();
      } on ApiError catch (err) {
        if (mounted) avisar(context, err.mensaje, error: true);
      }
    }
    if (!mounted) return;
    var filtro = e.filtro;
    int? etiqueta = e.etiqueta;
    const opciones = [
      ('todos', 'Todos', Icons.all_inbox_rounded),
      ('mios', 'Míos', Icons.person_rounded),
      ('sin_asignar', 'Sin asignar', Icons.person_off_rounded),
      ('vencidos', 'Vencidos', Icons.alarm_rounded),
      ('alta', 'Prioridad alta', Icons.keyboard_double_arrow_up_rounded),
    ];
    final aplicar = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) {
          final c = ctx.col;
          Widget titulo(String t) => Padding(
                padding: const EdgeInsets.only(top: 18, bottom: 8),
                child: Text(t, style: TextStyle(fontWeight: FontWeight.w700, color: c.suave, fontSize: 13, letterSpacing: .3)),
              );
          return SafeArea(
            child: ConstrainedBox(
              constraints: BoxConstraints(maxHeight: MediaQuery.of(ctx).size.height * .85),
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
                child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('Filtros', style: Theme.of(ctx).textTheme.titleLarge),
                  titulo('MOSTRAR'),
                  Wrap(spacing: 8, runSpacing: 8, children: [
                    for (final (clave, texto, icono) in opciones)
                      ChoiceChip(
                        avatar: Icon(icono, size: 18, color: filtro == clave ? c.acento : c.suave),
                        showCheckmark: false,
                        label: Text(texto),
                        selected: filtro == clave,
                        onSelected: (_) => set(() => filtro = clave),
                      ),
                  ]),
                  if (_etiquetas.isNotEmpty) ...[
                    titulo('ETIQUETA'),
                    Wrap(spacing: 8, runSpacing: 8, children: [
                      for (final t in _etiquetas)
                        ChoiceChip(
                          avatar: CircleAvatar(backgroundColor: Color(t.argb), radius: 6),
                          showCheckmark: false,
                          label: Text(t.nombre),
                          selected: etiqueta == t.id,
                          onSelected: (s) => set(() => etiqueta = s ? t.id : null),
                        ),
                    ]),
                  ],
                  const SizedBox(height: 22),
                  Row(children: [
                    TextButton(
                      onPressed: filtro == 'todos' && etiqueta == null
                          ? null
                          : () => set(() {
                                filtro = 'todos';
                                etiqueta = null;
                              }),
                      child: const Text('Limpiar'),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: BotonDegradado(texto: 'Ver resultados', icono: Icons.check_rounded, alPulsar: () => Navigator.pop(ctx, true)),
                    ),
                  ]),
                ]),
              ),
            ),
          );
        },
      ),
    );
    if (aplicar != true) return;
    await e.filtrar(filtro, etiqueta: etiqueta, quitarEtiqueta: etiqueta == null);
  }

  @override
  Widget build(BuildContext context) {
    final e = _e!;
    return ListenableBuilder(
      listenable: e,
      builder: (context, _) {
        return PopScope(
          canPop: !e.seleccionando,
          onPopInvokedWithResult: (hecho, _) {
            if (!hecho) e.limpiarSeleccion();
          },
          child: Scaffold(
            key: _andamio,
            drawer: _Cajon(estado: e),
            appBar: e.seleccionando ? _barraSeleccion(e) : null,
            floatingActionButton: _gestiona && !e.seleccionando
                ? BotonDegradado(texto: 'Redactar', icono: Icons.edit_rounded, alPulsar: _redactar)
                : null,
            body: SafeArea(
              bottom: false,
              child: Column(
                children: [
                  if (!e.seleccionando) _cabecera(e),
                  Expanded(child: _cuerpo(e)),
                ],
              ),
            ),
          ),
        );
      },
    );
  }

  PreferredSizeWidget _barraSeleccion(BandejaEstado e) {
    final ids = e.seleccion.toList();
    final c = context.col;
    return AppBar(
      backgroundColor: c.acentoSuave,
      leading: IconButton(tooltip: 'Cancelar', icon: const Icon(Icons.close_rounded), onPressed: e.limpiarSeleccion),
      title: Text('${ids.length}'),
      actions: [
        IconButton(tooltip: 'Archivar', icon: const Icon(Icons.archive_rounded), onPressed: () => _accion('archivar', ids)),
        IconButton(tooltip: 'Eliminar', icon: const Icon(Icons.delete_rounded), onPressed: () => _accion('eliminar', ids)),
        IconButton(
          tooltip: 'Marcar como leído',
          icon: const Icon(Icons.mark_email_read_rounded),
          onPressed: () => _accion('leido', ids),
        ),
        IconButton(tooltip: 'Más acciones', icon: const Icon(Icons.more_vert_rounded), onPressed: _mas),
      ],
    );
  }

  Widget _cabecera(BandejaEstado e) {
    final c = context.col;
    final cuenta = e.cuenta;
    final usuario = context.sesion.usuario;
    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // Buscador tipo píldora con el menú y la cuenta
          Material(
            color: c.superficie,
            elevation: 0,
            shape: StadiumBorder(side: BorderSide(color: c.borde)),
            child: InkWell(
              customBorder: const StadiumBorder(),
              onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => PantallaBuscar(cuentas: e.cuentas))),
              child: SizedBox(
                height: 52,
                child: Row(
                  children: [
                    IconButton(
                      tooltip: 'Menú',
                      icon: const Icon(Icons.menu_rounded),
                      onPressed: () => _andamio.currentState?.openDrawer(),
                    ),
                    Expanded(
                      child: Text('Buscar en el correo', style: TextStyle(color: c.suave, fontSize: 15)),
                    ),
                    Icon(Icons.search_rounded, color: c.suave),
                    const SizedBox(width: 8),
                    Padding(
                      padding: const EdgeInsets.only(right: 6),
                      child: Avatar(Persona(nombre: usuario?.nombreCompleto ?? '', correo: usuario?.email ?? 'yo'), tamano: 36),
                    ),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 14),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 6),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(e.carpeta?.nombre ?? 'Correo', style: Theme.of(context).textTheme.headlineSmall),
                      if (cuenta != null)
                        Padding(
                          padding: const EdgeInsets.only(top: 2),
                          child: Row(
                            children: [
                              Flexible(
                                child: Text(
                                  cuenta.direccion,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(fontSize: 13, color: c.suave),
                                ),
                              ),
                              if (!cuenta.puedeGestionar) ...[const SizedBox(width: 6), Chip2('Solo lectura', color: c.suave)],
                            ],
                          ),
                        ),
                    ],
                  ),
                ),
                if ((e.carpeta?.noLeidos ?? 0) > 0)
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                    decoration: BoxDecoration(gradient: c.degradado, borderRadius: BorderRadius.circular(999)),
                    child: Text(
                      '${e.carpeta!.noLeidos} sin leer',
                      style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700, fontSize: 12),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(height: 10),
          Row(children: [
            Badge(
              isLabelVisible: _activos(e) > 0,
              label: Text('${_activos(e)}'),
              child: FilledButton.tonalIcon(
                onPressed: _filtros,
                icon: const Icon(Icons.tune_rounded, size: 19),
                label: const Text('Filtros'),
                style: FilledButton.styleFrom(minimumSize: const Size(0, 42), padding: const EdgeInsets.symmetric(horizontal: 16)),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: SizedBox(
                height: 36,
                child: ListView(scrollDirection: Axis.horizontal, children: [
                  if (e.filtro != 'todos')
                    Padding(
                      padding: const EdgeInsets.only(right: 6),
                      child: InputChip(label: Text(_nombresFiltro[e.filtro] ?? e.filtro), onDeleted: () => e.filtrar('todos')),
                    ),
                  if (e.etiqueta != null)
                    InputChip(
                      avatar: const Icon(Icons.sell_rounded, size: 16),
                      label: Text(_etiquetas.where((t) => t.id == e.etiqueta).firstOrNull?.nombre ?? 'Etiqueta'),
                      onDeleted: () => e.filtrar(e.filtro, quitarEtiqueta: true),
                    ),
                ]),
              ),
            ),
          ]),
          const SizedBox(height: 4),
        ],
      ),
    );
  }

  Widget _cuerpo(BandejaEstado e) {
    if (e.cargando && e.filas.isEmpty) return const EsqueletoBandeja();
    if (e.error != null && e.filas.isEmpty) {
      return Vacio(
        icono: e.error!.sinConexion ? Icons.wifi_off_rounded : Icons.error_outline_rounded,
        titulo: e.error!.mensaje,
        accion: 'Reintentar',
        alPulsar: e.iniciar,
      );
    }
    if (e.cuentas.isEmpty) {
      return const Vacio(
        icono: Icons.mark_email_unread_rounded,
        titulo: 'No tienes cuentas de correo',
        texto: 'Pide acceso a una cuenta al administrador del correo.',
      );
    }
    final filtrado = e.filtro != 'todos' || e.etiqueta != null;
    return RefreshIndicator(
      onRefresh: e.refrescar,
      child: e.filas.isEmpty
          ? ListView(
              children: [
                const SizedBox(height: 60),
                Vacio(
                  icono: filtrado ? Icons.filter_alt_rounded : (iconosCarpeta[e.carpeta?.tipo] ?? Icons.folder_rounded),
                  titulo: filtrado
                      ? 'Nada con este filtro'
                      : e.carpeta?.tipo == 'entrada'
                      ? 'Estás al día'
                      : 'No hay correos aquí',
                  texto: filtrado ? null : (e.carpeta?.tipo == 'entrada' ? 'No hay correos en la bandeja de entrada.' : null),
                  accion: filtrado ? 'Ver todos' : null,
                  alPulsar: filtrado ? () => e.filtrar('todos', quitarEtiqueta: true) : null,
                ),
              ],
            )
          : ListView.builder(
              key: const Key('lista-correos'),
              padding: const EdgeInsets.only(top: 4, bottom: 110),
              itemCount: e.filas.length + 1,
              itemBuilder: (_, i) {
                if (i < e.filas.length) {
                  final f = e.filas[i];
                  return FilaHiloWidget(
                    fila: f,
                    marcada: e.seleccion.contains(f.id),
                    alPulsar: () => _abrirHilo(f),
                    alMantener: _gestiona && !f.borrador ? () => e.alternarSeleccion(f.id) : null,
                    alDeslizar: _gestiona && !e.seleccionando && !f.borrador ? (a) => _deslizar(f, a) : null,
                  );
                }
                return _Pie(estado: e);
              },
            ),
    );
  }
}

/// «Mostrando 1–20 de N» y el botón «Cargar más».
class _Pie extends StatelessWidget {
  const _Pie({required this.estado});
  final BandejaEstado estado;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final e = estado;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
      child: Column(
        children: [
          Text(e.mostrando, style: TextStyle(fontSize: 12.5, color: c.suave)),
          if (e.hayMas) ...[
            const SizedBox(height: 10),
            FilledButton.tonalIcon(
              onPressed: e.cargandoMas ? null : e.cargarMas,
              icon: e.cargandoMas
                  ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.expand_more_rounded),
              label: Text(e.cargandoMas ? 'Cargando…' : 'Cargar más'),
              style: FilledButton.styleFrom(minimumSize: const Size(200, 46)),
            ),
          ],
        ],
      ),
    );
  }
}

/// Cuentas (personales primero) y sus carpetas con contador; carpetas personales nuevas.
class _Cajon extends StatelessWidget {
  const _Cajon({required this.estado});
  final BandejaEstado estado;

  Future<void> _nuevaCarpeta(BuildContext context, Cuenta cuenta) async {
    final correo = context.correo;
    final nombre = await pedirTexto(context, 'Nueva carpeta', ayuda: 'Nombre de la carpeta', si: 'Crear');
    if (nombre == null || !context.mounted) return;
    try {
      await correo.crearCarpeta(cuenta.slug, nombre);
      await estado.iniciar();
      if (context.mounted) avisar(context, 'Carpeta «$nombre» creada.');
    } on ApiError catch (e) {
      if (context.mounted) avisar(context, e.mensaje, error: true);
    }
  }

  Future<void> _eliminarCarpeta(BuildContext context, Cuenta cuenta, Carpeta k) async {
    final correo = context.correo;
    final ok = await confirmar(
      context,
      '¿Eliminar «${k.nombre}»?',
      texto: 'Sus correos vuelven a la bandeja de entrada.',
      si: 'Eliminar',
      peligro: true,
    );
    if (!ok || !context.mounted) return;
    try {
      await correo.eliminarCarpeta(cuenta.slug, k.id);
      if (estado.carpeta?.id == k.id && cuenta.entrada != null) await estado.abrir(cuenta, cuenta.entrada!);
      await estado.iniciar();
    } on ApiError catch (e) {
      if (context.mounted) avisar(context, e.mensaje, error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final usuario = context.sesion.usuario;
    return Drawer(
      child: SafeArea(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(12, 12, 12, 24),
          children: [
            Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(gradient: c.degradado, borderRadius: BorderRadius.circular(22)),
              child: Row(
                children: [
                  Container(
                    width: 44,
                    height: 44,
                    alignment: Alignment.center,
                    decoration: BoxDecoration(
                      color: Colors.white.withValues(alpha: .18),
                      borderRadius: BorderRadius.circular(14),
                    ),
                    child: const Icon(Icons.mail_rounded, color: Colors.white),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          'Correo VICAF',
                          style: TextStyle(color: Colors.white, fontSize: 17, fontWeight: FontWeight.w800),
                        ),
                        Text(
                          usuario?.nombreCompleto.isNotEmpty == true ? usuario!.nombreCompleto : (usuario?.username ?? ''),
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(color: Colors.white.withValues(alpha: .85), fontSize: 13),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
            for (final cuenta in estado.cuentas) ...[
              Padding(
                padding: const EdgeInsets.fromLTRB(10, 20, 6, 6),
                child: Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            cuenta.nombre,
                            style: TextStyle(fontSize: 14, fontWeight: FontWeight.w700, color: c.texto),
                          ),
                          Text(
                            cuenta.direccion,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(fontSize: 12, color: c.suave),
                          ),
                        ],
                      ),
                    ),
                    Chip2(switch (cuenta.rol) {
                      'administra' => 'Administra',
                      'gestiona' => 'Gestiona',
                      _ => 'Solo lectura',
                    }, color: cuenta.puedeGestionar ? c.acento : c.suave),
                  ],
                ),
              ),
              for (final k in cuenta.carpetas)
                ListTile(
                  dense: true,
                  visualDensity: const VisualDensity(vertical: -1),
                  leading: Icon(iconosCarpeta[k.tipo] ?? Icons.folder_rounded),
                  title: Text(k.nombre, style: const TextStyle(fontSize: 14.5, fontWeight: FontWeight.w500)),
                  trailing: k.contador > 0
                      ? Container(
                          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                          decoration: BoxDecoration(
                            color: k.noLeidos > 0 ? c.acento : c.superficie2,
                            borderRadius: BorderRadius.circular(999),
                          ),
                          child: Text(
                            '${k.contador}',
                            style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w700,
                              color: k.noLeidos > 0 ? Colors.white : c.suave,
                            ),
                          ),
                        )
                      : null,
                  selected: estado.cuenta?.slug == cuenta.slug && estado.carpeta?.id == k.id,
                  onTap: () {
                    Navigator.pop(context);
                    estado.abrir(cuenta, k);
                  },
                  onLongPress: k.tipo == 'personal' && cuenta.puedeGestionar ? () => _eliminarCarpeta(context, cuenta, k) : null,
                ),
              if (cuenta.puedeGestionar)
                ListTile(
                  dense: true,
                  leading: Icon(Icons.create_new_folder_rounded, color: c.acento),
                  title: Text(
                    'Nueva carpeta',
                    style: TextStyle(color: c.acento, fontWeight: FontWeight.w600),
                  ),
                  onTap: () => _nuevaCarpeta(context, cuenta),
                ),
            ],
          ],
        ),
      ),
    );
  }
}
