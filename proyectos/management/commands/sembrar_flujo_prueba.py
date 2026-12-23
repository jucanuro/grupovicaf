"""Datos de PRUEBA para recorrer todo el flujo del LIMS en local (solo DEBUG=True).

Cotización → proyecto → recepción de muestras → solicitud de ensayo → resultados (sesión, medidas,
carga, fotos) → revisión → informe emitido con PDF y QR. Nada es real: clientes ficticios con
correos @example.com (dominio reservado, nunca se entrega), fotos dibujadas y certificados de prueba.

No pisa lo que ya hay en la base: todo lo que crea lleva su marca y solo eso se borra con --reset.

    Clientes       RUC 209991000NN · razón social «… (PRUEBA)»
    Cotizaciones   PRB-OTE-2026-0NN (el proyecto es P-PRB-OTE-2026-0NN)
    Solicitudes    SOL-PRB-2026-0NN
    Usuarios       prueba.jefe, prueba.tecnico1, prueba.tecnico2, prueba.recepcion
    Roles          «PRUEBA · Jefe de laboratorio», «PRUEBA · Técnico», «PRUEBA · Recepción»

Escenarios (uno por cotización):
    01  6 probetas · informe EMITIDO (PDF + QR) y enviado
    02  3 probetas + 2 humedades · todo terminado, POR REVISAR
    03  4 probetas · EN PROCESO: 1 terminada, 1 devuelta con marcas, 1 a medias (sesión abierta hoy), 1 sin empezar
    04  6 probetas · solicitud POR INICIAR; 3 se rompen HOY (programa del día)
    05  3 probetas · aprobadas, informe en el editor SIN EMITIR
    06  3 probetas + 2 granulometrías · informe EMITIDO (PDF + QR), pendiente de envío
    07  recepción registrada, ensayos SIN ASIGNAR
    08  proyecto aprobado SIN MUESTRAS
    09  cotización ENVIADA (para aprobarla) · 10 cotización PENDIENTE

Uso:
    python manage.py sembrar_flujo_prueba            # crea (avisa si ya existen)
    python manage.py sembrar_flujo_prueba --reset    # borra solo lo de PRUEBA y lo vuelve a crear
"""
import io
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test import override_settings
from django.utils import timezone
from PIL import Image, ImageDraw

from clientes.models import Cliente
from proyectos.models import (
    BorradorInforme, DetalleSolicitudEnsayo, Equipo, FotoEnsayo, IncidenciaSolicitud, InformeFinal,
    MuestraDetalle, Proyecto, RecepcionMuestra, ResultadoEnsayo, SesionEnsayo, SolicitudEnsayo, TipoMuestra,
    UnidadMedida, VersionInforme,
)
from servicios.aprobacion import aceptar_y_crear_proyecto
from servicios.models import Cotizacion, CotizacionDetalle, CotizacionGrupo, Servicio
from trabajadores.models import AccionPermiso, ModuloSistema, PermisoModulo, RolTrabajador, TrabajadorProfile

CLAVE = 'Prueba.2026'
RUC_PREFIJO = '209991000'
OFERTA = 'PRB-OTE-2026-{:03d}'
SOLICITUD = 'SOL-PRB-2026-{:03d}'
USUARIOS = ['prueba.jefe', 'prueba.tecnico1', 'prueba.tecnico2', 'prueba.recepcion']

PERMISOS_TECNICO = [
    'dashboard.ver', 'ensayos.ver', 'ensayos.registrar', 'equipos.ver', 'informes.ver', 'calendario.ver',
]
PERMISOS_RECEPCION = [
    'dashboard.ver', 'clientes.ver', 'cotizaciones.ver', 'proyectos.ver', 'muestras.ver', 'muestras.crear',
    'muestras.editar', 'ensayos.ver', 'ensayos.ver_todos', 'ensayos.crear', 'ensayos.editar', 'calendario.ver',
]

CLIENTES = [
    # (razón social, contacto, celular, dirección)
    ('Constructora Los Andes (PRUEBA) SAC', 'Ing. Marco Salazar', '976000101', 'Jr. Del Comercio 120, Cajamarca'),
    ('Inversiones Cumbe (PRUEBA) EIRL', 'Arq. Lucía Vásquez', '976000102', 'Av. Atahualpa 845, Cajamarca'),
    ('Consorcio Vial Chonta (PRUEBA)', 'Ing. Raúl Cabrera', '976000103', 'Carretera a Baños del Inca km 4, Cajamarca'),
    ('Edificaciones Mollepampa (PRUEBA) SAC', 'Ing. Diana Terán', '976000104', 'Jr. Amalia Puga 410, Cajamarca'),
]


