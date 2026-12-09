import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import '../widgets/fila_hilo.dart';
import '../widgets/marca.dart';
import 'bandeja_estado.dart';
import 'buscar.dart';
import 'hilo.dart';
import 'pendientes.dart';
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
  const PantallaBandeja({super.key, this.estado, this.alMenu});

  /// Si el inicio tiene su propio menú lateral (que cubre también la barra inferior), lo abre.
  final VoidCallback? alMenu;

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

  static const _nombresFiltro = {'mios': 'Míos', 'sin_asignar': 'Sin asignar', 'vencidos': 'Vencidos', 'alta': 'Prioridad alta'};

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
            child: Text(
              t,
              style: TextStyle(fontWeight: FontWeight.w700, color: c.suave, fontSize: 13, letterSpacing: .3),
            ),
          );
          return SafeArea(
            child: ConstrainedBox(
              constraints: BoxConstraints(maxHeight: MediaQuery.of(ctx).size.height * .85),
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('Filtros', style: Theme.of(ctx).textTheme.titleLarge),
                    titulo('MOSTRAR'),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        for (final (clave, texto, icono) in opciones)
                          ChoiceChip(
                            avatar: Icon(icono, size: 18, color: filtro == clave ? c.acento : c.suave),
                            showCheckmark: false,
                            label: Text(texto),
                            selected: filtro == clave,
                            onSelected: (_) => set(() => filtro = clave),
                          ),
                      ],
                    ),
                    if (_etiquetas.isNotEmpty) ...[
                      titulo('ETIQUETA'),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          for (final t in _etiquetas)
                            ChoiceChip(
                              avatar: CircleAvatar(backgroundColor: Color(t.argb), radius: 6),
                              showCheckmark: false,
                              label: Text(t.nombre),
                              selected: etiqueta == t.id,
                              onSelected: (s) => set(() => etiqueta = s ? t.id : null),
                            ),
                        ],
                      ),
                    ],
                    const SizedBox(height: 22),
                    Row(
                      children: [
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
                          child: BotonDegradado(
                            texto: 'Ver resultados',
                            icono: Icons.check_rounded,
                            alPulsar: () => Navigator.pop(ctx, true),
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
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
            drawer: widget.alMenu == null ? CajonCorreo(estado: e) : null,
            appBar: e.seleccionando ? _barraSeleccion(e) : null,
            floatingActionButton: _gestiona && !e.seleccionando
                ? FloatingActionButton.extended(
                    heroTag: null,
                    onPressed: _redactar,
                    icon: const Icon(Icons.edit_outlined),
                    label: const Text('Redactar'),
                  )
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
    final sinLeer = e.carpeta?.noLeidos ?? 0;
    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // Buscador plano tipo píldora, con el menú y la cuenta (como el de Gmail)
          Material(
            color: c.superficie2,
            shape: const StadiumBorder(),
            clipBehavior: Clip.antiAlias,
            child: InkWell(
              onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => PantallaBuscar(cuentas: e.cuentas))),
              child: SizedBox(
                height: 56,
                child: Row(
                  children: [
                    const SizedBox(width: 4),
                    IconButton(
                      tooltip: 'Menú',
                      icon: const Icon(Icons.menu_rounded),
                      onPressed: widget.alMenu ?? () => _andamio.currentState?.openDrawer(),
                    ),
                    Expanded(
                      child: Text('Buscar en el correo', style: TextStyle(color: c.suave, fontSize: 16.5)),
                    ),
                    Padding(
                      padding: const EdgeInsets.only(right: 9),
                      child: Avatar(Persona(nombre: usuario?.nombreCompleto ?? '', correo: usuario?.email ?? 'yo'), tamano: 38),
                    ),
                  ],
                ),
              ),
            ),
          ),
          const SizedBox(height: 14),
          Padding(
            padding: const EdgeInsets.only(left: 8),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    e.carpeta?.nombre ?? 'Correo',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 22, fontWeight: FontWeight.w700, letterSpacing: -.3, color: c.texto),
                  ),
                ),
                Badge(
                  isLabelVisible: _activos(e) > 0,
                  label: Text('${_activos(e)}'),
                  child: IconButton.filledTonal(
                    tooltip: 'Filtros',
                    onPressed: _filtros,
                    icon: const Icon(Icons.tune_rounded, size: 21),
                    style: IconButton.styleFrom(backgroundColor: c.superficie2, foregroundColor: c.texto),
                  ),
                ),
              ],
            ),
          ),
          if (cuenta != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(8, 0, 0, 0),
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
                  if (sinLeer > 0) ...[
                    const SizedBox(width: 8),
                    Text(
                      '·  $sinLeer sin leer',
                      style: TextStyle(color: c.acento, fontWeight: FontWeight.w700, fontSize: 13),
                    ),
                  ],
                ],
              ),
            ),
          if (_activos(e) > 0)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: SizedBox(
                height: 36,
                child: ListView(
                  scrollDirection: Axis.horizontal,
                  children: [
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
                  ],
                ),
              ),
            ),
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
class CajonCorreo extends StatelessWidget {
  const CajonCorreo({super.key, required this.estado});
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

