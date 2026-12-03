import 'package:material_ui/material_ui.dart';

import '../modelos/correo.dart';
import '../servicios.dart';
import '../tema.dart';
import '../widgets/comunes.dart';
import '../widgets/fila_hilo.dart';
import 'bandeja_estado.dart';
import 'buscar.dart';
import 'hilo.dart';
import 'redactar.dart';

const _iconos = {
  'entrada': Icons.inbox_outlined,
  'salida': Icons.outbox_outlined,
  'enviados': Icons.send_outlined,
  'borradores': Icons.drafts_outlined,
  'archivados': Icons.archive_outlined,
  'spam': Icons.report_gmailerrorred_outlined,
  'papelera': Icons.delete_outline,
};

class PantallaBandeja extends StatefulWidget {
  const PantallaBandeja({super.key});

  @override
  State<PantallaBandeja> createState() => _PantallaBandejaState();
}

class _PantallaBandejaState extends State<PantallaBandeja> {
  BandejaEstado? _e;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _e ??= BandejaEstado(context.correo)..iniciar();
  }

  @override
  void dispose() {
    _e?.dispose();
    super.dispose();
  }

  Future<void> _abrirHilo(FilaHilo f) async {
    final e = _e!;
    e.marcarLeida(f.id);
    await Navigator.push(
      context,
      MaterialPageRoute(builder: (_) => PantallaHilo(hiloId: f.id, carpetaId: e.carpeta?.id)),
    );
  }

  Future<void> _redactar() async {
    final e = _e!;
    final cuenta = e.cuenta;
    if (cuenta == null) return;
    final enviado = await Navigator.push<bool>(
      context,
      MaterialPageRoute(builder: (_) => PantallaRedactar(cuentas: e.cuentas.where((c) => c.puedeGestionar).toList(), cuenta: cuenta)),
    );
    if (enviado == true && mounted) {
      avisar(context, 'Enviando… queda en la Bandeja de salida hasta que salga.');
      e.refrescar();
    }
  }

  @override
  Widget build(BuildContext context) {
    final e = _e!;
    return ListenableBuilder(
      listenable: e,
      builder: (context, _) {
        final c = context.col;
        return Scaffold(
          appBar: AppBar(
            title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(e.carpeta?.nombre ?? 'Correo'),
              if (e.cuenta != null)
                Text(e.cuenta!.direccion, style: TextStyle(fontSize: 12, color: c.suave, fontWeight: FontWeight.w400)),
            ]),
            actions: [
              IconButton(
                tooltip: 'Buscar',
                icon: const Icon(Icons.search),
                onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const PantallaBuscar())),
              ),
            ],
          ),
          drawer: _Cajon(estado: e),
          floatingActionButton: (e.cuenta?.puedeGestionar ?? false)
              ? FloatingActionButton.extended(
                  onPressed: _redactar,
                  icon: const Icon(Icons.edit_outlined),
                  label: const Text('Redactar'),
                )
              : null,
          body: _cuerpo(e),
        );
      },
    );
  }

  Widget _cuerpo(BandejaEstado e) {
    final c = context.col;
    if (e.cargando && e.filas.isEmpty) return const EsqueletoBandeja();
    if (e.error != null && e.filas.isEmpty) {
      return Vacio(
        icono: e.error!.sinConexion ? Icons.wifi_off : Icons.error_outline,
        titulo: e.error!.mensaje,
        accion: 'Reintentar',
        alPulsar: e.iniciar,
      );
    }
    if (e.cuentas.isEmpty) {
      return const Vacio(
        icono: Icons.mark_email_unread_outlined,
        titulo: 'No tienes cuentas de correo',
        texto: 'Pide acceso a una cuenta al administrador del correo.',
      );
    }
    return RefreshIndicator(
      onRefresh: e.refrescar,
      child: e.filas.isEmpty
          ? ListView(children: [
              const SizedBox(height: 80),
              Vacio(
                icono: _iconos[e.carpeta?.tipo] ?? Icons.folder_outlined,
                titulo: e.carpeta?.tipo == 'entrada' ? 'Estás al día' : 'No hay correos aquí',
                texto: e.carpeta?.tipo == 'entrada' ? 'No hay correos en la bandeja de entrada.' : null,
              ),
            ])
          : ListView.separated(
              padding: const EdgeInsets.only(bottom: 96),
              itemCount: e.filas.length + 1,
              separatorBuilder: (_, i) => Divider(height: 1, indent: 68, color: c.borde),
              itemBuilder: (_, i) {
                if (i < e.filas.length) {
                  return FilaHiloWidget(fila: e.filas[i], alPulsar: () => _abrirHilo(e.filas[i]));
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
      child: Column(children: [
        Text(e.mostrando, style: TextStyle(fontSize: 12.5, color: c.suave)),
        if (e.hayMas) ...[
          const SizedBox(height: 10),
          OutlinedButton.icon(
            onPressed: e.cargandoMas ? null : e.cargarMas,
            icon: e.cargandoMas
                ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.expand_more),
            label: Text(e.cargandoMas ? 'Cargando…' : 'Cargar más'),
            style: OutlinedButton.styleFrom(minimumSize: const Size(200, 44)),
          ),
        ],
      ]),
    );
  }
}

/// Cuentas (personales primero) y sus carpetas con contador.
class _Cajon extends StatelessWidget {
  const _Cajon({required this.estado});
  final BandejaEstado estado;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    final usuario = context.sesion.usuario;
    return Drawer(
      child: SafeArea(
        child: ListView(children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 16, 20, 8),
            child: Text(usuario?.nombreCompleto.isNotEmpty == true ? usuario!.nombreCompleto : 'Correo',
                style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700, color: c.texto)),
          ),
          for (final cuenta in estado.cuentas) ...[
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 14, 20, 4),
              child: Row(children: [
                Expanded(
                  child: Text(cuenta.direccion,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 12.5, fontWeight: FontWeight.w600, color: c.suave)),
                ),
                if (!cuenta.puedeGestionar) Chip2('Solo lectura', color: c.suave),
              ]),
            ),
            for (final k in cuenta.carpetas)
              ListTile(
                dense: true,
                leading: Icon(_iconos[k.tipo] ?? Icons.folder_outlined),
                title: Text(k.nombre),
                trailing: k.contador > 0
                    ? Text('${k.contador}',
                        style: TextStyle(
                            fontWeight: k.noLeidos > 0 ? FontWeight.w700 : FontWeight.w400,
                            color: k.noLeidos > 0 ? c.acento : c.suave))
                    : null,
                selected: estado.cuenta?.slug == cuenta.slug && estado.carpeta?.id == k.id,
                onTap: () {
                  Navigator.pop(context);
                  estado.abrir(cuenta, k);
                },
              ),
          ],
          const Divider(),
          ListTile(
            leading: const Icon(Icons.logout),
            title: const Text('Cerrar sesión'),
            onTap: () {
              Navigator.pop(context);
              context.sesion.salir();
            },
          ),
        ]),
      ),
    );
  }
}