def jpeg_de_prueba(ancho, alto, titulo, subtitulo, color):
    """Foto dibujada (no real) con la proporción del recuadro."""
    img = Image.new('RGB', (ancho, alto), (236, 238, 241))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, ancho - 1, alto - 1], outline=(150, 155, 165), width=6)
    if ancho > alto:  # display de la prensa
        d.rectangle([ancho * 0.12, alto * 0.22, ancho * 0.88, alto * 0.78], fill=(25, 45, 110), outline=(40, 90, 200), width=8)
        d.text((ancho * 0.2, alto * 0.42), subtitulo, fill=(240, 60, 60))
    else:  # probeta cilíndrica
        x0, x1 = ancho * 0.25, ancho * 0.75
        d.rectangle([x0, alto * 0.2, x1, alto * 0.82], fill=color, outline=(90, 90, 90), width=4)
        d.ellipse([x0, alto * 0.16, x1, alto * 0.24], fill=tuple(min(255, c + 25) for c in color), outline=(90, 90, 90), width=4)
        d.text((ancho * 0.1, alto * 0.88), subtitulo, fill=(30, 30, 30))
    d.text((14, 14), "FOTO DE PRUEBA", fill=(200, 30, 30))
    d.text((14, 32), titulo, fill=(30, 30, 30))
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=80)
    return buf.getvalue()


