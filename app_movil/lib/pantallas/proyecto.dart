import 'package:material_ui/material_ui.dart';

import '../api/cliente.dart';
import '../modelos/muestras.dart';
import '../modelos/panel.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import 'lista_recepciones.dart';
import 'nueva_recepcion.dart';
import 'proyectos.dart';
import 'recepcion.dart';
import 'solicitudes.dart';

/// Detalle de un proyecto (HU-APP-21): la cadena cotización → proyecto → muestras → ensayos → informes con el
/// conteo de cada etapa y la acción más urgente. Las muestras se activan desde aquí, como en escritorio.
class PantallaProyecto extends StatefulWidget {
  const PantallaProyecto({super.key, required this.id, this.inicial});
  final int id;
  final ProyectoPanel? inicial;

  @override
  State<PantallaProyecto> createState() => _PantallaProyectoState();
}

class _PantallaProyectoState extends State<PantallaProyecto> {
  ProyectoPanel? _p;
  ApiError? _error;

  @override
  void initState() {
    super.initState();
    _p = widget.inicial;
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_error == null && (_p == null || _p!.descripcion.isEmpty && !_p!.puedeRegistrarMuestras && !_p!.puedeVerMuestras)) {
      _cargar();
    }
  }

  Future<void> _cargar() async {
    try {
      final p = await context.lims.proyectoPanel(widget.id);
      if (mounted) {
        setState(() {
          _p = p;
          _error = null;
        });
      }
    } on ApiError catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _corregirPrevistas(ProyectoPanel p) async {
    final ctrl = TextEditingController(text: '${p.muestrasPrevistas}');
    final n = await showDialog<int>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Muestras previstas'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('La cotización cuenta ensayos, no muestras. Escribe cuántas muestras traerá realmente el cliente.'),
            const SizedBox(height: 12),
            TextField(
              key: const Key('campo-previstas'),
              controller: ctrl,
              autofocus: true,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(labelText: 'Número de muestras'),
            ),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancelar')),
          FilledButton(
            key: const Key('guardar-previstas'),
            onPressed: () => Navigator.pop(ctx, int.tryParse(ctrl.text.trim())),
            child: const Text('Guardar'),
          ),
        ],
      ),
    );
    if (n == null || !mounted) return;
    try {
      final nuevo = await context.lims.muestrasPrevistas(p.id, n);
      if (mounted) setState(() => _p = nuevo);
    } on ApiError catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.mensaje)));
    }
  }

  Future<void> _registrar(ProyectoPanel p) async {
    final creada = await Navigator.push<Recepcion>(
      context,
      MaterialPageRoute(
        builder: (_) => PantallaNuevaRecepcion(
          proyecto: ProyectoRecepcion(
            id: p.id,
            codigo: p.codigo,
            nombre: p.nombre,
            cliente: p.cliente,
            cotizacion: p.cotizacion?.numero ?? '',
            muestras: p.avance.registradas,
          ),
        ),
      ),
    );
    if (creada == null || !mounted) return;
    await Navigator.push<bool>(
      context,
      MaterialPageRoute(
        builder: (_) => PantallaRecepcion(id: creada.fila.id, inicial: creada),
      ),
    );
    if (mounted) _cargar();
  }

  Future<void> _ensayos(ProyectoPanel p) async {
    await Navigator.push<void>(context, MaterialPageRoute(builder: (_) => ListaSolicitudes(proyecto: p)));
    if (mounted) _cargar();
  }

  Future<void> _asignar(ProyectoPanel p) async {
    await asignarEnsayosDe(context, p.id);
    if (mounted) _cargar();
  }

  Future<void> _muestras(ProyectoPanel p) async {
    await Navigator.push<void>(context, MaterialPageRoute(builder: (_) => ListaRecepciones(proyecto: p)));
    if (mounted) _cargar();
  }

  @override
  Widget build(BuildContext context) {
    final p = _p;
    return Scaffold(
      appBar: AppBar(title: Text(p?.codigo ?? 'Proyecto')),
      body: _error != null && p == null
          ? Vacio(icono: Icons.error_outline_rounded, titulo: _error!.mensaje, accion: 'Reintentar', alPulsar: _cargar)
          : p == null
          ? const EsqueletoBandeja(filas: 4)
          : RefreshIndicator(onRefresh: _cargar, child: _contenido(p)),
    );
  }

  Widget _contenido(ProyectoPanel p) {
    final c = context.col;
    final av = p.avance;
    final cot = p.cotizacion;
    final etapa = av.etapa;
    final puedeMuestras = context.sesion.usuario?.puede('muestras.ver') ?? false;
    final siguiente = switch (av.accion?.tipo) {
      'registrar' => 'muestras',
      'solicitud' || 'ensayo' => 'ensayos',
      'informe' => 'informes',
      _ => '',
    };
    final enEnsayo = etapa('en_ensayo')?.cantidad ?? 0;
    final conInforme = etapa('informe')?.cantidad ?? 0;
    final muestrasHechas = av.total > 0 && (etapa('por_ingresar')?.cantidad ?? 0) == 0;
    return ListView(
      key: const Key('detalle-proyecto'),
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 24),
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(8, 0, 8, 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(p.cliente, style: Theme.of(context).textTheme.headlineSmall),
              const SizedBox(height: 2),
              Text(p.nombre, style: TextStyle(color: c.suave, fontSize: 13)),
            ],
          ),
        ),
        // 1. La cotización: de ella nace el proyecto y de ella cuelga todo lo demás.
        _Paso(
          icono: Icons.request_quote_rounded,
          titulo: 'Cotización',
          detalle: cot == null ? 'Este proyecto no tiene cotización vinculada' : cot.numero,
          chip: cot == null ? null : Chip2(cot.estadoVisible, color: cot.estado == 'Aceptada' ? c.ok : c.alerta),
          alerta: cot == null,
          texto: cot == null ? 'Vincúlala en escritorio para registrar muestras.' : null,
        ),
        _Paso(
          icono: Icons.folder_rounded,
          titulo: 'Proyecto',
          detalle: '${p.codigo} · ${p.estadoVisible}',
          chip: av.sinCotizacion ? null : Chip2('${av.porcentaje}% de avance', color: c.acento),
          barra: av.sinCotizacion ? null : av.porcentaje / 100,
        ),
        if (!av.sinCotizacion) ...[
          _Paso(
            icono: Icons.science_rounded,
            titulo: 'Muestras',
            detalle: '${av.registradas} de ${av.total} registradas',
            chip: etapa('por_ingresar') != null && etapa('por_ingresar')!.cantidad > 0
                ? Chip2('Por ingresar ${etapa('por_ingresar')!.cantidad}', color: colorEtapa(c, 'por_ingresar'))
                : null,
            texto: 'Recibidas ${etapa('recibida')?.cantidad ?? 0}',
            alPulsar: puedeMuestras ? () => _muestras(p) : null,
            clave: const Key('paso-muestras'),
            hecho: muestrasHechas,
            siguiente: siguiente == 'muestras',
          ),
          if (p.puedeAutorizarMuestras)
            Align(
              alignment: Alignment.centerRight,
              child: TextButton.icon(
                key: const Key('editar-previstas'),
                onPressed: () => _corregirPrevistas(p),
                icon: const Icon(Icons.edit_rounded, size: 16),
                label: Text('Corregir muestras previstas (${p.muestrasPrevistas})'),
              ),
            ),
          _Paso(
            icono: Icons.assignment_rounded,
            titulo: 'Ensayos',
            detalle: '$enEnsayo muestras en ensayo',
            texto:
                'Solicitud de ensayo: asignar, iniciar y ver el avance. Resultados y programa del día, en escritorio por ahora.',
            alPulsar: p.puedeVerEnsayos ? () => _ensayos(p) : null,
            clave: const Key('paso-ensayos'),
            hecho: av.total > 0 && conInforme == av.total,
            siguiente: siguiente == 'ensayos',
          ),
          _Paso(
            icono: Icons.verified_rounded,
            titulo: 'Informes',
            detalle: '$conInforme muestras con informe',
            texto: 'Revisión y emisión se hacen en escritorio.',
            hecho: av.completo,
            siguiente: siguiente == 'informes',
          ),
          if (av.accion != null) ...[const SizedBox(height: 10), _accion(p, av.accion!)],
        ],
      ],
    );
  }

  Widget _accion(ProyectoPanel p, AccionProyecto a) {
    final c = context.col;
    if (a.tipo == 'registrar' && a.permitido) {
      return BotonDegradado(
        key: const Key('accion-registrar'),
        texto: a.texto,
        icono: Icons.add_rounded,
        alPulsar: () => _registrar(p),
      );
    }
    if (a.tipo == 'solicitud' && a.permitido) {
      return BotonDegradado(
        key: const Key('accion-asignar'),
        texto: a.texto,
        icono: Icons.playlist_add_rounded,
        alPulsar: () => _asignar(p),
      );
    }
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Row(
          children: [
            Icon(Icons.arrow_circle_right_rounded, color: c.suave),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(a.texto, style: const TextStyle(fontWeight: FontWeight.w700)),
                  const SizedBox(height: 2),
                  Text(
                    a.permitido ? 'Por ahora esta acción se hace en escritorio.' : 'No tienes permiso para esta acción.',
                    style: TextStyle(fontSize: 12.5, color: c.suave),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Un eslabón de la cadena, con la línea que lo une al siguiente.
class _Paso extends StatelessWidget {
  const _Paso({
    required this.icono,
    required this.titulo,
    required this.detalle,
    this.chip,
    this.texto,
    this.barra,
    this.alerta = false,
    this.hecho = false,
    this.siguiente = false,
    this.alPulsar,
    this.clave,
  });
  final IconData icono;
  final String titulo, detalle;
  final Widget? chip;
  final String? texto;
  final double? barra;
  final bool alerta, hecho, siguiente;
  final VoidCallback? alPulsar;
  final Key? clave;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Card(
        key: clave,
        shape: siguiente
            ? RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(20),
                side: BorderSide(color: c.acento, width: 1.6),
              )
            : null,
        child: InkWell(
          borderRadius: BorderRadius.circular(20),
          onTap: alPulsar,
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                IconoTonal(icono, tamano: 38),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Flexible(
                            child: Text(
                              titulo,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: c.texto),
                            ),
                          ),
                          const SizedBox(width: 8),
                          if (siguiente)
                            Chip2('Siguiente etapa', color: c.acento, icono: Icons.arrow_forward_rounded)
                          else if (hecho)
                            Chip2('Hecha', color: c.ok, icono: Icons.check_rounded)
                          else if (chip != null)
                            Flexible(
                              child: Align(alignment: Alignment.centerRight, child: chip),
                            ),
                        ],
                      ),
                      const SizedBox(height: 2),
                      Text(detalle, style: TextStyle(fontSize: 13, color: alerta ? c.alerta : c.suave)),
                      if (barra != null) ...[
                        const SizedBox(height: 8),
                        ClipRRect(
                          borderRadius: BorderRadius.circular(99),
                          child: LinearProgressIndicator(value: barra, minHeight: 6),
                        ),
                      ],
                      if (texto != null) ...[
                        const SizedBox(height: 4),
                        Text(texto!, style: TextStyle(fontSize: 12.5, color: c.suave)),
                      ],
                    ],
                  ),
                ),
                if (alPulsar != null) Icon(Icons.chevron_right_rounded, color: c.suave),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
