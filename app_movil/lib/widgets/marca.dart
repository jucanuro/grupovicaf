import 'package:material_ui/material_ui.dart';

import '../tema.dart';

/// El triángulo de Grupo VICAF (static/img/LogoF.png sin el texto) sobre una baldosa blanca:
/// el azul marino del logo se pierde sobre fondo oscuro, así se ve igual en claro y oscuro.
class MarcaVicaf extends StatelessWidget {
  const MarcaVicaf({super.key, this.tamano = 44});
  final double tamano;

  @override
  Widget build(BuildContext context) {
    final c = context.col;
    return Container(
      width: tamano,
      height: tamano,
      padding: EdgeInsets.all(tamano * .17),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(tamano * .3),
        border: Border.all(color: context.oscuro ? Colors.transparent : c.borde),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: context.oscuro ? .35 : .06),
            blurRadius: 10,
            offset: const Offset(0, 3),
          ),
        ],
      ),
      child: Image.asset('assets/img/marca.png', semanticLabel: 'Grupo VICAF', filterQuality: FilterQuality.medium),
    );
  }
}
