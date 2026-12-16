"""Datos ficticios para revisar el portal de clientes en local (solo DEBUG=True).

    python manage.py seed_portal_demo

Crea «Constructora Demo Portal SAC» con una cotización por responder, un proyecto en
ensayo (4 muestras, 2 de 4 ensayos listos) y otro terminado con su informe en PDF,
y la cuenta demo@cliente.pe ya aprobada, con una clave al azar que se imprime al final
(o la que se pase con --clave). Se puede repetir: borra y rehace solo lo que lleva el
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
        servicios = list(Servicio.objects.order_by('id')[:3])
        tipo = TipoMuestra.objects.order_by('id').first()
        tecnico = TrabajadorProfile.objects.order_by('id').first()
        recepcionista = User.objects.filter(is_superuser=True).order_by('id').first() or User.objects.order_by('id').first()
        if len(servicios) < 2 or not tipo or not tecnico or not recepcionista:
            raise CommandError("Faltan servicios, tipos de muestra o trabajadores en la base.")
        with transaction.atomic():
            self._limpiar()
            cliente = Cliente.objects.create(ruc=ruc_demo(), razon_social='Constructora Demo Portal SAC',
                                             persona_contacto='Ana Demo', correo_contacto=CORREO,
                                             direccion='Jr. Ejemplo 123, Cajamarca')
            hoy = timezone.localdate()
            self._cotizacion(cliente, f'{P}-OF-03', 'Enviada', servicios, hoy - datetime.timedelta(days=2),
                             'Ensayos de concreto y suelos', 'Edificio Los Álamos (ampliación)')
            c1 = self._cotizacion(cliente, f'{P}-OF-02', 'Aceptada', servicios, hoy - datetime.timedelta(days=10),
                                  'Compresión de probetas', 'Edificio Los Álamos')
            c0 = self._cotizacion(cliente, f'{P}-OF-01', 'Aceptada', servicios[:1], hoy - datetime.timedelta(days=40),
                                  'Compresión de probetas', 'Pavimento Jr. Amalia Puga')
            self._proyecto(cliente, c1, 'Edificio Los Álamos', 1, tipo, tecnico, recepcionista, listos=2,
                           entrega=hoy + datetime.timedelta(days=4))
            sol = self._proyecto(cliente, c0, 'Pavimento Jr. Amalia Puga', 0, tipo, tecnico, recepcionista, listos=4,
                                 entrega=hoy - datetime.timedelta(days=20))
            self._informe(sol, tecnico)
            user = User.objects.create_user(username=CORREO, email=CORREO, password=clave, first_name='Ana',
                                            last_name='Demo')
            cuenta = CuentaPortal.objects.create(user=user, dni='12345678', celular='987654321',
                                                 acepta_terminos_en=timezone.now(), correo_verificado_en=timezone.now())
            MembresiaCliente.objects.create(cuenta=cuenta, cliente=cliente, ruc=cliente.ruc, cargo='Residente de obra',
                                            rol=MembresiaCliente.ROL_ADMINISTRADOR, razon_social_declarada=cliente.razon_social
                                            ).aprobar(recepcionista)
        self.stdout.write(self.style.SUCCESS(f"Listo. Entra con {CORREO} / {clave}"))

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

    def _proyecto(self, cliente, cot, nombre, n, tipo, tecnico, recepcionista, listos, entrega):
        proyecto = Proyecto.objects.create(cotizacion=cot, cliente=cliente, nombre_proyecto=nombre,
                                           codigo_proyecto=f'{P}-PRY-{n}', numero_muestras=4,
                                           fecha_inicio=cot.fecha_generacion + datetime.timedelta(days=2),
                                           fecha_entrega_estimada=entrega, estado='EN_CURSO')
        rec = RecepcionMuestra.objects.create(cotizacion=cot, procedencia='Obra en Cajamarca',
                                              responsable_cliente='Ana Demo', telefono='987654321',
                                              responsable_recepcion=recepcionista,
                                              fecha_recepcion=timezone.now() - datetime.timedelta(days=5 + 20 * (1 - n)))
        item = CotizacionDetalle.objects.filter(grupo__cotizacion=cot).order_by('id').first()
        sol = SolicitudEnsayo.objects.create(codigo_solicitud=f'{P}-SOL-{n}', recepcion=rec, cotizacion=cot,
                                             fecha_entrega_programada=entrega, elaborado_por=tecnico,
                                             estado='finalizado' if listos == 4 else 'proceso')
        for i in range(4):
            m = MuestraDetalle.objects.create(recepcion=rec, tipo_muestra=tipo, nro_item=i + 1,
                                              descripcion=f'Probeta {i + 1} · columna eje {"ABCD"[i]}',
                                              masa_aprox=Decimal('12.5'), cantidad=1)
            d = DetalleSolicitudEnsayo.objects.create(solicitud=sol, muestra=m, servicio_cotizado=item,
                                                      descripcion_ensayo=item.servicio.nombre,
                                                      norma=getattr(item.servicio.norma, 'codigo', '') or 'ASTM C39',
                                                      tecnico_asignado=tecnico, fecha_entrega_programada=entrega)
            if i < listos:
                ResultadoEnsayo.objects.create(detalle=d, estado=ResultadoEnsayo.ESTADO_APROBADO,
                                               fecha_ensayo=entrega - datetime.timedelta(days=3 + 9 * i))
            elif i == listos:
                ResultadoEnsayo.objects.create(detalle=d, estado=ResultadoEnsayo.ESTADO_BORRADOR)
        return sol

    def _informe(self, solicitud, firma):
        from weasyprint import HTML
        pdf = HTML(string=(
            "<h1 style='font-family:sans-serif'>Informe de ensayo (DEMO)</h1>"
            "<p style='font-family:sans-serif'>Documento ficticio para revisar el portal de clientes.</p>")).write_pdf()
        informe = InformeFinal(solicitud=solicitud, responsable_firma=firma, pdf_estado=InformeFinal.PDF_LISTO,
                               fecha_emision=timezone.now() - datetime.timedelta(days=3))
        informe.archivo_pdf.save(f'{P}-informe.pdf', ContentFile(pdf), save=False)
        informe.save()