class Command(BaseCommand):
    help = "Siembra datos de PRUEBA para recorrer todo el flujo del LIMS en local (solo DEBUG=True)."

    def add_arguments(self, parser):
        parser.add_argument('--reset', action='store_true', help="Borra solo los datos de PRUEBA y los vuelve a crear.")

    # ------------------------------------------------------------------ entrada
    def handle(self, *args, **opciones):
        if not settings.DEBUG:
            raise CommandError("sembrar_flujo_prueba es solo para desarrollo (DEBUG=True).")
        existe = Cliente.objects.filter(ruc__startswith=RUC_PREFIJO).exists()
        if existe and not opciones['reset']:
            raise CommandError("Ya hay datos de PRUEBA. Usa --reset para borrarlos y crearlos de nuevo.")
        if existe:
            self._borrar()

        self.hoy = timezone.localdate()
        self.pdfs = []
        # El QR del informe apunta al LIMS local (http://localhost:<puerto>/proyectos/v/<slug>/).
        url_local = f"http://localhost:{self._puerto()}"
        with override_settings(SITE_URL=url_local):
            with transaction.atomic():
                self._usuarios()
                self._catalogos()
                self._escenarios()
            for informe in self.pdfs:
                self._generar_pdf(informe)
        self._resumen()

    def _puerto(self):
        import os
        return os.environ.get('LAB_HOST_PORT') or '8100'

    # ------------------------------------------------------------------ borrar
    def _borrar(self):
        clientes = Cliente.objects.filter(ruc__startswith=RUC_PREFIJO)
        with transaction.atomic():
            solicitudes = SolicitudEnsayo.objects.filter(cotizacion__cliente__in=clientes)
            for inf in InformeFinal.objects.filter(solicitud__in=solicitudes):
                for archivo in (inf.archivo_pdf, inf.qr_code):
                    if archivo:
                        archivo.delete(save=False)
                inf.delete()
            for foto in FotoEnsayo.objects.filter(ensayo__detalle__solicitud__in=solicitudes):
                foto.imagen.delete(save=False)
            solicitudes.delete()  # líneas, resultados, fotos, borradores del informe
            SesionEnsayo.objects.filter(tecnico__user__username__in=USUARIOS).delete()
            Proyecto.objects.filter(cliente__in=clientes).delete()
            n = clientes.count()
            clientes.delete()  # cotizaciones, recepciones y muestras
        self.stdout.write(f"Borrados los datos de PRUEBA anteriores ({n} clientes).")

    # ------------------------------------------------------------------ usuarios
    def _rol(self, nombre, codigos=None):
        rol, _ = RolTrabajador.objects.get_or_create(nombre=nombre)
        if codigos is None:  # jefe: todos los permisos que existen
            rol.permisos.set(PermisoModulo.objects.all())
            return rol
        permisos = []
        for codigo in codigos:
            modulo, accion = codigo.split('.')
            m, _ = ModuloSistema.objects.get_or_create(codigo=modulo, defaults={'nombre': modulo.title()})
            a, _ = AccionPermiso.objects.get_or_create(codigo=accion, defaults={'nombre': accion.title()})
            p, _ = PermisoModulo.objects.get_or_create(modulo_sistema=m, accion=a)
            permisos.append(p)
        rol.permisos.set(permisos)
        return rol

    def _trabajador(self, username, rol, nombre, titulo=''):
        user, _ = User.objects.get_or_create(username=username)
        user.is_active = True
        user.first_name, user.last_name = nombre.split(' ', 1)
        user.email = f"{username}@example.com"
        user.set_password(CLAVE)
        user.save()
        perfil, _ = TrabajadorProfile.objects.update_or_create(
            user=user, defaults={'rol': rol, 'nombre_completo': nombre, 'titulo_profesional': titulo or None,
                                 'correo_contacto': user.email, 'debe_cambiar_clave': False},
        )
        return perfil

    def _usuarios(self):
        self.jefe = self._trabajador('prueba.jefe', self._rol('PRUEBA · Jefe de laboratorio'), 'Jefa Prueba Laboratorio', 'Ing.')
        rol_tec = self._rol('PRUEBA · Técnico', PERMISOS_TECNICO)
        self.tec1 = self._trabajador('prueba.tecnico1', rol_tec, 'Técnico Prueba Uno', 'Tec.')
        self.tec2 = self._trabajador('prueba.tecnico2', rol_tec, 'Técnica Prueba Dos', 'Tec.')
        self.recepcion = self._trabajador('prueba.recepcion', self._rol('PRUEBA · Recepción', PERMISOS_RECEPCION),
                                          'Recepción Prueba')

    # ------------------------------------------------------------------ catálogos
    def _servicio(self, codigo):
        s = Servicio.objects.filter(codigo_facturacion=codigo).select_related('norma', 'metodo').first()
        if s is None:
            raise CommandError(f"Falta el servicio {codigo} en el catálogo.")
        return s

    def _equipo(self, tipo, codigo_libro):
        e = (Equipo.objects.filter(tipo=tipo, activo=True, codigo__contains=codigo_libro).first()
             or Equipo.objects.filter(tipo=tipo, activo=True).first())
        if e is None:
            e = Equipo.objects.create(codigo=f"PRB-EQ-{tipo}-001", nombre=f"{dict(Equipo.TIPOS)[tipo]} (PRUEBA)", tipo=tipo)
        return e

    def _catalogos(self):
        self.ec = self._servicio('EC001')
        self.humedad = self._servicio('ES001')
        self.granulo = self._servicio('ES002')
        self.tipo_c = TipoMuestra.objects.get_or_create(sigla='C', defaults={'nombre': 'Concreto'})[0]
        self.tipo_s = TipoMuestra.objects.get_or_create(sigla='S', defaults={'nombre': 'Suelo'})[0]
        self.und = UnidadMedida.objects.filter(codigo='UND').first()
        self.kg = UnidadMedida.objects.filter(codigo='KG').first()
        self.equipos = {
            'prensa': self._equipo(Equipo.TIPO_PRENSA, 'PRC-001'),
            'balanza': self._equipo(Equipo.TIPO_BALANZA, 'BAL'),
            'vernier': self._equipo(Equipo.TIPO_VERNIER, 'VER-001'),
            'termohigrometro': self._equipo(Equipo.TIPO_TERMOHIGROMETRO, 'TMG-006'),
            'cuna': self._equipo(Equipo.TIPO_CUNA, 'CUÑ'),
            'escuadra': self._equipo(Equipo.TIPO_ESCUADRA, 'ESC'),
            'anillos': self._equipo(Equipo.TIPO_ANILLOS, 'ARE'),
            'neopreno': self._equipo(Equipo.TIPO_NEOPRENO, 'NEO'),
        }
        # Certificados y repetibilidad de prueba (incertidumbre y T/HR corregidas). Idempotente.
        call_command('cargar_certificados_prueba', stdout=io.StringIO())
        self.clientes = []
        for i, (razon, contacto, cel, direccion) in enumerate(CLIENTES, start=1):
            self.clientes.append(Cliente.objects.create(
                ruc=f"{RUC_PREFIJO}{i:02d}", razon_social=razon, persona_contacto=contacto,
                cargo_contacto='Residente de obra', celular_contacto=cel,
                correo_contacto=f"cliente{i}.prueba@example.com", direccion=direccion,
            ))

    # ------------------------------------------------------------------ piezas del flujo
    def _cotizacion(self, n, cliente, asunto, obra, items, estado='Aceptada', dias=40):
        """items: [(servicio, cantidad, precio)]."""
        cot = Cotizacion.objects.create(
            cliente=cliente, trabajador_responsable=self.jefe, numero_oferta=OFERTA.format(n),
            fecha_generacion=self.hoy - timedelta(days=dias), asunto_servicio=asunto, proyecto_asociado=obra,
            persona_contacto=cliente.persona_contacto, correo_contacto=cliente.correo_contacto,
            telefono_contacto=cliente.celular_contacto, estado='Pendiente' if estado == 'Aceptada' else estado,
            plazo_entrega_dias=15,
        )
        grupo = CotizacionGrupo.objects.create(cotizacion=cot, nombre_grupo='Ensayos de laboratorio', orden=1)
        for servicio, cantidad, precio in items:
            CotizacionDetalle.objects.create(
                grupo=grupo, servicio=servicio, descripcion_especifica=servicio.nombre,
                unidad_medida=servicio.unidad_base or 'Ensayo', cantidad=cantidad, precio_unitario=Decimal(precio),
            )
        cot.save()  # totales
        proyecto = None
        if estado == 'Aceptada':
            proyecto, _ = aceptar_y_crear_proyecto(cot, f"OP-PRB-{n:03d}")
            Proyecto.objects.filter(pk=proyecto.pk).update(
                nombre_proyecto=f"{obra} — {cliente.razon_social}"[:255],
                fecha_inicio=self.hoy - timedelta(days=dias - 2), estado='EN_CURSO',
                fecha_entrega_estimada=self.hoy + timedelta(days=15),
            )
            proyecto.refresh_from_db()
        return cot, proyecto

    def _recepcion(self, cot, dias_atras, obra):
        return RecepcionMuestra.objects.create(
            cotizacion=cot, procedencia=f"OBRA {obra}".upper(), responsable_cliente=cot.persona_contacto.upper(),
            telefono=cot.telefono_contacto,
            fecha_recepcion=timezone.make_aware(datetime.combine(self.hoy - timedelta(days=dias_atras), time(9, 30))),
            fecha_muestreo=self.hoy - timedelta(days=dias_atras), responsable_recepcion=self.recepcion.user,
            ubicacion_proyecto='Cajamarca, Cajamarca',
        )

    def _probetas(self, rec, cuantas, fabricacion, edades, elemento, fc=210):
        muestras = []
        base = rec.muestras.count()
        for k in range(cuantas):
            muestras.append(MuestraDetalle.objects.create(
                recepcion=rec, tipo_muestra=self.tipo_c, nro_item=base + k + 1,
                descripcion=f"Probeta de concreto 6\"x12\" — {elemento}", masa_aprox=Decimal('12.50'),
                cantidad=1, unidad_medida=self.und, codigo_cliente=f"P-{base + k + 1:02d}",
                elemento_estructural=elemento, fc_diseno=Decimal(fc), fecha_fabricacion=fabricacion,
                edad_ensayo_dias=edades[k % len(edades)], hora_moldeo=time(8, 0), estandar_probeta='6x12',
                material='Concreto', tipo_probeta='Probeta cilíndrica',
            ))
        return muestras

    def _suelos(self, rec, cuantas, calicata):
        base = rec.muestras.count()
        return [MuestraDetalle.objects.create(
            recepcion=rec, tipo_muestra=self.tipo_s, nro_item=base + k + 1,
            descripcion=f"Suelo de calicata {calicata}-{k + 1}, estrato E-1", masa_aprox=Decimal('5.00'),
            cantidad=1, unidad_medida=self.kg, codigo_cliente=f"{calicata}-{k + 1}", material='Suelo',
        ) for k in range(cuantas)]

    def _solicitud(self, n, rec, estado, entrega_dias=7, dias_atras=0):
        return SolicitudEnsayo.objects.create(
            codigo_solicitud=SOLICITUD.format(n), recepcion=rec, cotizacion=rec.cotizacion, estado=estado,
            fecha_solicitud=self.hoy - timedelta(days=dias_atras),
            fecha_entrega_programada=self.hoy + timedelta(days=entrega_dias), elaborado_por=self.recepcion,
            revisado_por=self.jefe,
        )

    def _lineas(self, sol, muestras, servicio, tecnico):
        item = CotizacionDetalle.objects.get(grupo__cotizacion=sol.cotizacion, servicio=servicio)
        norma = servicio.norma.codigo if servicio.norma_id else ''
        if servicio.codigo_facturacion == 'EC001' and 'C39' not in norma.upper():
            norma = 'ASTM C39/C39M'
        lineas = []
        for m in muestras:
            entrega = (m.fecha_ensayo_solicitada or sol.fecha_entrega_programada) + timedelta(days=1)
            lineas.append(DetalleSolicitudEnsayo.objects.create(
                solicitud=sol, muestra=m, servicio_cotizado=item, descripcion_ensayo=servicio.nombre[:255],
                norma=norma or 'NTP 339.127', metodo=(servicio.metodo.codigo if servicio.metodo_id else None),
                tecnico_asignado=tecnico, fecha_entrega_programada=entrega, aceptado_tecnico=True,
            ))
        return lineas

    def _sesion(self, tecnico, fecha, cerrada=True):
        sesion = SesionEnsayo(
            tecnico=tecnico, fecha=fecha, temperatura_inicial=Decimal('19.8'), humedad_inicial=Decimal('62.0'),
            neopreno_usos='12-13', comprobacion={c: esperado for c, _, _, esperado in SesionEnsayo.COMPROBACION},
            **self.equipos,
        )
        if cerrada:
            sesion.temperatura_final, sesion.humedad_final = Decimal('20.6'), Decimal('59.5')
        try:
            sesion.corregir_ambiente()
        except Exception:  # termohigrómetro sin certificado: queda la lectura cruda
            pass
        sesion.save()
        if cerrada:
            SesionEnsayo.objects.filter(pk=sesion.pk).update(
                cerrada_en=timezone.make_aware(datetime.combine(fecha, time(16, 30))))
            sesion.refresh_from_db()
        return sesion

    def _fotos(self, resultado, tipos=None):
        etiquetas = dict(FotoEnsayo.TIPOS)
        m = resultado.detalle.muestra
        for tipo in tipos or FotoEnsayo.TIPOS_COMPRESION:
            ancho, alto = (900, 350) if tipo == FotoEnsayo.TIPO_CARGA else (400, 700)
            sub = f"{resultado.carga_kn or '---'} kN" if tipo == FotoEnsayo.TIPO_CARGA else m.codigo_laboratorio
            color = (170, 170, 165) if m.tipo_muestra_id == self.tipo_c.pk else (150, 115, 80)
            foto = FotoEnsayo(ensayo=resultado, tipo=tipo, subido_por=resultado.detalle.tecnico_asignado.user)
            foto.imagen.save('foto.jpg', ContentFile(jpeg_de_prueba(ancho, alto, etiquetas[tipo], sub, color)), save=False)
            foto.save()

    def _medir(self, r, semilla):
        """Medidas y carga de una probeta 6x12 con f'c ≈ 210 kg/cm² (varía un poco por probeta)."""
        m = r.detalle.muestra
        edad = m.edad_ensayo_dias or 28
        madurez = {7: Decimal('0.70'), 14: Decimal('0.88')}.get(edad, Decimal('1.08'))
        r.masa_g = Decimal('12480') + semilla * 15
        r.d1 = Decimal('152.10') + Decimal(semilla % 3) / 10
        r.d2 = Decimal('152.30') - Decimal(semilla % 2) / 10
        r.l1, r.l2, r.l3 = Decimal('304.8'), Decimal('305.1'), Decimal('304.9')
        r.carga_kn = (Decimal('382.0') * madurez + semilla * Decimal('3.7')).quantize(Decimal('0.01'))
        r.tipo_fractura = [1, 2, 3, 1, 5, 2][semilla % 6]
        r.verif_perpendicularidad = True
        r.verif_planitud = True
        r.tipos_defecto = ''
        r.video_grabado = semilla % 2 == 0

    def _resultado(self, linea, estado, sesion=None, semilla=0, medir=True, fotos=True, fecha=None):
        """Registra un ensayo como lo haría el técnico. estado: borrador / terminado / aprobado."""
        m = linea.muestra
        r = ResultadoEnsayo.crear_para(linea)
        r.tecnico = linea.tecnico_asignado
        r.fecha_ensayo = fecha or m.fecha_ensayo_solicitada or (sesion.fecha if sesion else self.hoy)
        r.hora_ensayo = time(10, 0)
        r.sesion = sesion
        if r.es_compresion:
            if medir:
                self._medir(r, semilla)
                r.guardar_resultados()
        else:
            r.resumen = ("Contenido de humedad: 18,4 %." if linea.servicio_cotizado.servicio_id == self.humedad.pk
                         else "Suelo clasificado como SC (arena arcillosa): pasa N.º 200 = 38,2 %.")
        r.save()
        if fotos:
            self._fotos(r)
        if estado in ResultadoEnsayo.ESTADOS_CERRADOS:
            faltan = r.faltantes_para_terminar()
            if faltan:
                raise CommandError(f"{m.codigo_laboratorio}: falta {', '.join(faltan)}")
            r.estado = ResultadoEnsayo.ESTADO_TERMINADO
            r.terminado_en = timezone.make_aware(datetime.combine(r.fecha_ensayo, time(11, 0)))
            if r.es_compresion:
                r.guardar_incertidumbre()
            if estado == ResultadoEnsayo.ESTADO_APROBADO:
                r.estado = estado
                r.aprobado_por = self.jefe
                r.aprobado_en = r.terminado_en + timedelta(days=1)
            r.save()
            DetalleSolicitudEnsayo.objects.filter(pk=linea.pk).update(fecha_entrega_real=r.fecha_ensayo)
        return r

    def _emitir(self, sol, dias_atras, enviado=False):
        """Lo mismo que «Emitir» en el editor: borrador → código, QR, HTML congelado y PDF."""
        from proyectos.informe_editor import MODO_PDF, html_informe
        from proyectos.views_informe_editor import borrador_de

        borrador = borrador_de(sol, self.jefe)
        if dias_atras is None:  # aprobado, se deja en el editor sin emitir
            return None
        momento = timezone.now() - timedelta(days=dias_atras)
        informe = InformeFinal(solicitud=sol, responsable_firma=self.jefe, fecha_emision=momento,
                               pdf_estado=InformeFinal.PDF_GENERANDO)
        if enviado:
            informe.estado_envio, informe.canal_envio, informe.fecha_envio = 'enviado', 'correo', momento + timedelta(hours=3)
        informe.save()
        borrador.html_emitido = html_informe(borrador, MODO_PDF, informe=informe, firmante=self.jefe)
        borrador.estado = BorradorInforme.ESTADO_EMITIDO
        borrador.save(update_fields=['html_emitido', 'estado', 'actualizado_en'])
        VersionInforme.objects.create(borrador=borrador, numero=borrador.version, contenido=borrador.contenido,
                                      autor=self.jefe, nota=f"Emitido como {informe.codigo_informe}")
        self.pdfs.append(informe)
        return informe

    def _generar_pdf(self, informe):
        from proyectos.tasks import generar_informe_editor
        generar_informe_editor.apply(args=[informe.pk])
        informe.refresh_from_db()
        if informe.pdf_estado != InformeFinal.PDF_LISTO:
            self.stdout.write(self.style.WARNING(f"{informe.codigo_informe}: el PDF no se generó ({informe.pdf_error})."))

    # ------------------------------------------------------------------ escenarios
    def _escenarios(self):
        hoy = self.hoy
        a, b, c, d = self.clientes
        t1, t2 = self.tec1, self.tec2
        self.esc = {}

        # 01 · 6 probetas, informe emitido y enviado
        cot, p = self._cotizacion(1, a, "Control de calidad de concreto en obra", "Edificio Multifamiliar Los Pinos",
                                  [(self.ec, 6, '35.00')], dias=50)
        rec = self._recepcion(cot, 36, "Edificio Multifamiliar Los Pinos")
        fab = hoy - timedelta(days=36)
        muestras = self._probetas(rec, 6, fab, [7, 7, 14, 14, 28, 28], "Zapatas Z-1 a Z-3")
        sol = self._solicitud(1, rec, 'proceso', dias_atras=35)
        lineas = self._lineas(sol, muestras, self.ec, t1)
        sesiones = {}
        for i, ln in enumerate(lineas):
            f = ln.muestra.fecha_ensayo_solicitada
            sesiones.setdefault(f, self._sesion(t1, f))
            self._resultado(ln, ResultadoEnsayo.ESTADO_APROBADO, sesiones[f], semilla=i)
        sol.sincronizar_estado()
        Proyecto.objects.filter(pk=p.pk).update(estado='FINALIZADO')
        self.esc['01'] = (cot, sol, self._emitir(sol, 4, enviado=True))

        # 02 · 3 probetas + 2 humedades, todo terminado: por revisar
        cot, p = self._cotizacion(2, b, "Ensayos de concreto y suelos", "Vivienda Multifamiliar Cumbe",
                                  [(self.ec, 3, '35.00'), (self.humedad, 2, '25.00')], dias=20)
        rec = self._recepcion(cot, 10, "Vivienda Multifamiliar Cumbe")
        probetas = self._probetas(rec, 3, hoy - timedelta(days=10), [7], "Losa aligerada 2.º piso")
        suelos = self._suelos(rec, 2, 'C-1')
        sol = self._solicitud(2, rec, 'proceso', dias_atras=9)
        ses = self._sesion(t2, hoy - timedelta(days=3))
        for i, ln in enumerate(self._lineas(sol, probetas, self.ec, t2)):
            self._resultado(ln, ResultadoEnsayo.ESTADO_TERMINADO, ses, semilla=i + 2)
        for ln in self._lineas(sol, suelos, self.humedad, t1):
            self._resultado(ln, ResultadoEnsayo.ESTADO_TERMINADO, fecha=hoy - timedelta(days=2))
        sol.sincronizar_estado()
        self.esc['02'] = (cot, sol, None)

        # 03 · en proceso: terminada, devuelta con marcas, a medias (sesión abierta hoy) y sin empezar
        cot, p = self._cotizacion(3, c, "Resistencia de concreto en estructuras", "Puente Peatonal Río Chonta",
                                  [(self.ec, 4, '35.00')], dias=18)
        rec = self._recepcion(cot, 14, "Puente Peatonal Río Chonta")
        probetas = self._probetas(rec, 4, hoy - timedelta(days=14), [7, 7, 14, 14], "Estribo E-1")
        sol = self._solicitud(3, rec, 'proceso', dias_atras=13)
        l1, l2, l3, l4 = self._lineas(sol, probetas[:2], self.ec, t2) + self._lineas(sol, probetas[2:], self.ec, t1)
        ses_t2 = self._sesion(t2, hoy - timedelta(days=7))
        self._resultado(l1, ResultadoEnsayo.ESTADO_TERMINADO, ses_t2, semilla=1)
        dev = self._resultado(l2, ResultadoEnsayo.ESTADO_TERMINADO, ses_t2, semilla=4)
        ResultadoEnsayo.objects.filter(pk=dev.pk).update(  # «Devolver» del revisor
            estado=ResultadoEnsayo.ESTADO_BORRADOR, terminado_en=None,
            observacion_revision="Revisar la carga: no coincide con la foto del display.",
            marcas_revision={'carga_kn': "No coincide con la foto del display.",
                             'foto:despues': "La foto está movida; repetirla."},
        )
        abierta = self._sesion(t1, hoy, cerrada=False)
        medio = self._resultado(l3, ResultadoEnsayo.ESTADO_BORRADOR, abierta, medir=False, fotos=False)
        medio.masa_g, medio.d1, medio.d2 = Decimal('12510.0'), Decimal('152.2'), Decimal('152.0')
        medio.save()
        self._fotos(medio, [FotoEnsayo.TIPO_ANTES, FotoEnsayo.TIPO_ANTES_PIZARRA])
        IncidenciaSolicitud.objects.create(
            solicitud=sol, detalle_incidencia="Una probeta llegó con el borde superior despostillado; se ensaya con defecto anotado.",
            representante_cliente=cot.persona_contacto, representante_laboratorio=self.recepcion, esta_autorizada=True,
        )
        sol.sincronizar_estado()
        self.esc['03'] = (cot, sol, None)

        # 04 · por iniciar; 3 probetas se rompen hoy (programa del día) y 3 a los 28 días
        cot, p = self._cotizacion(4, d, "Control de concreto en placa", "Reservorio Apoyado Mollepampa",
                                  [(self.ec, 6, '35.00')], dias=10)
        rec = self._recepcion(cot, 7, "Reservorio Apoyado Mollepampa")
        Proyecto.objects.filter(pk=p.pk).update(estado='MUESTRAS_ASIGNADAS')
        probetas = self._probetas(rec, 6, hoy - timedelta(days=7), [7, 7, 7, 28, 28, 28], "Muro del reservorio", fc=280)
        RecepcionMuestra.objects.filter(pk=rec.pk).update(fecha_ensayo_programado=hoy)
        sol = self._solicitud(4, rec, 'pendiente', entrega_dias=22, dias_atras=6)
        self._lineas(sol, probetas[:3], self.ec, t1)
        self._lineas(sol, probetas[3:], self.ec, t2)
        self.esc['04'] = (cot, sol, None)

        # 05 · aprobado, informe en el editor sin emitir
        cot, p = self._cotizacion(5, a, "Verificación de resistencia de columnas", "Edificio Multifamiliar Los Pinos — Bloque B",
                                  [(self.ec, 3, '35.00')], dias=25)
        rec = self._recepcion(cot, 20, "Edificio Multifamiliar Los Pinos — Bloque B")
        probetas = self._probetas(rec, 3, hoy - timedelta(days=20), [14], "Columnas C-4 a C-6", fc=280)
        sol = self._solicitud(5, rec, 'proceso', dias_atras=19)
        ses = self._sesion(t2, hoy - timedelta(days=6))
        for i, ln in enumerate(self._lineas(sol, probetas, self.ec, t2)):
            self._resultado(ln, ResultadoEnsayo.ESTADO_APROBADO, ses, semilla=i + 3)
        sol.sincronizar_estado()
        self._emitir(sol, None)
        self.esc['05'] = (cot, sol, None)

        # 06 · 3 probetas + 2 granulometrías, informe emitido sin enviar
        cot, p = self._cotizacion(6, b, "Concreto y suelos para cimentación", "Centro de Salud Cumbe",
                                  [(self.ec, 3, '35.00'), (self.granulo, 2, '60.00')], dias=70)
        rec = self._recepcion(cot, 60, "Centro de Salud Cumbe")
        probetas = self._probetas(rec, 3, hoy - timedelta(days=60), [28], "Vigas de cimentación VC-1")
        suelos = self._suelos(rec, 2, 'C-2')
        sol = self._solicitud(6, rec, 'proceso', dias_atras=59)
        ses = self._sesion(t1, hoy - timedelta(days=32))
        for i, ln in enumerate(self._lineas(sol, probetas, self.ec, t1)):
            self._resultado(ln, ResultadoEnsayo.ESTADO_APROBADO, ses, semilla=i + 1)
        for ln in self._lineas(sol, suelos, self.granulo, t2):
            self._resultado(ln, ResultadoEnsayo.ESTADO_APROBADO, fecha=hoy - timedelta(days=50))
        sol.sincronizar_estado()
        Proyecto.objects.filter(pk=p.pk).update(estado='FINALIZADO')
        self.esc['06'] = (cot, sol, self._emitir(sol, 29))

        # 07 · recepción registrada, ensayos sin asignar
        cot, p = self._cotizacion(7, c, "Ensayos de suelos para pavimento", "Pavimentación Jr. Los Cedros",
                                  [(self.humedad, 3, '25.00'), (self.granulo, 3, '60.00')], dias=6)
        rec = self._recepcion(cot, 1, "Pavimentación Jr. Los Cedros")
        self._suelos(rec, 3, 'C-3')
        self.esc['07'] = (cot, None, None)

        # 08 · proyecto aprobado, sin muestras
        cot, p = self._cotizacion(8, d, "Control de concreto en losa", "Losa Deportiva Mollepampa",
                                  [(self.ec, 9, '35.00')], dias=3)
        Proyecto.objects.filter(pk=p.pk).update(estado='PENDIENTE')
        self.esc['08'] = (cot, None, None)

        # 09 y 10 · cotizaciones por aprobar
        self.esc['09'] = (self._cotizacion(9, a, "Diseño de mezcla f'c 210", "Ampliación Planta Los Pinos",
                                           [(self.granulo, 2, '60.00'), (self.ec, 6, '35.00')], estado='Enviada', dias=2)[0], None, None)
        self.esc['10'] = (self._cotizacion(10, b, "Estudio de suelos con fines de cimentación", "Vivienda Cumbe Alto",
                                           [(self.humedad, 4, '25.00'), (self.granulo, 4, '60.00')], estado='Pendiente', dias=1)[0], None, None)

    # ------------------------------------------------------------------ resumen
    def _resumen(self):
        self.stdout.write(self.style.SUCCESS("Datos de PRUEBA listos."))
        for clave, (cot, sol, inf) in self.esc.items():
            linea = f"  {clave} {cot.numero_oferta} [{cot.estado}] {cot.cliente.razon_social}"
            if sol:
                sol.refresh_from_db()
                linea += f" · {sol.codigo_solicitud} ({sol.estado})"
            if inf:
                inf.refresh_from_db()
                linea += f" · {inf.codigo_informe} PDF {inf.pdf_estado}"
            self.stdout.write(linea)
        self.stdout.write(f"Usuarios ({', '.join(USUARIOS)}) con clave «{CLAVE}».")
