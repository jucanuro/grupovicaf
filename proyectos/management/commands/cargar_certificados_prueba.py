"""Carga certificados y repetibilidad de PRUEBA para local con los datos del libro VCF-INF-2026-5160.

Solo con DEBUG=True. No son certificados reales: los reales llegan con F-05.
Es idempotente: si el equipo ya tiene el certificado de prueba, no lo duplica.
"""
import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from proyectos.incertidumbre import RESOLUCION_PRENSA_KN, TABLA_PRENSA_PRC_001
from decimal import Decimal

from proyectos.models import CertificadoCalibracion, Equipo, EstudioRepetibilidad

NUMERO = 'PRUEBA-LIBRO-5160'
DESDE = datetime.date(2000, 1, 1)

# Termohigrómetro TMG-006: puntos cuya regresión da A_T 1,02037; B_T −0,47531; A_HR 1,24804; B_HR −13,57386.
TMG_006 = {
    'temperatura': [
        {'lectura': '10', 'correccion': '-0.27161'},
        {'lectura': '20', 'correccion': '-0.06791'},
        {'lectura': '30', 'correccion': '0.13579'},
    ],
    'humedad': [
        {'lectura': '50', 'correccion': '-1.17186'},
        {'lectura': '70', 'correccion': '3.78894'},
        {'lectura': '90', 'correccion': '8.74974'},
    ],
}

# Vernier VER-001: U = (X^a + Y^b·L^c)^d, con X 11,7; a 2; Y 0,01; b 2; c 2; d 0,5; k 2; resolución 0,02 mm.
VER_001 = {'x': '11.7', 'a': '2', 'y': '0.01', 'b': '2', 'c': '2', 'd': '0.5', 'k': '2', 'resolucion_mm': '0.02'}


def datos_prensa():
    return {
        'tabla': [{'carga_kn': str(kn), 'u_pct': str(u)} for kn, u in TABLA_PRENSA_PRC_001],
        'resolucion_kn': str(RESOLUCION_PRENSA_KN),
    }


CARGA = {
    'PRC': ('PRC-001', datos_prensa),
    'VER': ('VER-001', lambda: dict(VER_001)),
    'TMG': ('TMG-006', lambda: {k: [dict(p) for p in v] for k, v in TMG_006.items()}),
}


class Command(BaseCommand):
    help = "Carga certificados de prueba (libro 5160) para los equipos de local. Solo con DEBUG=True."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("cargar_certificados_prueba solo corre con DEBUG=True (local).")
        creados = 0
        for equipo in Equipo.objects.all():
            tipo = equipo.tipo
            if tipo not in CARGA:
                continue
            # Solo a los equipos del libro (PRC-001, VER-001, TMG-006); el resto no tiene dato de prueba.
            codigo_libro, fabrica = CARGA[tipo]
            if codigo_libro not in equipo.codigo:
                continue
            if CertificadoCalibracion.objects.filter(equipo=equipo, numero=NUMERO).exists():
                continue
            CertificadoCalibracion.objects.create(
                equipo=equipo, numero=NUMERO, fecha_emision=DESDE, vigente_desde=DESDE,
                datos=fabrica(),
            )
            creados += 1
        # Repetibilidad del laboratorio del libro (σ = 4,8643 kg/cm² → u_rep = 2,8084). Real: F-07.
        estudio, nuevo = EstudioRepetibilidad.objects.get_or_create(
            tecnico=None, referencia=NUMERO,
            defaults={'sigma_kgcm2': Decimal('4.8643'), 'vigente_desde': DESDE},
        )
        self.stdout.write(self.style.SUCCESS(
            f"{creados} certificado(s) de prueba cargado(s)."
            + (" Estudio de repetibilidad del laboratorio cargado." if nuevo else "")
        ))
