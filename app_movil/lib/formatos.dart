/// Fechas y tamaños como en la bandeja web (hora de Lima, la del celular).
library;

const _meses = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'set', 'oct', 'nov', 'dic'];

String _dos(int n) => n.toString().padLeft(2, '0');

/// Hoy: «09:41»; ayer: «Ayer»; este año: «3 dic»; antes: «03/12/25».
String fechaCorta(DateTime f, {DateTime? ahora}) {
  final h = ahora ?? DateTime.now();
  final hoy = DateTime(h.year, h.month, h.day);
  final dia = DateTime(f.year, f.month, f.day);
  if (dia == hoy) return '${_dos(f.hour)}:${_dos(f.minute)}';
  if (dia == hoy.subtract(const Duration(days: 1))) return 'Ayer';
  if (f.year == h.year) return '${f.day} ${_meses[f.month - 1]}';
  return '${_dos(f.day)}/${_dos(f.month)}/${_dos(f.year % 100)}';
}

/// «3 dic 2026, 09:41»
String fechaLarga(DateTime f) => '${f.day} ${_meses[f.month - 1]} ${f.year}, ${_dos(f.hour)}:${_dos(f.minute)}';

String tamano(int bytes) {
  if (bytes < 1024) return '$bytes B';
  if (bytes < 1024 * 1024) return '${(bytes / 1024).round()} KB';
  return '${(bytes / (1024 * 1024)).toStringAsFixed(1).replaceAll('.', ',')} MB';
}

/// Separa «a@x.com, b@y.com; c@z.com» en una lista limpia.
List<String> correos(String texto) =>
    texto.split(RegExp(r'[,;\s]+')).map((e) => e.trim().toLowerCase()).where((e) => e.isNotEmpty).toList();

final _correo = RegExp(r'^[^@\s]+@[^@\s]+\.[^@\s]+$');
bool correoValido(String c) => _correo.hasMatch(c);

const _mesesLargos = [
  'enero',
  'febrero',
  'marzo',
  'abril',
  'mayo',
  'junio',
  'julio',
  'agosto',
  'setiembre',
  'octubre',
  'noviembre',
  'diciembre',
];
const _diasLargos = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'];
const diasCortos = ['L', 'M', 'M', 'J', 'V', 'S', 'D'];

/// «diciembre 2026»
String mesAnio(DateTime f) => '${_mesesLargos[f.month - 1]} ${f.year}';

/// «viernes 5 de diciembre»
String diaLargo(DateTime f) => '${_diasLargos[f.weekday - 1]} ${f.day} de ${_mesesLargos[f.month - 1]}';

/// «09:30»
String hora(DateTime f) => '${_dos(f.hour)}:${_dos(f.minute)}';

bool mismoDia(DateTime a, DateTime b) => a.year == b.year && a.month == b.month && a.day == b.day;
