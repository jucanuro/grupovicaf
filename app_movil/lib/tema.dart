import 'package:material_ui/material_ui.dart';

/// Colores del LIMS web y del diseño aprobado de la bandeja (docs/api/diseno-bandeja-app.html).
class Colores extends ThemeExtension<Colores> {
  const Colores({
    required this.texto,
    required this.suave,
    required this.borde,
    required this.fondo,
    required this.superficie,
    required this.acento,
    required this.ok,
    required this.alerta,
    required this.error,
    required this.esqueleto,
  });

  final Color texto, suave, borde, fondo, superficie, acento, ok, alerta, error, esqueleto;

  static const claro = Colores(
    texto: Color(0xFF0F172A),
    suave: Color(0xFF64748B),
    borde: Color(0xFFE2E8F0),
    fondo: Color(0xFFF8FAFC),
    superficie: Color(0xFFFFFFFF),
    acento: Color(0xFF1D4ED8),
    ok: Color(0xFF15803D),
    alerta: Color(0xFFB45309),
    error: Color(0xFFB91C1C),
    esqueleto: Color(0xFFE8EDF4),
  );

  static const oscuro = Colores(
    texto: Color(0xFFE2E8F0),
    suave: Color(0xFF94A3B8),
    borde: Color(0xFF1E293B),
    fondo: Color(0xFF0B1120),
    superficie: Color(0xFF111A2E),
    acento: Color(0xFF60A5FA),
    ok: Color(0xFF4ADE80),
    alerta: Color(0xFFFBBF24),
    error: Color(0xFFF87171),
    esqueleto: Color(0xFF1E293B),
  );

  @override
  Colores copyWith() => this;

  @override
  Colores lerp(Colores? other, double t) => t < .5 ? this : (other ?? this);
}

extension ColoresDe on BuildContext {
  Colores get col => Theme.of(this).extension<Colores>()!;
}

ThemeData tema(Brightness brillo) {
  final c = brillo == Brightness.dark ? Colores.oscuro : Colores.claro;
  final esquema = ColorScheme.fromSeed(
    seedColor: const Color(0xFF1D4ED8),
    brightness: brillo,
    primary: c.acento,
    surface: c.superficie,
    error: c.error,
  );
  return ThemeData(
    fontFamily: 'Roboto',
    colorScheme: esquema,
    scaffoldBackgroundColor: c.fondo,
    extensions: [c],
    dividerColor: c.borde,
    appBarTheme: AppBarTheme(
      backgroundColor: c.superficie,
      foregroundColor: c.texto,
      elevation: 0,
      scrolledUnderElevation: 1,
      titleTextStyle: TextStyle(fontFamily: 'Roboto', color: c.texto, fontSize: 18, fontWeight: FontWeight.w600),
    ),
    inputDecorationTheme: InputDecorationTheme(
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(10)),
      isDense: true,
    ),
  );
}
