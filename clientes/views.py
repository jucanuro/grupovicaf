from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.db.models import Q
from django.utils import timezone
from django.db import IntegrityError
from django.core.paginator import Paginator
from django.http import JsonResponse, HttpResponseForbidden
import logging

from trabajadores.permissions import permiso_requerido, trabajador_tiene_permiso
from .models import Cliente


logger = logging.getLogger(__name__)


@login_required
@permiso_requerido('clientes.ver')
def lista_clientes(request):
    query = request.GET.get('q')
    clientes = Cliente.objects.all().select_related('creado_por').order_by('-creado_en')

    if query:
        clientes = clientes.filter(
            Q(codigo_confidencial__icontains=query) |
            Q(razon_social__icontains=query) |
            Q(ruc__icontains=query) |
            Q(persona_contacto__icontains=query) |
            Q(correo_contacto__icontains=query)
        ).distinct()

    paginator = Paginator(clientes, 9)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'clientes': page_obj,
        'query': query,
        # Activa el buscador acotado en el encabezado (cabecera_base.html).
        'header_search': {
            'id': 'buscar-clientes',
            'placeholder': 'Buscar cliente por nombre, RUC o código...',
        },
    }

    # Filtrado en vivo (lista_buscador.js): devolver solo el parcial de la tabla.
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return render(request, 'clientes/includes/clientes_tabla.html', context)

    return render(request, 'clientes/clientes_list.html', context)


@login_required
@permiso_requerido('clientes.ver')
def buscar_clientes_api(request):
    try:
        query = request.GET.get('q', '').strip()

        if len(query) > 100:
            return JsonResponse({'error': 'La consulta no puede exceder 100 caracteres.'}, status=400)

        import re
        if re.search(r'[<>]', query):
            logger.warning(f"Intento de XSS en buscar_clientes_api por usuario {request.user.username}")
            return JsonResponse({'error': 'Caracteres no permitidos detectados.'}, status=400)

        clientes_qs = Cliente.objects.filter(
            Q(codigo_confidencial__icontains=query) |
            Q(razon_social__icontains=query) |
            Q(ruc__icontains=query) |
            Q(persona_contacto__icontains=query) |
            Q(correo_contacto__icontains=query)
        ).only(
            'pk',
            'codigo_confidencial',
            'razon_social',
            'ruc',
            'persona_contacto',
            'correo_contacto',
            'creado_en',
            'logo_empresa'
        )[:10]

        resultados = []

        for cliente in clientes_qs:
            resultados.append({
                'pk': cliente.pk,
                'codigo_confidencial': cliente.codigo_confidencial,
                'razon_social': cliente.razon_social,
                'ruc': cliente.ruc,
                'persona_contacto': cliente.persona_contacto,
                'correo_contacto': cliente.correo_contacto,
                'creado_en': timezone.localtime(cliente.creado_en).strftime("%d %b %Y") if cliente.creado_en else 'N/A',
                'logo_url': cliente.logo_empresa.url if cliente.logo_empresa else None,
            })

        if len(query) > 50:
            logger.info(
                f"Consulta larga en buscar_clientes_api por usuario {request.user.username}: {query[:50]}..."
            )

        return JsonResponse(resultados, safe=False)

    except Exception as e:
        logger.error(f"Error en buscar_clientes_api por usuario {request.user.username}: {str(e)}")
        return JsonResponse({'error': 'Error interno del servidor.'}, status=500)


