import 'package:material_ui/material_ui.dart';

import 'api/cliente.dart';

/// Diseño 2026-12 de la app (claro y oscuro): azul VICAF con degradado a índigo, superficies
/// suaves, esquinas redondeadas y botones tipo píldora. Los colores salen siempre de aquí.
class Colores extends ThemeExtension<Colores> {
  const Colores({
    required this.texto,
    required this.suave,
    required this.borde,
    required this.fondo,
    required this.superficie,
    required this.superficie2,
    required this.acento,
    required this.acento2,
    required this.acentoSuave,
    required this.ok,
    required this.alerta,
    required this.error,
    required this.esqueleto,
    required this.marca,
    required this.marca2,
  });

  /// texto: principal; suave: secundario; superficie2: tarjetas tonales y campos; acentoSuave: fondo de lo elegido.
  final Color texto, suave, borde, fondo, superficie, superficie2, acento, acento2, acentoSuave, ok, alerta, error, esqueleto;

  /// Azul e índigo intensos para superficies rellenas (botones, tarjeta de perfil): llevan texto blanco
  /// en claro y en oscuro. `acento` es para texto e iconos sobre el fondo (en oscuro es más claro).
  final Color marca, marca2;

  LinearGradient get degradado => LinearGradient(colors: [marca, marca2], begin: Alignment.topLeft, end: Alignment.bottomRight);

  static const claro = Colores(
    texto: Color(0xFF111827),
    suave: Color(0xFF5F6B7F),
    borde: Color(0xFFE2E7F0),
    fondo: Color(0xFFF7F9FD),
    superficie: Color(0xFFFFFFFF),
    superficie2: Color(0xFFEAF0FA),
    acento: Color(0xFF1D4ED8),
    acento2: Color(0xFF4338CA),
    acentoSuave: Color(0xFFD7E4FF),
    ok: Color(0xFF15803D),
    alerta: Color(0xFFB45309),
    error: Color(0xFFDC2626),
    esqueleto: Color(0xFFE6EBF3),
    marca: Color(0xFF1D4ED8),
    marca2: Color(0xFF5B3FD9),
  );

  static const oscuro = Colores(
    texto: Color(0xFFF1F4FA),
    suave: Color(0xFFAAB6CC),
    borde: Color(0xFF2A3754),
    fondo: Color(0xFF070B14),
    superficie: Color(0xFF101828),
    superficie2: Color(0xFF1A2540),
    acento: Color(0xFF7CB0FF),
    acento2: Color(0xFFA78BFA),
    acentoSuave: Color(0xFF1E3A78),
    ok: Color(0xFF4ADE80),
    alerta: Color(0xFFFBBF24),
    error: Color(0xFFFF7A7A),
    esqueleto: Color(0xFF1B2640),
    marca: Color(0xFF2F6BFF),
    marca2: Color(0xFF7A4DFF),
  );

  @override
  Colores copyWith() => this;

  @override
  Colores lerp(Colores? other, double t) => t < .5 ? this : (other ?? this);
}

extension ColoresDe on BuildContext {
  Colores get col => Theme.of(this).extension<Colores>()!;
  bool get oscuro => Theme.of(this).brightness == Brightness.dark;
}

/// Tonos vivos para iconos (cada sección con su color, como las apps de Google). En oscuro se aclaran
/// para que se lean sobre el fondo; el recuadro tonal usa el mismo color con transparencia.
const tonosIconos = [
  Color(0xFF2563EB), // azul
  Color(0xFF7C3AED), // violeta
  Color(0xFF0D9488), // verde azulado
  Color(0xFFEA580C), // naranja
  Color(0xFFDB2777), // rosa
  Color(0xFF0891B2), // cian
  Color(0xFF4F46E5), // índigo
  Color(0xFF16A34A), // verde
  Color(0xFFD97706), // ámbar
];

