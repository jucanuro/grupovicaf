import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../formatos.dart';
import '../modelos/agenda.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'actividad.dart';

/// Agenda: el calendario del LIMS en el celular. Mes arriba (con puntos de color por calendario),
/// las actividades del día elegido debajo. Crear, editar, completar y eliminar según permisos.
class PantallaAgenda extends StatefulWidget {
  const PantallaAgenda({super.key});

  @override
  State<PantallaAgenda> createState() => _PantallaAgendaState();
}

class _PantallaAgendaState extends State<PantallaAgenda> {
  late DateTime _mes = DateTime(DateTime.now().year, DateTime.now().month);
  DateTime _dia = DateTime.now();
  List<Actividad> _actividades = [];
  List<CalendarioAgenda> _calendarios = [];
  final _ocultos = <int>{};
  bool _cargando = true;
  bool _abierto = true; // mes completo o solo la semana
  ApiError? _error;
  int _pedido = 0;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_calendarios.isEmpty && _error == null && _cargando) _iniciar();
  }

  /// Lunes de la primera semana que se ve (el mes se muestra con semanas completas).
  DateTime get _desde {
    final p = DateTime(_mes.year, _mes.month);
    return p.subtract(Duration(days: p.weekday - 1));
  }

  Future<void> _iniciar() async {
    try {
      _calendarios = await context.agenda.calendarios();
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
      return;
    }
    await _cargar();
  }

  Future<void> _cargar() async {
    final mio = ++_pedido;
    setState(() {
      _cargando = true;
      _error = null;
    });
    try {
      final d = _desde;
      final l = await context.agenda.actividades(d, d.add(const Duration(days: 42)));
      if (mounted && mio == _pedido) setState(() => _actividades = l);
    } on ApiError catch (e) {
      if (mounted && mio == _pedido) setState(() => _error = e);
    } finally {
      if (mounted && mio == _pedido) setState(() => _cargando = false);
    }
  }

  void _irA(DateTime mes) {
    final h = DateTime.now();
    final m = DateTime(mes.year, mes.month);
    setState(() {
      _mes = m;
      _dia = (h.year == m.year && h.month == m.month) ? h : m;
    });
    _cargar();
  }

  void _hoy() {
    final h = DateTime.now();
    final cambiaMes = h.year != _mes.year || h.month != _mes.month;
    setState(() {
      _dia = h;
      _mes = DateTime(h.year, h.month);
    });
    if (cambiaMes) _cargar();
  }

  List<Actividad> _del(DateTime d) => [
    for (final a in _actividades)
      if (a.caeEn(d) && !(a.calendario != null && _ocultos.contains(a.calendario!.id))) a,
  ];

  bool get _puedeCrear => context.sesion.usuario?.puede('calendario.crear') ?? false;

  Future<void> _nueva() async {
    final b = BorradorActividad(
      inicio: DateTime(_dia.year, _dia.month, _dia.day, mismoDia(_dia, DateTime.now()) ? DateTime.now().hour + 1 : 9),
    );
    final creada = await Navigator.push<Actividad>(
      context,
      MaterialPageRoute(
        builder: (_) => PantallaFormActividad(borrador: b, calendarios: _calendarios),
      ),
    );
    if (creada != null && mounted) {
      avisar(context, 'Actividad creada.');
      setState(() => _dia = DateTime(creada.inicio.year, creada.inicio.month, creada.inicio.day));
      _cargar();
    }
  }

  Future<void> _abrir(Actividad a) async {
    final cambio = await mostrarActividad(context, a, _calendarios);
    if (cambio == true) _cargar();
  }

  Future<void> _calendariosSheet() async {
    await showModalBottomSheet<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => SafeArea(
          child: ListView(
            shrinkWrap: true,
            padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
            children: [
              Text('Calendarios', style: Theme.of(ctx).textTheme.titleLarge),
              const SizedBox(height: 8),
              for (final c in _calendarios)
                CheckboxListTile(
                  contentPadding: EdgeInsets.zero,
                  controlAffinity: ListTileControlAffinity.leading,
                  activeColor: Color(c.argb),
                  title: Text(c.nombre),
                  subtitle: Text(c.personal ? 'Solo para ti' : 'De equipo'),
                  value: !_ocultos.contains(c.id),
                  onChanged: (v) {
                    set(() {});
                    setState(() => v == true ? _ocultos.remove(c.id) : _ocultos.add(c.id));
                  },
                ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final delDia = _del(_dia);
    return Scaffold(
      floatingActionButton: _puedeCrear && _calendarios.any((k) => k.puedeCrear)
          ? FloatingActionButton.extended(
              heroTag: null,
              onPressed: _nueva,
              icon: const Icon(Icons.add_rounded),
              label: const Text('Nueva actividad'),
            )
          : null,
      body: SafeArea(
        bottom: false,
        child: Column(
          children: [
            _cabecera(c),
            GestureDetector(
              onHorizontalDragEnd: (d) {
                final v = d.primaryVelocity ?? 0;
                if (v.abs() < 200) return;
                _irA(DateTime(_mes.year, _mes.month + (v < 0 ? 1 : -1)));
              },
              child: AnimatedSize(
                duration: const Duration(milliseconds: 220),
                curve: Curves.easeOutCubic,
                alignment: Alignment.topCenter,
                child: _abierto ? _cuadricula(c) : _semana(c),
              ),
            ),
            const SizedBox(height: 6),
            Expanded(child: _lista(c, delDia)),
          ],
        ),
      ),
    );
  }

  Widget _cabecera(Colores c) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 10, 8, 4),
      child: Row(
        children: [
          Expanded(
            child: InkWell(
              borderRadius: BorderRadius.circular(14),
              onTap: () => setState(() => _abierto = !_abierto),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Row(
                  children: [
                    Flexible(
                      child: FittedBox(
                        fit: BoxFit.scaleDown,
                        alignment: Alignment.centerLeft,
                        child: Text(
                          mesAnio(_mes),
                          maxLines: 1,
                          style: TextStyle(fontSize: 24, fontWeight: FontWeight.w700, letterSpacing: -.4, color: c.texto),
                        ),
                      ),
                    ),
                    const SizedBox(width: 4),
                    AnimatedRotation(
                      turns: _abierto ? .5 : 0,
                      duration: const Duration(milliseconds: 200),
                      child: Icon(Icons.keyboard_arrow_down_rounded, color: c.suave),
                    ),
                  ],
                ),
              ),
            ),
          ),
          IconButton(
            tooltip: 'Mes anterior',
            visualDensity: VisualDensity.compact,
            icon: const Icon(Icons.chevron_left_rounded),
            onPressed: () => _irA(DateTime(_mes.year, _mes.month - 1)),
          ),
          IconButton(
            tooltip: 'Mes siguiente',
            visualDensity: VisualDensity.compact,
            icon: const Icon(Icons.chevron_right_rounded),
            onPressed: () => _irA(DateTime(_mes.year, _mes.month + 1)),
          ),
          IconButton(
            tooltip: 'Hoy',
            visualDensity: VisualDensity.compact,
            icon: const Icon(Icons.today_outlined),
            onPressed: _hoy,
          ),
          IconButton(
            tooltip: 'Calendarios',
            visualDensity: VisualDensity.compact,
            icon: const Icon(Icons.layers_outlined),
            onPressed: _calendariosSheet,
          ),
        ],
      ),
    );
  }

  Widget _letras(Colores c) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: 8),
    child: Row(
      children: [
        for (final l in diasCortos)
          Expanded(
            child: Center(
              child: Text(
                l,
                style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600, color: c.suave),
              ),
            ),
          ),
      ],
    ),
  );

  Widget _cuadricula(Colores c) {
    final d0 = _desde;
    final filas = ((DateTime(_mes.year, _mes.month + 1).difference(d0).inDays) / 7).ceil().clamp(4, 6);
    return Padding(
      padding: const EdgeInsets.only(bottom: 4),
      child: Column(
        children: [
          _letras(c),
          const SizedBox(height: 4),
          for (var f = 0; f < filas; f++)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 8),
              child: Row(
                children: [for (var i = 0; i < 7; i++) Expanded(child: _celda(c, d0.add(Duration(days: f * 7 + i))))],
              ),
            ),
        ],
      ),
    );
  }

  Widget _semana(Colores c) {
    final lunes = DateTime(_dia.year, _dia.month, _dia.day - (_dia.weekday - 1));
    return Padding(
      padding: const EdgeInsets.only(bottom: 4),
      child: Column(
        children: [
          _letras(c),
          const SizedBox(height: 4),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            child: Row(
              children: [for (var i = 0; i < 7; i++) Expanded(child: _celda(c, lunes.add(Duration(days: i))))],
            ),
          ),
        ],
      ),
    );
  }

  Widget _celda(Colores c, DateTime d) {
    final hoy = mismoDia(d, DateTime.now());
    final elegido = mismoDia(d, _dia);
    final delMes = d.month == _mes.month;
    final puntos = {for (final a in _del(d)) a.calendario?.argb ?? 0xFF64748B}.take(3).toList();
    return Semantics(
      button: true,
      selected: elegido,
      label: '${diaLargo(d)}${puntos.isEmpty ? '' : ', con actividades'}',
      excludeSemantics: true,
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: () {
          final otroMes = d.month != _mes.month;
          setState(() {
            _dia = d;
            if (otroMes && _abierto) _mes = DateTime(d.year, d.month);
          });
          if (otroMes && _abierto) _cargar();
        },
        child: SizedBox(
          height: 52,
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Container(
                width: 34,
                height: 34,
                alignment: Alignment.center,
                decoration: BoxDecoration(shape: BoxShape.circle, color: elegido ? c.acento : (hoy ? c.acentoSuave : null)),
                child: Text(
                  '${d.day}',
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: elegido || hoy ? FontWeight.w700 : FontWeight.w500,
                    color: elegido
                        ? (context.oscuro ? c.fondo : Colors.white)
                        : (hoy ? c.acento : (delMes ? c.texto : c.suave.withValues(alpha: .55))),
                  ),
                ),
              ),
              const SizedBox(height: 3),
              SizedBox(
                height: 6,
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    for (final p in puntos)
                      Container(
                        width: 6,
                        height: 6,
                        margin: const EdgeInsets.symmetric(horizontal: 1.5),
                        decoration: BoxDecoration(shape: BoxShape.circle, color: Color(p)),
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _lista(Colores c, List<Actividad> delDia) {
    final encabezado = Padding(
      padding: const EdgeInsets.fromLTRB(20, 10, 20, 8),
      child: Row(
        children: [
          Expanded(
            child: Text(
              mismoDia(_dia, DateTime.now()) ? 'Hoy · ${diaLargo(_dia)}' : diaLargo(_dia),
              style: TextStyle(fontSize: 15.5, fontWeight: FontWeight.w700, color: c.texto),
            ),
          ),
          if (delDia.isNotEmpty) Chip2('${delDia.length}', color: c.acento),
        ],
      ),
    );
    Widget cuerpo;
    if (_error != null && _actividades.isEmpty) {
      cuerpo = Vacio(
        icono: _error!.sinConexion ? Icons.wifi_off_rounded : Icons.event_busy_rounded,
        titulo: _error!.mensaje,
        accion: 'Reintentar',
        alPulsar: _calendarios.isEmpty ? _iniciar : _cargar,
      );
    } else if (_cargando && _actividades.isEmpty) {
      cuerpo = const Center(child: CircularProgressIndicator());
    } else if (delDia.isEmpty) {
      cuerpo = Vacio(
        icono: Icons.event_available_rounded,
        titulo: 'Sin actividades',
        texto: 'No hay nada programado para este día.',
        accion: _puedeCrear ? 'Nueva actividad' : null,
        alPulsar: _puedeCrear ? _nueva : null,
      );
    } else {
      cuerpo = ListView.builder(
        key: const Key('lista-agenda'),
        padding: const EdgeInsets.fromLTRB(12, 0, 12, 110),
        itemCount: delDia.length,
        itemBuilder: (_, i) => _TarjetaActividad(actividad: delDia[i], dia: _dia, alPulsar: () => _abrir(delDia[i])),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        encabezado,
        if (_cargando && _actividades.isNotEmpty) const LinearProgressIndicator(minHeight: 2),
        Expanded(
          child: RefreshIndicator(onRefresh: _cargar, child: cuerpo),
        ),
      ],
    );
  }
}

class _TarjetaActividad extends StatelessWidget {
  const _TarjetaActividad({required this.actividad, required this.dia, required this.alPulsar});
  final Actividad actividad;
  final DateTime dia;
  final VoidCallback alPulsar;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final a = actividad;
    final color = Color(a.calendario?.argb ?? 0xFF64748B);
    final cerrada = a.completada || a.cancelada;
    final empieza = mismoDia(a.inicio, dia);
    final termina = mismoDia(a.fin, dia);
    final horas = a.todoElDia ? 'Todo el día' : '${empieza ? hora(a.inicio) : '00:00'}${termina ? ' – ${hora(a.fin)}' : ''}';
    final detalle = [if (a.ubicacion.isNotEmpty) a.ubicacion, if (a.calendario != null) a.calendario!.nombre].join(' · ');
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Material(
        color: color.withValues(alpha: context.oscuro ? .16 : .1),
        borderRadius: BorderRadius.circular(18),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: alPulsar,
          child: IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Container(width: 5, color: color),
                Expanded(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(14, 12, 12, 12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                horas,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700, color: c.suave),
                              ),
                            ),
                            if (a.prioridad == 'ALTA' || a.prioridad == 'URGENTE')
                              Chip2(a.prioridadVisible, color: c.error, icono: Icons.keyboard_double_arrow_up_rounded),
                            if (a.completada) Chip2('Completada', color: c.ok, icono: Icons.check_circle_rounded),
                            if (a.cancelada) Chip2('Cancelada', color: c.suave),
                          ],
                        ),
                        const SizedBox(height: 4),
                        Text(
                          a.titulo,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 16.5,
                            fontWeight: FontWeight.w700,
                            color: cerrada ? c.suave : c.texto,
                            decoration: cerrada ? TextDecoration.lineThrough : null,
                          ),
                        ),
                        if (detalle.isNotEmpty) ...[
                          const SizedBox(height: 3),
                          Row(
                            children: [
                              Icon(
                                a.ubicacion.isNotEmpty ? Icons.place_outlined : Icons.layers_outlined,
                                size: 15,
                                color: c.suave,
                              ),
                              const SizedBox(width: 4),
                              Expanded(
                                child: Text(
                                  detalle,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(fontSize: 13, color: c.suave),
                                ),
                              ),
                            ],
                          ),
                        ],
                        if (a.participantes.isNotEmpty) ...[
                          const SizedBox(height: 3),
                          Row(
                            children: [
                              Icon(Icons.group_outlined, size: 15, color: c.suave),
                              const SizedBox(width: 4),
                              Expanded(
                                child: Text(
                                  a.participantes.map((p) => p.nombre).join(', '),
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(fontSize: 13, color: c.suave),
                                ),
                              ),
                            ],
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