  /// Cada carpeta con su color, como las etiquetas de Gmail.
  static const _colorCarpeta = {
    'entrada': Color(0xFF2563EB),
    'salida': Color(0xFF4F46E5),
    'enviados': Color(0xFF0D9488),
    'borradores': Color(0xFFEA580C),
    'archivados': Color(0xFF7C3AED),
    'spam': Color(0xFFD97706),
    'papelera': Color(0xFFDC2626),
    'personal': Color(0xFF0891B2),
  };

  static const _contorno = {
    'entrada': Icons.inbox_outlined,
    'salida': Icons.outbox_outlined,
    'enviados': Icons.send_outlined,
    'borradores': Icons.edit_note_outlined,
    'archivados': Icons.archive_outlined,
    'spam': Icons.report_gmailerrorred_outlined,
    'papelera': Icons.delete_outline_rounded,
    'personal': Icons.folder_outlined,
  };

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final usuario = context.sesion.usuario;
    final nombre = usuario?.nombreCompleto.isNotEmpty == true ? usuario!.nombreCompleto : (usuario?.username ?? '');
    final yo = Persona(nombre: nombre, correo: usuario?.email.isNotEmpty == true ? usuario!.email : (usuario?.username ?? 'yo'));
    return Drawer(
      width: 324,
      child: SafeArea(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(12, 14, 12, 28),
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(8, 0, 8, 16),
              child: Row(
                children: [
                  const MarcaVicaf(tamano: 48),
                  const SizedBox(width: 14),
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'VICAF',
                        style: TextStyle(
                          fontSize: 25,
                          fontWeight: FontWeight.w800,
                          letterSpacing: -.6,
                          height: 1,
                          color: c.acento,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        'CORREO',
                        style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, letterSpacing: 2.2, color: c.suave),
                      ),
                    ],
                  ),
                ],
              ),
            ),
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(color: c.superficie2, borderRadius: BorderRadius.circular(20)),
              child: Row(
                children: [
                  Avatar(yo, tamano: 40),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          nombre,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: c.texto),
                        ),
                        if (usuario?.email.isNotEmpty == true)
                          Text(
                            usuario!.email,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(fontSize: 12.5, color: c.suave),
                          ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 6),
            ListTile(
              key: const Key('cajon-pendientes'),
              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(24)),
              leading: Icon(Icons.task_alt_rounded, color: tono(context, const Color(0xFFEA580C))),
              title: const Text('Pendientes'),
              onTap: () async {
                Navigator.pop(context);
                await Navigator.push(context, MaterialPageRoute(builder: (_) => PantallaPendientes(alCambiar: estado.refrescar)));
              },
            ),
            const SizedBox(height: 4),
            for (final cuenta in estado.cuentas)
              _GrupoCuenta(
                inicial: estado.cuenta?.slug == cuenta.slug || estado.cuentas.length == 1,
                cabecera: Row(
                  children: [
                    Avatar(Persona(nombre: cuenta.nombre, correo: cuenta.direccion), tamano: 36),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            cuenta.nombre,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: c.texto),
                          ),
                          Text(
                            cuenta.puedeGestionar ? cuenta.direccion : '${cuenta.direccion} · solo lectura',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(fontSize: 12.5, color: c.suave),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
                children: [
                  for (final k in cuenta.carpetas)
                    Builder(
                      builder: (context) {
                        final elegida = estado.cuenta?.slug == cuenta.slug && estado.carpeta?.id == k.id;
                        return Padding(
                          padding: const EdgeInsets.symmetric(vertical: 1),
                          child: ListTile(
                            dense: true,
                            visualDensity: const VisualDensity(vertical: .5),
                            contentPadding: const EdgeInsets.symmetric(horizontal: 16),
                            leading: Icon(
                              elegida
                                  ? (iconosCarpeta[k.tipo] ?? Icons.folder_rounded)
                                  : (_contorno[k.tipo] ?? Icons.folder_outlined),
                              size: 23,
                              color: tono(context, _colorCarpeta[k.tipo] ?? const Color(0xFF64748B)),
                            ),
                            title: Text(
                              k.nombre,
                              style: TextStyle(
                                fontSize: 15.5,
                                fontWeight: elegida || k.noLeidos > 0 ? FontWeight.w700 : FontWeight.w500,
                              ),
                            ),
                            trailing: k.contador > 0
                                ? Container(
                                    padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                                    decoration: BoxDecoration(
                                      color: k.noLeidos > 0 ? (elegida ? c.marca : c.acentoSuave) : Colors.transparent,
                                      borderRadius: BorderRadius.circular(999),
                                    ),
                                    child: Text(
                                      k.contador > 99 ? '99+' : '${k.contador}',
                                      style: TextStyle(
                                        fontSize: 12.5,
                                        fontWeight: FontWeight.w700,
                                        color: k.noLeidos > 0 ? (elegida ? Colors.white : c.acento) : c.suave,
                                      ),
                                    ),
                                  )
                                : null,
                            selected: elegida,
                            onTap: () {
                              Navigator.pop(context);
                              estado.abrir(cuenta, k);
                            },
                            onLongPress: k.tipo == 'personal' && cuenta.puedeGestionar
                                ? () => _eliminarCarpeta(context, cuenta, k)
                                : null,
                          ),
                        );
                      },
                    ),
                  if (cuenta.puedeGestionar)
                    Align(
                      alignment: Alignment.centerLeft,
                      child: Padding(
                        padding: const EdgeInsets.only(left: 6, top: 2, bottom: 6),
                        child: TextButton.icon(
                          onPressed: () => _nuevaCarpeta(context, cuenta),
                          icon: const Icon(Icons.add_rounded, size: 20),
                          label: const Text('Nueva carpeta'),
                          style: TextButton.styleFrom(
                            foregroundColor: c.acento,
                            textStyle: const TextStyle(fontFamily: 'Figtree', fontWeight: FontWeight.w700, fontSize: 14.5),
                          ),
                        ),
                      ),
                    ),
                  const SizedBox(height: 4),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

/// Cuenta con sus carpetas plegables (la cuenta abierta empieza desplegada).
class _GrupoCuenta extends StatefulWidget {
  const _GrupoCuenta({required this.inicial, required this.cabecera, required this.children});
  final bool inicial;
  final Widget cabecera;
  final List<Widget> children;

  @override
  State<_GrupoCuenta> createState() => _GrupoCuentaState();
}

class _GrupoCuentaState extends State<_GrupoCuenta> {
  late bool _abierto = widget.inicial;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        InkWell(
          borderRadius: BorderRadius.circular(16),
          onTap: () => setState(() => _abierto = !_abierto),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(8, 8, 8, 8),
            child: Row(
              children: [
                Expanded(child: widget.cabecera),
                AnimatedRotation(
                  turns: _abierto ? .5 : 0,
                  duration: const Duration(milliseconds: 180),
                  child: Icon(Icons.keyboard_arrow_down_rounded, color: c.suave),
                ),
              ],
            ),
          ),
        ),
        AnimatedSize(
          duration: const Duration(milliseconds: 200),
          curve: Curves.easeOutCubic,
          alignment: Alignment.topCenter,
          child: _abierto ? Column(children: widget.children) : const SizedBox(width: double.infinity),
        ),
      ],
    );
  }
}
