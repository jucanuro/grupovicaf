from .permissions import trabajador_tiene_permiso


def permisos_usuario(request):
    user = request.user

    if not user.is_authenticated:
        return {}

    permisos = {
        'puede_ver_dashboard': trabajador_tiene_permiso(user, 'dashboard.ver'),
        'puede_ver_administracion': trabajador_tiene_permiso(user, 'administracion.ver'),
        'puede_ver_clientes': trabajador_tiene_permiso(user, 'clientes.ver'),
        'puede_aprobar_portal': trabajador_tiene_permiso(user, 'clientes.aprobar'),
        'puede_ver_trabajadores': trabajador_tiene_permiso(user, 'trabajadores.ver'),
        'puede_ver_roles': trabajador_tiene_permiso(user, 'roles.ver'),
        'puede_ver_permisos': trabajador_tiene_permiso(user, 'roles.permisos'),
        'puede_ver_servicios': trabajador_tiene_permiso(user, 'servicios.ver'),
        'puede_ver_cotizaciones': trabajador_tiene_permiso(user, 'cotizaciones.ver'),
        'puede_ver_proyectos': trabajador_tiene_permiso(user, 'proyectos.ver'),
        'puede_ver_muestras': trabajador_tiene_permiso(user, 'muestras.ver'),
        'puede_ver_ensayos': trabajador_tiene_permiso(user, 'ensayos.ver'),
        'puede_registrar_ensayos': trabajador_tiene_permiso(user, 'ensayos.registrar'),
        'puede_ver_equipos': trabajador_tiene_permiso(user, 'equipos.ver'),
        'puede_aprobar_informes': trabajador_tiene_permiso(user, 'informes.aprobar'),
        'puede_ver_informes': trabajador_tiene_permiso(user, 'informes.ver'),
        'puede_ver_calendario': trabajador_tiene_permiso(user, 'calendario.ver'),
        'puede_ver_gantt': trabajador_tiene_permiso(user, 'gantt.ver'),
        'puede_ver_reportes': trabajador_tiene_permiso(user, 'reportes.ver'),
    }

    # Módulo en el que está la persona: Clientes y Personal son sistemas propios (HU-LIMS-59).
    namespace = getattr(getattr(request, 'resolver_match', None), 'namespace', '') or ''
    modulo = {'clientes': 'clientes', 'trabajadores': 'personal'}.get(namespace, 'lims')
    permisos['modulo_actual'] = modulo
    permisos['modulo_nombre'] = {'clientes': 'Clientes', 'personal': 'Personal'}.get(modulo, 'Laboratorio')

    permisos['total_modulos_visibles'] = sum(1 for value in permisos.values() if value is True)

    # Acceso directo al correo en la barra superior (no cuenta como módulo del sistema).
    from correo.permisos import puede_entrar_correo
    permisos['puede_ver_correo'] = puede_entrar_correo(user)
    # Igual para capacitaciones: solo quien está en su personal (activo).
    from capacitaciones.acceso import perfil_de
    permisos['puede_ver_capacitaciones'] = perfil_de(user) is not None

    return permisos