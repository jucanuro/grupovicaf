"""Qué tipos de muestra corresponden a cada ensayo, para prellenar «Asignar ensayos» (escritorio y app).

El catálogo (`servicios.Servicio`) no relaciona el ensayo con el tipo de muestra (`proyectos.TipoMuestra`), así que
se usa un mapeo mínimo y explícito por código del tarifario (`Servicio.codigo_facturacion`) a siglas de
`TipoMuestra` (S suelo, C concreto, AG agregado, R roca, AGU agua, AS asfalto). Primero se mira el código exacto y
luego su prefijo de familia. Lo que no aparece aquí no tiene preferencia: se prellena en el orden de la recepción.

Solo ordena el prellenado: el técnico puede elegir a mano cualquier muestra de la recepción.
"""

# Código exacto (gana sobre la familia).
POR_CODIGO = {
    'EQ001': ('S', 'AGU'),   # sulfatos solubles en suelos y agua subterránea
    'EQ002': ('S', 'AGU'),   # cloruros
    'EQ003': ('S', 'AGU'),   # pH
    'EQ004': ('S', 'AGU'),   # sales solubles
    'EQ005': ('AG',),        # partículas livianas
    'EQ006': ('AG',),        # durabilidad con sulfatos en agregados
    'EQ009': ('S', 'AG'),    # azul de metileno
    'EQ011': ('AG',),        # reactividad de agregados
    'EQ012': ('S',),         # materia orgánica
    'EQ013': ('AGU',),       # sólidos en suspensión
    'EQ014': ('AGU',),       # conductividad del agua
    'EDC002': ('S',),        # densidad con cono y arena
    'EDC003': ('S',),        # humedad Speedy
}

# Familia del tarifario (prefijo del código).
POR_FAMILIA = {
    'EC': ('C',),    # ensayos en concreto (probetas, mortero)
    'ES': ('S',),    # ensayos estándar de suelos
    'EE': ('S',),    # ensayos especiales de suelos
    'EA': ('AG',),   # ensayos en agregados
    'ER': ('R',),    # ensayos en roca
}


def siglas_para(codigo):
    """Siglas de tipo de muestra que corresponden al ensayo con este código del tarifario (vacío = sin preferencia)."""
    codigo = (codigo or '').strip().upper()
    if not codigo:
        return []
    if codigo in POR_CODIGO:
        return list(POR_CODIGO[codigo])
    familia = codigo.rstrip('0123456789')
    return list(POR_FAMILIA.get(familia, ()))
