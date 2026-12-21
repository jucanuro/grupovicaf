"""Catálogo de módulos del inicio (HU-LIMS-59) y quién ve cada uno.

Cada módulo se muestra solo si el rol tiene su permiso `.ver` (el superusuario
los ve todos). Agregar un módulo = agregar una fila aquí; la plantilla no cambia.
La regla vale solo para mostrar la tarjeta: la seguridad real sigue en cada vista.
"""
from dataclasses import dataclass

from django.urls import reverse

from trabajadores.permissions import trabajador_tiene_permiso

# Módulos de permisos que NO cuentan como «Laboratorio». Todo lo demás sí
# (cotizaciones, proyectos, muestras, ensayos, informes, servicios, equipos…).
MODULOS_APARTE = frozenset({
    'correo', 'contabilidad', 'documentos', 'calendario', 'clientes',
    'trabajadores', 'roles', 'reportes', 'capacitaciones',
})


@dataclass(frozen=True)
class Modulo:
    clave: str
    nombre: str
    descripcion: str
    grupo: str            # 'operacion' | 'gestion'
    icono: str
    color: str
    permisos: tuple = ()  # basta uno
    url_name: str = ''
    url_args: tuple = ()
    nuevo: bool = False
    en_construccion: bool = False
    en_inicio: bool = True  # False = sigue en el menú, pero sin tarjeta en el inicio


CATALOGO = (
    Modulo('correo', 'Correo', 'Correo institucional por cuenta', 'operacion', 'correo', 'coral',
           permisos=('correo.ver',), url_name='correo:abrir'),
    Modulo('laboratorio', 'Laboratorio', 'Muestras, ensayos de suelos e informes', 'operacion', 'lab', 'verde',
           url_name='dashboard'),  # su regla es especial (ver `ve_laboratorio`)
    Modulo('agenda', 'Agenda', 'Calendario del equipo y entregas', 'operacion', 'agenda', 'cian',
           permisos=('calendario.ver',), url_name='actividades:calendario_dashboard', en_inicio=False),
    Modulo('analisis', 'Análisis', 'Indicadores, tablas y Gantt', 'operacion', 'analisis', 'rosa',
           permisos=('reportes.ver',), url_name='analisis:analisis', en_inicio=False),
    Modulo('contabilidad', 'Contabilidad y finanzas', 'Cobranzas, comprobantes y caja', 'gestion', 'conta', 'ambar',
           permisos=('contabilidad.ver',), url_name='modulo_pendiente', url_args=('contabilidad',),
           nuevo=True, en_construccion=True),
    Modulo('documentos', 'Administración', 'Contratos, auditoría y acreditación', 'gestion', 'docs',
           'cian', permisos=('documentos.ver',), url_name='modulo_pendiente', url_args=('administracion',),
           nuevo=True, en_construccion=True),
    Modulo('clientes', 'Clientes', 'Cartera, contactos y proyectos', 'gestion', 'clientes', 'rosa2',
           permisos=('clientes.ver',), url_name='clientes:lista_clientes'),
    Modulo('personal', 'Personal', 'Trabajadores, roles y permisos', 'gestion', 'personal', 'gris',
           permisos=('trabajadores.ver', 'roles.permisos'), url_name='trabajadores:lista_trabajadores'),
    # Su propio host, como el correo: la tarjeta abre con un enlace firmado de un solo uso (capacitaciones.views_lab).
    Modulo('capacitaciones', 'Capacitaciones', 'Plan anual, evaluaciones y eficacia del personal', 'gestion',
           'capac', 'ambar', permisos=('capacitaciones.ver', 'capacitaciones.administrar'),
           url_name='capacitaciones:abrir', nuevo=True),
)

GRUPOS = (('operacion', 'Operación'), ('gestion', 'Gestión'))


def _codigos_del_rol(user):
    if user.is_superuser:
        return None  # todos
    perfil = getattr(user, 'trabajadorprofile', None)
    if perfil is None:
        return set()
    return set(perfil.rol.permisos.filter(activo=True).values_list('codigo', flat=True))


def ve_laboratorio(user):
    """Algún permiso de un módulo que no sea de los «aparte» (conserva la regla de siempre)."""
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    perfil = getattr(user, 'trabajadorprofile', None)
    if perfil is None:
        return False
    return perfil.rol.permisos.exclude(modulo_sistema__codigo__in=MODULOS_APARTE).exists()


def modulos_de(user):
    """Módulos que la persona ve, en el orden del catálogo."""
    if not user.is_authenticated:
        return []
    codigos = _codigos_del_rol(user)
    visibles = []
    for m in CATALOGO:
        if m.clave == 'laboratorio':
            ok = ve_laboratorio(user)
        elif codigos is None:
            ok = True
        elif m.clave == 'capacitaciones':
            # Todo el personal de capacitaciones la ve (ahí tiene su portal), aunque su rol no tenga permisos.
            from capacitaciones.acceso import perfil_de
            ok = perfil_de(user) is not None or any(p in codigos for p in m.permisos)
        else:
            ok = any(p in codigos for p in m.permisos)
        if ok:
            visibles.append(m)
    return visibles


def url_de(modulo):
    return reverse(modulo.url_name, args=modulo.url_args)


def modulo_con_permiso(user, clave):
    return any(m.clave == clave for m in modulos_de(user))
