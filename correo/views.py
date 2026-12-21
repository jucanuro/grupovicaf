"""Vistas del host del LIMS (laboratorio.<dominio>): pantalla de entrada y
salto firmado hacia el correo."""
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse

from .cuentas import cuenta_de, cuentas_de, roles_de
from .models import AccesoCuenta
from .enlaces import crear_enlace, destino_seguro, url_correo
from .permisos import motivo_sin_correo, puede_entrar_correo
from core.modulos import CATALOGO, GRUPOS, modulos_de, url_de


VISIBLES = 3  # cuentas a la vista en la tarjeta Correos; el resto va como «+N»


@login_required
def inicio(request):
    """Inicio por módulos (HU-LIMS-59): una tarjeta por cada módulo que el rol permite.

    - Sin módulos: aviso de acceso pendiente.
    - Un solo módulo: se entra directo (salvo Correo sin cuentas, que muestra su aviso).
    - Correo trae sus cuentas (máximo 3 a la vista, el resto como «+N»).
    """
    user = request.user
    modulos = modulos_de(user)
    claves = {m.clave for m in modulos}
    ve_correo = 'correo' in claves
    entra_correo = ve_correo and puede_entrar_correo(user)

    if settings.CORREO_OMITIR_ENTRADA and len(modulos) == 1:
        unico = modulos[0]
        if unico.clave != 'correo' or entra_correo:
            return redirect(url_de(unico))

    cuentas = list(cuentas_de(user)) if ve_correo else []
    roles, textos = roles_de(user), {
        AccesoCuenta.LECTURA: 'Lectura', AccesoCuenta.GESTIONA: 'Gestiona', AccesoCuenta.ADMINISTRA: 'Administra',
    }
    for cuenta in cuentas:
        cuenta.rol_texto = textos.get(roles.get(cuenta.pk), '')

    kpis = _kpis(user, claves)
    tarjetas = [{'m': m, 'url': url_de(m), 'kpis': kpis.get(m.clave, [])} for m in modulos]
    # Agenda y Análisis no llevan tarjeta (siguen en el menú); si solo tiene esos, se muestran.
    tarjetas = [t for t in tarjetas if t['m'].en_inicio] or tarjetas
    grupos = [
        {'clave': clave, 'titulo': titulo, 'tarjetas': [t for t in tarjetas if t['m'].grupo == clave]}
        for clave, titulo in GRUPOS
    ]
    return render(request, 'correo/inicio.html', {
        'modulos': modulos,
        'grupos': [g for g in grupos if g['tarjetas']],
        'tarjetas': tarjetas,
        'claves': claves,
        've_correo': ve_correo,
        'entra_correo': entra_correo,
        'cuentas': cuentas,
        'cuentas_visibles': cuentas[:VISIBLES],
        'cuentas_resto': max(0, len(cuentas) - VISIBLES),
        'total_no_leidos': sum(c.no_leidos for c in cuentas),
        'nombre_usuario': _nombre(user),
        'lab_atajos': _atajos_laboratorio(user) if 'laboratorio' in claves else [],
        'saludo': _saludo(),
        'total_modulos': len(CATALOGO),
    })


def _atajos_laboratorio(user):
    """Áreas del laboratorio que el rol ve (solo texto en la tarjeta)."""
    from trabajadores.permissions import trabajador_tiene_permiso as tiene
    areas = (('Cotizaciones', 'cotizaciones.ver'), ('Proyectos', 'proyectos.ver'), ('Muestras', 'muestras.ver'),
             ('Ensayos', 'ensayos.ver'), ('Informes', 'informes.ver'), ('Dashboard', 'dashboard.ver'))
    return [nombre for nombre, permiso in areas if tiene(user, permiso)]


def _kpis(user, claves):
    """Números de las tarjetas de Gestión: solo de módulos visibles; «—» = aún sin datos propios."""
    from clientes.models import Cliente
    from trabajadores.models import RolTrabajador, TrabajadorProfile
    from trabajadores.permissions import trabajador_tiene_permiso as tiene
    kpis = {}
    if 'clientes' in claves:
        kpis['clientes'] = [(Cliente.objects.filter(activo=True).count(), 'clientes activos')]
    if 'personal' in claves:
        kpis['personal'] = [(TrabajadorProfile.objects.filter(user__is_active=True).count(), 'trabajadores')]
        if tiene(user, 'roles.permisos'):
            kpis['personal'].append((RolTrabajador.objects.count(), 'roles'))
    if 'capacitaciones' in claves:
        from django.utils import timezone

        from capacitaciones.models import Capacitacion, PerfilCapacitacion
        anio = timezone.localdate().year
        kpis['capacitaciones'] = [
            (Capacitacion.objects.filter(fecha_programada__year=anio).exclude(estado=Capacitacion.CANCELADA).count(),
             f'en el plan {anio}'),
            (PerfilCapacitacion.objects.filter(activo=True).count(), 'personas'),
        ]
    return kpis


def _saludo():
    from django.utils import timezone
    hora = timezone.localtime().hour
    return 'Buenos días' if hora < 12 else 'Buenas tardes' if hora < 19 else 'Buenas noches'


@login_required
def abrir(request):
    """Emite el enlace firmado y redirige al host del correo.

    ?cuenta=<slug> abre esa cuenta; ?next=/ruta abre una ruta interna del
    correo (la usa el login del host de correo para volver a donde estaba).
    """
    if not puede_entrar_correo(request.user):
        return render(request, 'correo/sin_acceso.html', {'motivo': motivo_sin_correo(request.user)}, status=403)

    slug = request.GET.get('cuenta')
    if slug:
        if cuenta_de(request.user, slug) is None:
            raise Http404('Cuenta no disponible.')
        destino = reverse('bandeja_cuenta', urlconf='grupovicaf.urls_correo', args=[slug])
    elif 'next' not in request.GET and not cuentas_de(request.user).exists():
        # Administra el correo pero aún no tiene cuentas: directo a crearlas.
        destino = reverse('admin_cuentas', urlconf='grupovicaf.urls_correo')
    else:
        destino = destino_seguro(request.GET.get('next', '/'))

    token = crear_enlace(request.user, destino)
    entrar = reverse('entrar', urlconf='grupovicaf.urls_correo')
    return redirect(url_correo(request, entrar, t=token))


def _nombre(user):
    perfil = getattr(user, 'trabajadorprofile', None)
    return (getattr(perfil, 'nombre_completo', '') or user.get_full_name() or user.username).split(' ')[0]
