"""Notas condicionales de la carátula (HU-LIMS-57, CA-57.1 a 57.3). Sin dependencias de Django.

Los textos salen del Excel (celdas B13 a B16). [Propuesto]: el laboratorio confirma la redacción.
"""
NOTA_ACREDITACION = "Esta actividad no se encuentra dentro del Alcance de la Acreditación de INACAL-DA."

TEXTO_MUESTREO_CLIENTE = "GRUPO VICAF SAC. no ha participado en la etapa de muestreo, esta ha sido realizada por el cliente."
TEXTO_MUESTREO_VICAF = "GRUPO VICAF SAC. ha participado en la etapa de muestreo. " + NOTA_ACREDITACION

TEXTO_CURADO_LAB = (
    "El proceso de curado ha sido desarrollado en las instalaciones del Laboratorio desde el día de "
    "recepción hasta el día de ensayo."
)
TEXTO_CURADO_CLIENTE = "El cliente ha sido responsable del proceso de curado de las muestras."

TEXTO_CONTRAMUESTRA = "No se almacena contramuestra por ser un ensayo destructivo."
TEXTO_EXTRACCION = (
    "Los núcleos fueron extraídos conforme a ASTM C42/C42M-20. Informe de extracción: {codigo}."
)


def curado_efectivo(curado, fecha_recepcion, fecha_ensayo):
    """'laboratorio' o 'cliente'. Vacío = automático: laboratorio si se ensayó después de recibir (CA-57.2)."""
    if curado in ('laboratorio', 'cliente'):
        return curado
    if fecha_recepcion and fecha_ensayo and fecha_ensayo > fecha_recepcion:
        return 'laboratorio'
    return 'cliente'


def notas_items(*, vicaf_muestreo, curado, contramuestra, extraccion, codigo_extraccion,
                fecha_recepcion, fecha_ensayo):
    items = [TEXTO_MUESTREO_VICAF if vicaf_muestreo else TEXTO_MUESTREO_CLIENTE]
    items.append(
        TEXTO_CURADO_LAB if curado_efectivo(curado, fecha_recepcion, fecha_ensayo) == 'laboratorio'
        else TEXTO_CURADO_CLIENTE
    )
    if contramuestra:
        items.append(TEXTO_CONTRAMUESTRA)
    if extraccion:
        items.append(TEXTO_EXTRACCION.format(codigo=(codigo_extraccion or '-')))
    return items
