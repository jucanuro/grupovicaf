/// Configuración que se fija al compilar con --dart-define (nada de secretos en el código).
///
///   flutter run --dart-define=API_URL=http://10.0.2.2:8100/api/v1
///   flutter build apk --dart-define=API_URL=https://laboratorio.grupovicaf.com/api/v1
class Config {
  /// Raíz de la API v1, sin barra al final.
  static const apiUrl = String.fromEnvironment(
    'API_URL',
    defaultValue: 'https://laboratorio.grupovicaf.com/api/v1',
  );

  /// Firebase (avisos push). Sin estos valores la app funciona igual, sin avisos.
  static const fcmApiKey = String.fromEnvironment('FCM_API_KEY');
  static const fcmAppId = String.fromEnvironment('FCM_APP_ID');
  static const fcmSenderId = String.fromEnvironment('FCM_SENDER_ID');
  static const fcmProyecto = String.fromEnvironment('FCM_PROYECTO');

  static bool get pushConfigurado =>
      fcmApiKey.isNotEmpty && fcmAppId.isNotEmpty && fcmSenderId.isNotEmpty && fcmProyecto.isNotEmpty;

  /// Igual que la API: bandeja de 20 en 20 (Decisión Gerente 2026-12-03).
  static const porPagina = 20;
}