/// El color de un tono para el modo actual (más claro en oscuro).
Color tono(BuildContext context, Color base) => context.oscuro ? Color.lerp(base, Colors.white, .38)! : base;

/// Prioridad → color (alta en rojo, baja en gris, como la web).
Color colorPrioridad(Colores c, String p) => switch (p) {
  'alta' => c.error,
  'baja' => c.suave,
  _ => c.acento,
};

/// Estado del seguimiento → color.
Color colorEstado(Colores c, String e) => switch (e) {
  'pendiente' => c.alerta,
  'en_proceso' => c.acento,
  'esperando' => const Color(0xFF8B5CF6),
  'resuelto' || 'cerrado' || 'atendido' => c.ok,
  _ => c.suave,
};

ThemeData tema(Brightness brillo) {
  final c = brillo == Brightness.dark ? Colores.oscuro : Colores.claro;
  final esquema =
      ColorScheme.fromSeed(
        seedColor: const Color(0xFF1D4ED8),
        brightness: brillo,
        primary: brillo == Brightness.dark ? c.marca : c.acento,
        onPrimary: Colors.white,
        secondary: c.acento2,
        surface: c.superficie,
        error: c.error,
      ).copyWith(
        surfaceContainerHighest: c.superficie2,
        surfaceContainerHigh: c.superficie2,
        surfaceContainer: c.superficie,
        surfaceContainerLow: c.superficie,
        outlineVariant: c.borde,
        onSurface: c.texto,
        onSurfaceVariant: c.suave,
        primaryContainer: c.acentoSuave,
        onPrimaryContainer: c.acento,
        secondaryContainer: c.acentoSuave,
        onSecondaryContainer: c.acento,
      );
  final redondo = RoundedRectangleBorder(borderRadius: BorderRadius.circular(14));
  const letra = TextStyle(fontFamily: 'Figtree');
  return ThemeData(
    fontFamily: 'Figtree',
    colorScheme: esquema,
    scaffoldBackgroundColor: c.fondo,
    extensions: [c],
    dividerColor: c.borde,
    dividerTheme: DividerThemeData(color: c.borde, space: 1, thickness: 1),
    splashFactory: InkSparkle.splashFactory,
    textTheme: TextTheme(
      headlineSmall: letra.copyWith(fontSize: 24, fontWeight: FontWeight.w700, letterSpacing: -.3, color: c.texto),
      titleLarge: letra.copyWith(fontSize: 20, fontWeight: FontWeight.w700, letterSpacing: -.2, color: c.texto),
      titleMedium: letra.copyWith(fontSize: 16, fontWeight: FontWeight.w600, color: c.texto),
      bodyLarge: letra.copyWith(fontSize: 15.5, height: 1.45, color: c.texto),
      bodyMedium: letra.copyWith(fontSize: 14, height: 1.4, color: c.texto),
      labelLarge: letra.copyWith(fontSize: 14.5, fontWeight: FontWeight.w600, letterSpacing: .1),
    ),
    appBarTheme: AppBarTheme(
      backgroundColor: c.fondo,
      surfaceTintColor: Colors.transparent,
      foregroundColor: c.texto,
      elevation: 0,
      scrolledUnderElevation: 0,
      centerTitle: false,
      titleTextStyle: letra.copyWith(color: c.texto, fontSize: 19, fontWeight: FontWeight.w700, letterSpacing: -.2),
    ),
    cardTheme: CardThemeData(
      color: c.superficie,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(20),
        side: BorderSide(color: c.borde),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(48, 48),
        shape: redondo,
        textStyle: letra.copyWith(fontSize: 15, fontWeight: FontWeight.w600),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(48, 46),
        shape: redondo,
        side: BorderSide(color: c.borde),
        foregroundColor: c.texto,
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(shape: redondo, foregroundColor: c.acento),
    ),
    iconButtonTheme: IconButtonThemeData(style: IconButton.styleFrom(foregroundColor: c.texto)),
    floatingActionButtonTheme: FloatingActionButtonThemeData(
      backgroundColor: c.acentoSuave,
      foregroundColor: brillo == Brightness.dark ? const Color(0xFFDCE6FF) : c.acento,
      elevation: 2,
      highlightElevation: 4,
      extendedTextStyle: letra.copyWith(fontSize: 16, fontWeight: FontWeight.w700, letterSpacing: .1),
      extendedPadding: const EdgeInsets.symmetric(horizontal: 22),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
    ),
    chipTheme: ChipThemeData(
      backgroundColor: c.superficie,
      selectedColor: c.acentoSuave,
      side: BorderSide(color: c.borde),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      labelStyle: letra.copyWith(fontSize: 13.5, fontWeight: FontWeight.w500, color: c.texto),
      secondaryLabelStyle: letra.copyWith(fontSize: 13.5, fontWeight: FontWeight.w600, color: c.acento),
      checkmarkColor: c.acento,
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: c.superficie2,
      surfaceTintColor: Colors.transparent,
      indicatorColor: c.acentoSuave,
      indicatorShape: const StadiumBorder(),
      elevation: 0,
      height: 72,
      labelTextStyle: WidgetStateProperty.resolveWith(
        (s) => letra.copyWith(
          fontSize: 12.5,
          fontWeight: s.contains(WidgetState.selected) ? FontWeight.w700 : FontWeight.w500,
          color: s.contains(WidgetState.selected) ? c.acento : c.suave,
        ),
      ),
      iconTheme: WidgetStateProperty.resolveWith(
        (s) => IconThemeData(color: s.contains(WidgetState.selected) ? c.acento : c.suave, size: 24),
      ),
    ),
    drawerTheme: DrawerThemeData(
      backgroundColor: c.superficie,
      surfaceTintColor: Colors.transparent,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.horizontal(right: Radius.circular(24))),
    ),
    listTileTheme: ListTileThemeData(
      shape: const StadiumBorder(),
      selectedColor: c.acento,
      selectedTileColor: c.acentoSuave,
      iconColor: c.suave,
    ),
    bottomSheetTheme: BottomSheetThemeData(
      backgroundColor: c.superficie,
      surfaceTintColor: Colors.transparent,
      showDragHandle: true,
      dragHandleColor: c.borde,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(28))),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: c.superficie,
      surfaceTintColor: Colors.transparent,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(24)),
    ),
    popupMenuTheme: PopupMenuThemeData(
      color: c.superficie,
      surfaceTintColor: Colors.transparent,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: BorderSide(color: c.borde),
      ),
    ),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: brillo == Brightness.dark ? const Color(0xFFE8ECF4) : const Color(0xFF0B1324),
      contentTextStyle: letra.copyWith(color: brillo == Brightness.dark ? const Color(0xFF0B1324) : Colors.white),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
    ),
    segmentedButtonTheme: SegmentedButtonThemeData(
      style: SegmentedButton.styleFrom(
        selectedBackgroundColor: c.acentoSuave,
        selectedForegroundColor: c.acento,
        side: BorderSide(color: c.borde),
        shape: redondo,
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: c.superficie2,
      isDense: true,
      contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
      enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(14),
        borderSide: BorderSide(color: c.acento, width: 1.6),
      ),
      hintStyle: TextStyle(color: c.suave),
    ),
  );
}

/// Sistema, claro u oscuro; se recuerda en el celular.
class ControlTema extends ChangeNotifier {
  ControlTema([this.almacen]);
  final AlmacenTokens? almacen;
  static const _clave = 'tema';
  ThemeMode modo = ThemeMode.system;

  Future<void> cargar() async {
    final v = await almacen?.leer(_clave);
    modo = ThemeMode.values.where((m) => m.name == v).firstOrNull ?? ThemeMode.system;
    notifyListeners();
  }

  Future<void> cambiar(ThemeMode m) async {
    modo = m;
    notifyListeners();
    await almacen?.guardar(_clave, m.name);
  }
}
