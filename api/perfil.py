"""Datos del usuario que la app puede ver: lista blanca de campos.

Nunca salen la firma electrónica, el RUC, montos ni vouchers (reglas 2 y 3 de
CLAUDE.md). Los permisos son los mismos códigos «módulo.acción» que usa
``trabajadores.permissions.trabajador_tiene_permiso`` en el LIMS web.
"""
from trabajadores.models import PermisoModulo, TrabajadorProfile


def permisos_de(user):
    """Códigos «módulo.acción» que el usuario tiene, ordenados.

    Coincide con ``trabajador_tiene_permiso``: el superusuario tiene todos;
    sin ficha de trabajador, ninguno.
    """
    if not user.is_authenticated or not user.is_active:
        return []
    if user.is_superuser:
        consulta = PermisoModulo.objects.all()
    else:
        perfil = TrabajadorProfile.objects.filter(user=user).select_related('rol').first()
        if perfil is None:
            return []
        consulta = perfil.rol.permisos.all()
    return sorted(set(consulta.values_list('codigo', flat=True)))


def perfil_de(user, request=None):
    perfil = (
        TrabajadorProfile.objects
        .filter(user=user)
        .select_related('rol')
        .only('id', 'nombre_completo', 'titulo_profesional', 'correo_contacto',
              'foto', 'debe_cambiar_clave', 'rol__id', 'rol__nombre')
        .first()
    )
    foto = None
    if perfil is not None and perfil.foto:
        foto = perfil.foto.url
        if request is not None:
            foto = request.build_absolute_uri(foto)
    nombre = (perfil.nombre_completo if perfil else '') or user.get_full_name() or user.get_username()
    return {
        'id': user.pk,
        'username': user.get_username(),
        'email': user.email or (perfil.correo_contacto if perfil else '') or '',
        'nombre_completo': nombre,
        'titulo_profesional': (perfil.titulo_profesional if perfil else '') or '',
        'foto': foto,
        'es_superusuario': user.is_superuser,
        'debe_cambiar_clave': bool(perfil and perfil.debe_cambiar_clave),
        'trabajador_id': perfil.pk if perfil else None,
        'rol': {'id': perfil.rol.pk, 'nombre': perfil.rol.nombre} if perfil else None,
        'permisos': permisos_de(user),
    }
