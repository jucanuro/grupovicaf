"""Anexo de incertidumbre (FOR-152): presupuesto de una probeta a partir de `incertidumbre_datos`.

Sin dependencias de Django. Cada fila: (fuente, símbolo, valor, unidad).
"""

FILAS = [
    ('Reproducibilidad del diámetro', 'u_repro', 'u_repro', 'cm'),
    ('Calibración del vernier', 'u_vernier_cal', 'u_vernier_cal', 'cm'),
    ('Resolución del vernier', 'u_resol_diam', 'u_resol_diam', 'cm'),
    ('Diámetro (combinada)', 'u_d', 'u_diametro', 'cm'),
    ('Área (combinada)', 'u_A', 'u_area', 'cm²'),
    ('Calibración de la prensa', 'u_Pcal', 'u_prensa_cal', 'kN'),
    ('Resolución de la prensa', 'u_Pres', 'u_prensa_res', 'kN'),
    ('Fuerza (combinada)', 'u_P', 'u_fuerza', 'kN'),
    ('Repetibilidad', 'u_rep', 'u_rep', 'kN/cm²'),
]


def _f(valor):
    return f"{float(valor):.6f}".replace('.', ',')


def anexo(datos):
    """Dict con filas, aportes, uc y U, o None si la probeta no tiene presupuesto guardado."""
    if not datos or 'uc' not in datos:
        return None
    filas = [
        {'fuente': nombre, 'simbolo': simbolo, 'valor': _f(datos[clave]), 'unidad': unidad}
        for nombre, simbolo, clave, unidad in FILAS if clave in datos
    ]
    aportes = datos.get('aportes') or {}
    rep = datos.get('repetibilidad') or {}
    return {
        'filas': filas,
        'aportes': [
            ('Fuerza', aportes.get('fuerza')), ('Área', aportes.get('area')),
            ('Repetibilidad', aportes.get('repetibilidad')),
        ],
        'uc': f"{float(datos['uc']):.2f}".replace('.', ','),
        'U': f"{float(datos['U']):.2f}".replace('.', ','),
        'prensa_certificado': datos.get('prensa_certificado', ''),
        'vernier_certificado': datos.get('vernier_certificado', ''),
        'sigma': rep.get('sigma_kgcm2', ''),
        'repetibilidad_laboratorio': rep.get('del_laboratorio'),
    }