@login_required
def crear_editar_cliente(request, pk=None):
    if pk:
        if not trabajador_tiene_permiso(request.user, 'clientes.editar'):
            return HttpResponseForbidden("No tienes permiso para editar clientes.")
    else:
        if not trabajador_tiene_permiso(request.user, 'clientes.crear'):
            return HttpResponseForbidden("No tienes permiso para crear clientes.")

    cliente = None

    if pk:
        cliente = get_object_or_404(Cliente, pk=pk)

    errors = {}
    data_cliente = cliente if cliente else {}

    if request.method == 'POST':
        data_cliente = request.POST.copy()

        ruc = (request.POST.get('ruc') or '').strip()
        razon_social = (request.POST.get('razon_social') or '').strip()

        # Misma regla que el alta rápida (crear_cliente_ajax): RUC o DNI de 8 a 11 dígitos y razón social de
        # 2 a 255 caracteres. Al editar, un RUC antiguo que no cambia no se vuelve a exigir.
        ruc_sin_cambio = cliente is not None and ruc == (cliente.ruc or '')
        if not ruc:
            errors['ruc'] = 'Escribe el RUC o DNI del cliente.'
        elif not ruc_sin_cambio and not (ruc.isdigit() and 8 <= len(ruc) <= 11):
            errors['ruc'] = 'El RUC debe tener entre 8 y 11 dígitos.'
        elif Cliente.objects.filter(ruc=ruc).exclude(pk=pk).exists():
            errors['ruc'] = 'Ya existe un cliente con este número de RUC.'

        if len(razon_social) < 2:
            errors['razon_social'] = 'Escribe la razón social del cliente.'
        elif len(razon_social) > 255:
            errors['razon_social'] = 'La razón social no puede pasar de 255 caracteres.'
        elif Cliente.objects.filter(razon_social=razon_social).exclude(pk=pk).exists():
            errors['razon_social'] = 'Ya existe un cliente con esta Razón Social.'

        if not errors:
            try:
                direccion = request.POST.get('direccion')
                sitio_web = request.POST.get('sitio_web')
                persona_contacto = request.POST.get('persona_contacto')
                cargo_contacto = request.POST.get('cargo_contacto')
                celular_contacto = request.POST.get('celular_contacto')
                correo_contacto = request.POST.get('correo_contacto')
                activo = request.POST.get('activo') == 'on'

                logo_empresa_file = request.FILES.get('logo_empresa')
                firma_electronica_file = request.FILES.get('firma_electronica')

                if cliente:
                    cliente.razon_social = razon_social
                    cliente.ruc = ruc
                    cliente.direccion = direccion
                    cliente.sitio_web = sitio_web
                    cliente.persona_contacto = persona_contacto
                    cliente.cargo_contacto = cargo_contacto
                    cliente.celular_contacto = celular_contacto
                    cliente.correo_contacto = correo_contacto
                    cliente.activo = activo

                    if logo_empresa_file:
                        cliente.logo_empresa = logo_empresa_file

                    if firma_electronica_file:
                        cliente.firma_electronica = firma_electronica_file

                    cliente.save()
                    messages.success(request, f"Cliente '{razon_social}' actualizado exitosamente.")

                else:
                    Cliente.objects.create(
                        creado_por=request.user,
                        razon_social=razon_social,
                        ruc=ruc,
                        direccion=direccion,
                        sitio_web=sitio_web,
                        persona_contacto=persona_contacto,
                        cargo_contacto=cargo_contacto,
                        celular_contacto=celular_contacto,
                        correo_contacto=correo_contacto,
                        activo=activo,
                        logo_empresa=logo_empresa_file,
                        firma_electronica=firma_electronica_file
                    )

                    messages.success(request, f"Cliente '{razon_social}' creado exitosamente.")

                return redirect('clientes:lista_clientes')

            except IntegrityError:
                errors['general'] = 'Error de base de datos. El RUC o la Razón Social ya existen.'

            except Exception as e:
                errors['general'] = f'Ocurrió un error inesperado al guardar: {e}'

    context = {
        'cliente': cliente,
        'errors': errors,
        'data_cliente': data_cliente
    }

    return render(request, 'clientes/clientes_form.html', context)


@login_required
@permiso_requerido('clientes.eliminar')
def confirmar_eliminar_cliente(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)

    if request.method == 'POST':
        try:
            nombre = cliente.razon_social
            cliente.delete()

            messages.success(
                request,
                f"Cliente '{nombre}' eliminado permanentemente."
            )

            return redirect('clientes:lista_clientes')

        except IntegrityError:
            messages.error(
                request,
                f"No se pudo eliminar el cliente '{cliente.razon_social}'. Tiene datos relacionados (proyectos/cotizaciones) que impiden su eliminación."
            )

            return redirect('clientes:lista_clientes')

        except Exception as e:
            messages.error(
                request,
                f"Error al intentar eliminar el cliente: {e}"
            )

            return redirect('clientes:lista_clientes')

    return render(
        request,
        'clientes/clientes_confirm_delete.html',
        {'cliente': cliente}
    )


