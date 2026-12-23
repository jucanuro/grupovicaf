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

Además, a lo recibido de otra cuenta VICAF le anota quién lo envió desde el sistema (`enviado_por`): a esa
persona ya no se le muestra como recibido (p. ej. lo que Raquel mandó de su cuenta personal a informes@ no
aparece en su Bandeja unificada). Si llegó a su propia cuenta personal, queda leído.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import F

from correo.mensajeria import carpeta, registrar_evento
from correo.models import AccesoCuenta, Carpeta, CuentaCorreo, EventoMensaje, Mensaje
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
        anotados = self.anotar_remitentes(cuentas, aplicar)
        estilo = self.style.SUCCESS if aplicar else self.style.WARNING
        verbo = 'movidos' if aplicar else 'por mover'
        self.stdout.write(estilo(
            f'{a_enviados} a Enviados y {a_papelera} copias a la Papelera {verbo}; {dudosos} sin firma no se tocan; '
            f'{anotados} recibidos de otra cuenta VICAF {"anotados" if aplicar else "por anotar"} con quién los envió.'
            + ('' if aplicar else ' Corre con --aplicar para moverlos.')))

    def anotar_remitentes(self, cuentas, aplicar):
        por_direccion = {c.direccion: c for c in CuentaCorreo.objects.all()}
        recibidos = (Mensaje.objects.filter(cuenta__in=cuentas, estado_envio=Mensaje.RECIBIDO, enviado_por__isnull=True,
                                            de__in=list(por_direccion))
                     .exclude(de=F('cuenta__direccion')).exclude(carpeta__tipo=Carpeta.SPAM).select_related('cuenta'))
        anotados = 0
        for m in recibidos.order_by('fecha'):
            original = enviado_original(por_direccion[m.de], message_id=m.message_id, asunto=m.asunto, fecha=m.fecha)
            if original is None or original.creado_por_id is None:
                continue
            anotados += 1
            propia = m.cuenta.personal and AccesoCuenta.objects.filter(
                cuenta=m.cuenta, usuario_id=original.creado_por_id).exists()
            self.stdout.write(f'  {m.cuenta.direccion} #{m.pk} {m.fecha:%Y-%m-%d %H:%M} {m.asunto[:50]!r}: '
                              f'lo envió {original.creado_por} desde {m.de}' + (' (queda leído)' if propia else ''))
            if aplicar:
                cambios = {'enviado_por_id': original.creado_por_id}
                if propia:
                    cambios['leido'] = True
                Mensaje.objects.filter(pk=m.pk).update(**cambios)
        return anotados
