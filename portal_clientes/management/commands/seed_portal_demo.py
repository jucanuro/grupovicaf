"""Datos ficticios para revisar el portal de clientes en local (solo DEBUG=True).

    python manage.py seed_portal_demo

Crea «Constructora Demo Portal SAC» con una cotización por responder, un proyecto en
ensayo (4 muestras, 2 de 4 ensayos listos) y otro terminado con su informe en PDF,
y la cuenta demo@cliente.pe ya aprobada, con una clave al azar que se imprime al final
(la segunda cuenta usa --clave si se pasa). Se puede repetir: borra y rehace solo lo que lleva el
prefijo DEMO-PORTAL.
"""
import datetime
import secrets
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from clientes.models import Cliente
from portal_clientes.models import CuentaPortal, MembresiaCliente
from proyectos.models import (DetalleSolicitudEnsayo, InformeFinal, MuestraDetalle, Proyecto, RecepcionMuestra,
                              ResultadoEnsayo, SolicitudEnsayo, TipoMuestra)
from servicios.models import Cotizacion, CotizacionDetalle, CotizacionGrupo, Servicio
from trabajadores.models import TrabajadorProfile

CORREO = 'demo@cliente.pe'
P = 'DEMO-PORTAL'


def ruc_demo():
    base = '2060000000'
    pesos = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    resto = 11 - sum(int(d) * p for d, p in zip(base, pesos)) % 11
    return base + str({10: 0, 11: 1}.get(resto, resto))