@require_POST
@login_required
def crear_cliente_ajax(request):
    if not trabajador_tiene_permiso(request.user, 'clientes.crear'):
        return JsonResponse(
            {
                'status': 'error',
                'message': 'No tienes permiso para crear clientes.'
            },
            status=403
        )

    try:
        ruc = request.POST.get('ruc', '').strip()
        razon_social = request.POST.get('razon_social', '').strip()
        direccion = request.POST.get('direccion', '').strip()
        persona_contacto = request.POST.get('persona_contacto', '').strip()
        cargo_contacto = request.POST.get('cargo_contacto', '').strip()
        celular_contacto = request.POST.get('celular_contacto', '').strip()
        correo_contacto = request.POST.get('correo_contacto', '').strip()

        if not ruc or len(ruc) < 8 or len(ruc) > 11:
            return JsonResponse({'status': 'error', 'message': 'El RUC debe tener entre 8 y 11 dígitos.'}, status=400)

        if not razon_social or len(razon_social) < 2 or len(razon_social) > 200:
            return JsonResponse({'status': 'error', 'message': 'Razón social debe tener entre 2 y 200 caracteres.'}, status=400)

        if len(direccion) > 300:
            return JsonResponse({'status': 'error', 'message': 'Dirección no puede exceder 300 caracteres.'}, status=400)

        if len(persona_contacto) > 100:
            return JsonResponse({'status': 'error', 'message': 'Persona de contacto no puede exceder 100 caracteres.'}, status=400)

        if len(cargo_contacto) > 100:
            return JsonResponse({'status': 'error', 'message': 'Cargo de contacto no puede exceder 100 caracteres.'}, status=400)

        if len(celular_contacto) > 20:
            return JsonResponse({'status': 'error', 'message': 'Celular no puede exceder 20 caracteres.'}, status=400)

        if len(correo_contacto) > 100:
            return JsonResponse({'status': 'error', 'message': 'Correo no puede exceder 100 caracteres.'}, status=400)

        import re

        campos_a_validar = [
            ruc,
            razon_social,
            direccion,
            persona_contacto,
            cargo_contacto,
            celular_contacto,
            correo_contacto
        ]

        for campo in campos_a_validar:
            if re.search(r'[<>]', campo):
                logger.warning(f"Intento de XSS en crear_cliente_ajax por usuario {request.user.username}")
                return JsonResponse({'status': 'error', 'message': 'Caracteres no permitidos detectados.'}, status=400)

        if Cliente.objects.filter(ruc=ruc).exists():
            return JsonResponse({'status': 'error', 'message': 'Ya existe un cliente con este RUC.'}, status=400)

        cliente = Cliente.objects.create(
            creado_por=request.user,
            ruc=ruc,
            razon_social=razon_social,
            direccion=direccion,
            persona_contacto=persona_contacto,
            cargo_contacto=cargo_contacto,
            celular_contacto=celular_contacto,
            correo_contacto=correo_contacto,
        )

        logger.info(
            f"Cliente creado exitosamente: {razon_social} (RUC: {ruc}) por usuario {request.user.username}"
        )

        return JsonResponse({
            'status': 'success',
            'id': cliente.pk,
            'ruc': cliente.ruc,
            'razon_social': cliente.razon_social,
            'persona_contacto': cliente.persona_contacto,
            'correo_contacto': cliente.correo_contacto,
            'celular_contacto': cliente.celular_contacto
        })

    except Exception as e:
        logger.error(f"Error al crear cliente por usuario {request.user.username}: {str(e)}")
        return JsonResponse({'status': 'error', 'message': 'Error interno del servidor.'}, status=500)