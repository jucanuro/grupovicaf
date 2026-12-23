"""Saca de la Bandeja de entrada los correos que la propia cuenta envió.

Antes de este arreglo, cuando una cuenta iba en Para, CC o CCO de su propio correo, SES lo entregaba
con otro Message-ID y la copia volvía por Cloudflare como si fuera un correo recibido: los enviados
quedaban mezclados en la Bandeja de entrada.

    python manage.py reubicar_enviados                 # solo informa (no cambia nada)
    python manage.py reubicar_enviados --cuenta informes@grupovicaf.com
    python manage.py reubicar_enviados --aplicar

Para cada mensaje de la Bandeja de entrada cuyo remitente es la misma cuenta:
- si es la copia de un correo que ya está en Enviados (mismo id de SES, o mismo asunto y hora de envío),
  va a la Papelera (no se borra nada: se puede recuperar);
- si no lo está (salió desde otro programa), pasa a Enviados como enviado.
Los que llegaron sin firma (`sin_verificar`) solo se informan: podrían ser suplantaciones.
Cada movimiento queda en la bitácora del hilo. Es idempotente.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import F

from correo.mensajeria import carpeta, registrar_evento
from correo.models import Carpeta, CuentaCorreo, EventoMensaje, Mensaje
from correo.recepcion import enviado_original


class Command(BaseCommand):
    help = 'Mueve a Enviados (o a la Papelera, si son copias) los correos propios que quedaron en la Bandeja de entrada.'

    def add_arguments(self, parser):
        parser.add_argument('--aplicar', action='store_true', help='Mover de verdad (sin esto solo informa).')
        parser.add_argument('--cuenta', help='Solo esta cuenta (dirección).')

    def handle(self, *args, **opciones):
        cuentas = CuentaCorreo.objects.all()
        if opciones.get('cuenta'):
            cuentas = cuentas.filter(direccion=opciones['cuenta'].lower())
            if not cuentas.exists():
                raise CommandError(f'No existe la cuenta {opciones["cuenta"]}.')
        aplicar = opciones['aplicar']
        a_enviados = a_papelera = dudosos = 0
        for cuenta in cuentas.order_by('direccion'):
            propios = (Mensaje.objects.filter(cuenta=cuenta, carpeta__tipo=Carpeta.ENTRADA,
                                              estado_envio=Mensaje.RECIBIDO, de=F('cuenta__direccion'))
                       .select_related('hilo').order_by('fecha'))
            for m in propios:
                if m.sin_verificar:
                    dudosos += 1
                    self.stdout.write(f'  ? {cuenta.direccion} #{m.pk} {m.asunto[:60]!r}: sin firma, se deja')
                    continue
                original = enviado_original(cuenta, message_id=m.message_id, asunto=m.asunto, fecha=m.fecha)
                if original:
                    a_papelera += 1
                    destino, accion = Carpeta.PAPELERA, f'copia del enviado #{original.pk} → Papelera'
                else:
                    a_enviados += 1
                    destino, accion = Carpeta.ENVIADOS, 'enviado desde otro programa → Enviados'
                self.stdout.write(f'  {cuenta.direccion} #{m.pk} {m.fecha:%Y-%m-%d %H:%M} {m.asunto[:60]!r}: {accion}')
                if not aplicar:
                    continue
                with transaction.atomic():
                    nueva = carpeta(cuenta, destino)
                    cambios = {'carpeta': nueva, 'leido': True}
                    if destino == Carpeta.ENVIADOS:
                        cambios['estado_envio'] = Mensaje.ENVIADO
                    Mensaje.objects.filter(pk=m.pk).update(**cambios)
                    registrar_evento(m.hilo, EventoMensaje.MOVIO, None, m, carpeta=nueva.nombre,
                                     motivo='Correo propio que había entrado a la Bandeja de entrada')
        estilo = self.style.SUCCESS if aplicar else self.style.WARNING
        verbo = 'movidos' if aplicar else 'por mover'
        self.stdout.write(estilo(
            f'{a_enviados} a Enviados y {a_papelera} copias a la Papelera {verbo}; {dudosos} sin firma no se tocan.'
            + ('' if aplicar else ' Corre con --aplicar para moverlos.')))