class Command(BaseCommand):
    help = "Datos ficticios del portal de clientes (solo DEBUG=True)."

    def add_arguments(self, parser):
        parser.add_argument('--clave', help="Clave de la cuenta demo (por defecto, una al azar).")

    def handle(self, *args, **opciones):
        clave = opciones.get('clave') or secrets.token_urlsafe(9)
        if not settings.DEBUG:
            raise CommandError("seed_portal_demo es solo para desarrollo (DEBUG=True).")
        servicios = list(Servicio.objects.filter(codigo_facturacion__regex=r'^(EC|ES|EA|ER)').order_by('codigo_facturacion')[:8]) \
            or list(Servicio.objects.order_by('id')[:8])
        tipos = list(TipoMuestra.objects.order_by('id'))
        tecnico = TrabajadorProfile.objects.order_by('id').first()
        recepcionista = User.objects.filter(is_superuser=True).order_by('id').first() or User.objects.order_by('id').first()
        if len(servicios) < 3 or not tipos or not tecnico or not recepcionista:
            raise CommandError("Faltan servicios, tipos de muestra o trabajadores en la base.")
        hoy = timezone.localdate()
        d = lambda n: hoy + datetime.timedelta(days=n)
        # (nombre del proyecto, cotización, días desde su emisión, tipo de muestra, nº de muestras, ensayos listos, entrega, informe)
        escenario = [
            ('Pavimento Jr. Amalia Puga',   'Aceptada', -150, 0, 8, 8, d(-128), True),
            ('Reservorio Sector La Collpa', 'Aceptada', -118, 1, 6, 6, d(-97),  True),
            ('Colegio Santa Teresita',      'Aceptada', -86,  0, 10, 10, d(-60), True),
            ('Puente Peatonal Río Mashcón', 'Aceptada', -52,  1, 12, 12, d(-28), True),
            ('Centro de Salud Baños del Inca', 'Aceptada', -30, 0, 9, 9, d(-8),  True),
            ('Edificio Los Álamos',         'Aceptada', -14,  0, 12, 7, d(4),   False),
            ('Almacén Parque Industrial',   'Aceptada', -9,   2, 6, 2, d(9),    False),
            ('Hospital Regional (ampliación)', 'Aceptada', -4, 1, 8, 0, d(15),  False),
        ]
        with transaction.atomic():
            self._limpiar()
            cliente = Cliente.objects.create(ruc=ruc_demo(), razon_social='Constructora Demo Portal SAC',
                                             persona_contacto='Ana Demo', correo_contacto=CORREO,
                                             direccion='Jr. Ejemplo 123, Cajamarca')
            for n, (nombre, estado, dias, t, cuantas, listos, entrega, con_informe) in enumerate(escenario):
                tipo = tipos[t % len(tipos)]
                items = servicios[:3] if t != 1 else servicios[1:4]
                cot = self._cotizacion(cliente, f'{P}-OF-{n + 1:02d}', estado, items, d(dias), 'Ensayos de laboratorio', nombre)
                sol = self._proyecto(cliente, cot, nombre, n, tipo, tecnico, recepcionista, cuantas, listos, entrega)
                if con_informe:
                    self._informe(sol, tecnico, fecha=timezone.now() - datetime.timedelta(days=max(1, -dias - 20)))
            # Cotizaciones: una por responder, una rechazada y una vencida.
            self._cotizacion(cliente, f'{P}-OF-20', 'Enviada', servicios[:3], d(-2), 'Ensayos de concreto y suelos',
                             'Edificio Los Álamos (segunda etapa)')
            self._cotizacion(cliente, f'{P}-OF-21', 'Enviada', servicios[:2], d(-6), 'Control de calidad de concreto',
                             'Losa deportiva Quinuamayo')
            self._cotizacion(cliente, f'{P}-OF-22', 'Rechazada', servicios[:2], d(-70), 'Estudio de canteras', 'Cantera Cajamarquina')
            self._cotizacion(cliente, f'{P}-OF-23', 'Enviada', servicios[:2], d(-45), 'Ensayos de agregados', 'Mejoramiento vial Namora')
            cuentas = [(CORREO, 'Ana', 'Demo', clave, 'Residente de obra'),
                       ('cliente.prueba@ejemplo.pe', 'Cliente', 'Prueba', opciones.get('clave') or secrets.token_urlsafe(9), 'Gerente')]
            for correo, nombres, apellidos, k, cargo in cuentas:
                User.objects.filter(username=correo).delete()
                user = User.objects.create_user(username=correo, email=correo, password=k, first_name=nombres,
                                                last_name=apellidos)
                cuenta = CuentaPortal.objects.create(user=user, dni='12345678', celular='987654321',
                                                     acepta_terminos_en=timezone.now(), correo_verificado_en=timezone.now())
                MembresiaCliente.objects.create(cuenta=cuenta, cliente=cliente, ruc=cliente.ruc, cargo=cargo,
                                                rol=MembresiaCliente.ROL_ADMINISTRADOR,
                                                razon_social_declarada=cliente.razon_social).aprobar(recepcionista)
                self.stdout.write(self.style.SUCCESS(f"Cuenta: {correo} / {k}"))
        self.stdout.write(self.style.SUCCESS("Listo."))

    def _limpiar(self):
        cliente = Cliente.objects.filter(razon_social='Constructora Demo Portal SAC').first()
        User.objects.filter(username=CORREO).delete()
        if cliente:
            InformeFinal.objects.filter(solicitud__cotizacion__cliente=cliente).delete()
            for s in SolicitudEnsayo.objects.filter(cotizacion__cliente=cliente):
                DetalleSolicitudEnsayo.objects.filter(solicitud=s).delete()
                s.delete()
            MuestraDetalle.objects.filter(recepcion__cotizacion__cliente=cliente).delete()
            RecepcionMuestra.objects.filter(cotizacion__cliente=cliente).delete()
            Proyecto.objects.filter(cliente=cliente).delete()
            for c in Cotizacion.objects.filter(cliente=cliente):
                CotizacionDetalle.objects.filter(grupo__cotizacion=c).delete()
                c.delete()
            cliente.delete()

    def _cotizacion(self, cliente, numero, estado, servicios, fecha, asunto, proyecto):
        c = Cotizacion.objects.create(cliente=cliente, numero_oferta=numero, estado=estado, fecha_generacion=fecha,
                                      asunto_servicio=asunto, proyecto_asociado=proyecto, persona_contacto='Ana Demo',
                                      correo_contacto=CORREO, telefono_contacto='987654321', plazo_entrega_dias=7)
        g = CotizacionGrupo.objects.create(cotizacion=c, nombre_grupo='Ensayos de laboratorio', orden=1)
        for i, s in enumerate(servicios):
            CotizacionDetalle.objects.create(grupo=g, servicio=s, descripcion_especifica=s.nombre,
                                             cantidad=4 if i == 0 else 2, precio_unitario=Decimal('35.00') * (i + 1))
        return c

    def _proyecto(self, cliente, cot, nombre, n, tipo, tecnico, recepcionista, cuantas, listos, entrega):
        proyecto = Proyecto.objects.create(cotizacion=cot, cliente=cliente, nombre_proyecto=nombre,
                                           codigo_proyecto=f'{P}-PRY-{n}', numero_muestras=cuantas,
                                           fecha_inicio=cot.fecha_generacion + datetime.timedelta(days=2),
                                           fecha_entrega_estimada=entrega,
                                           estado='FINALIZADO' if listos == cuantas else 'EN_CURSO')
        recibida = timezone.now() - datetime.timedelta(days=max(2, (timezone.localdate() - cot.fecha_generacion).days - 3))
        rec = RecepcionMuestra.objects.create(cotizacion=cot, procedencia='Obra en Cajamarca',
                                              responsable_cliente='Ana Demo', telefono='987654321',
                                              responsable_recepcion=recepcionista, fecha_recepcion=recibida)
        items = list(CotizacionDetalle.objects.filter(grupo__cotizacion=cot).order_by('id'))
        sol = SolicitudEnsayo.objects.create(codigo_solicitud=f'{P}-SOL-{n}', recepcion=rec, cotizacion=cot,
                                             fecha_entrega_programada=entrega, elaborado_por=tecnico,
                                             estado='finalizado' if listos == cuantas else ('proceso' if listos else 'pendiente'))
        elementos = ['columna eje A', 'columna eje B', 'zapata Z-1', 'losa nivel 1', 'viga V-2', 'muro placa', 'calzadura', 'cimiento corrido']
        for i in range(cuantas):
            item = items[i % len(items)]
            m = MuestraDetalle.objects.create(recepcion=rec, tipo_muestra=tipo, nro_item=i + 1,
                                              descripcion=f'{tipo.nombre} {i + 1} · {elementos[i % len(elementos)]}',
                                              masa_aprox=Decimal('12.5'), cantidad=1)
            d = DetalleSolicitudEnsayo.objects.create(solicitud=sol, muestra=m, servicio_cotizado=item,
                                                      descripcion_ensayo=item.servicio.nombre,
                                                      norma=getattr(item.servicio.norma, 'codigo', '') or 'ASTM C39',
                                                      tecnico_asignado=tecnico, fecha_entrega_programada=entrega)
            if i < listos:
                dia = recibida.date() + datetime.timedelta(days=3 + (i * max(1, (entrega - recibida.date()).days - 4)) // max(1, cuantas))
                ResultadoEnsayo.objects.create(detalle=d, estado=ResultadoEnsayo.ESTADO_APROBADO, fecha_ensayo=min(dia, timezone.localdate()))
            elif i == listos:
                ResultadoEnsayo.objects.create(detalle=d, estado=ResultadoEnsayo.ESTADO_BORRADOR)
        return sol

    def _informe(self, solicitud, firma, fecha=None):
        from weasyprint import HTML
        pdf = HTML(string=(
            "<h1 style='font-family:sans-serif'>Informe de ensayo (DEMO)</h1>"
            "<p style='font-family:sans-serif'>Documento ficticio para revisar el portal de clientes.</p>")).write_pdf()
        informe = InformeFinal(solicitud=solicitud, responsable_firma=firma, pdf_estado=InformeFinal.PDF_LISTO,
                               fecha_emision=fecha or timezone.now() - datetime.timedelta(days=3))
        informe.archivo_pdf.save(f'{P}-informe.pdf', ContentFile(pdf), save=False)
        informe.save()
