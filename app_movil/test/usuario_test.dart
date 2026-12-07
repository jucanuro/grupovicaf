import 'package:flutter_test/flutter_test.dart';
import 'package:vicaf/modelos/correo.dart';

import 'datos.dart';

void main() {
  test('el superusuario puede todo aunque su lista de permisos no traiga el código', () {
    final normal = Usuario.json(usuario());
    expect(normal.puede('calendario.crear'), isTrue); // lo trae su rol
    expect(normal.puede('cotizaciones.crear'), isFalse);
    final jefe = Usuario.json({...usuario(), 'es_superusuario': true, 'permisos': <String>[]});
    expect(jefe.puede('calendario.crear'), isTrue);
    expect(jefe.puede('lo.que.sea'), isTrue);
  });
}
