"""Vista previa de Excel, Word y PowerPoint en el correo (sin LibreOffice)."""
import io
import zipfile

from django.test import SimpleTestCase

from .vista_documento import es_documento_previo, html_de


def _xlsx(filas):
    from openpyxl import Workbook
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Ensayo'
    for fila in filas:
        hoja.append(fila)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _zip(archivos):
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, 'w') as zf:
        for nombre, contenido in archivos.items():
            zf.writestr(nombre, contenido)
    return salida.getvalue()


DOCX_XML = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            '<w:p><w:r><w:t>Hola &lt;b&gt;</w:t></w:r></w:p>'
            '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>celda</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
            '</w:body></w:document>')

PPTX_XML = ('<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<a:p><a:r><a:t>Diapositiva uno</a:t></a:r></a:p></p:sld>')


class VistaDocumentoTests(SimpleTestCase):
    def test_reconoce_formatos(self):
        self.assertTrue(es_documento_previo('Orden.xlsx'))
        self.assertTrue(es_documento_previo('orden.XLS'))
        self.assertTrue(es_documento_previo('informe.docx'))
        self.assertTrue(es_documento_previo('charla.pptx'))
        self.assertFalse(es_documento_previo('viejo.doc'))
        self.assertFalse(es_documento_previo('foto.png'))

    def test_xlsx_muestra_hoja_y_escapa(self):
        html = html_de(_xlsx([['Código', 'Masa'], ['<script>x</script>', 12.0]]), 'orden.xlsx')
        self.assertIn('<label for="h1">Ensayo</label>', html)
        self.assertIn('&lt;script&gt;x&lt;/script&gt;', html)
        self.assertIn('>12</td>', html)
        self.assertNotIn('<script', html.replace('&lt;script', ''))
        self.assertNotIn('<script>x', html)

    def test_xlsx_formato_del_archivo(self):
        """Celdas combinadas, columnas ocultas, anchos, colores y texto girado como en el Excel (pedido de Raquel)."""
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        libro = Workbook()
        hoja = libro.active
        hoja['A1'] = 'ORDEN DE ENSAYOS'
        hoja.merge_cells('A1:C2')
        hoja['A1'].font = Font(bold=True, color='FFFFFF')
        hoja['A1'].fill = PatternFill('solid', fgColor='253776')
        hoja['A1'].alignment = Alignment(horizontal='center')
        hoja['D1'] = 'Código'
        hoja['D1'].alignment = Alignment(textRotation=90)
        hoja['A3'] = 'texto oculto'
        hoja['B3'] = 'visible'
        hoja.column_dimensions['A'].hidden = True
        hoja.column_dimensions['C'].width = 30
        hoja['B4'] = '1. Información del cliente'
        hoja['E4'] = 'fin'
        salida = io.BytesIO()
        libro.save(salida)
        html = html_de(salida.getvalue(), 'orden.xlsx')
        self.assertNotIn('texto oculto', html)  # columna oculta
        self.assertIn('rowspan="2"', html)
        self.assertIn('colspan="2"', html)  # A1:C2 sin la columna A oculta
        self.assertIn('background:#253776', html)
        self.assertIn('color:#FFFFFF', html)
        self.assertIn('text-align:center', html)
        self.assertIn('writing-mode:vertical-rl', html)
        self.assertIn('<colgroup>', html)
        self.assertIn('<col style="width:215px">', html)  # columna C de 30 caracteres
        # El texto sigue sobre las celdas vacías de la derecha, como en Excel, solo hasta donde llega (B y C).
        self.assertIn('colspan="2">1. Información del cliente</td>', html)
        self.assertIn('>fin</td>', html)

    def test_xlsx_hojas_en_pestanas(self):
        """Una hoja visible a la vez, con pestañas abajo como en Excel; abre en la hoja activa del archivo."""
        from openpyxl import Workbook
        libro = Workbook()
        libro.active.title = 'TD'
        libro.active['A1'] = 'uno'
        libro.create_sheet('CTD')['A1'] = 'dos'
        oculta = libro.create_sheet('Oculta')
        oculta['A1'] = 'secreto'
        oculta.sheet_state = 'hidden'
        libro.create_sheet('Hoja1')['A1'] = 'tres'
        libro.active = 1
        salida = io.BytesIO()
        libro.save(salida)
        html = html_de(salida.getvalue(), 'libro.xlsx')
        self.assertIn('<label for="h1">TD</label><label for="h2">CTD</label><label for="h3">Hoja1</label>', html)
        self.assertIn('id="h2" checked>', html)  # CTD era la hoja activa
        self.assertEqual(html.count(' checked'), 1)
        self.assertIn('#h1:checked~.libro #p1,#h2:checked~.libro #p2,#h3:checked~.libro #p3{display:block}', html)
        self.assertNotIn('secreto', html)

    def test_xlsx_cuadricula_como_excel(self):
        """Letras de columna, números de fila, cuadrícula que sigue más allá de los datos y valores a la derecha."""
        html = html_de(_xlsx([['a', 'b', 'c'], [1]]), 'orden.xlsx')
        self.assertIn('<th scope="col">A</th><th scope="col">B</th><th scope="col">C</th>', html)
        self.assertIn('<th scope="col">Z</th>', html)
        self.assertIn('<th scope="row">1</th>', html)
        self.assertIn('<th scope="row">50</th>', html)
        filas = html.split('<tr>')[2:4]  # la primera es la de las letras
        self.assertEqual(filas[0].count('<td'), filas[1].count('<td'))
        self.assertIn('text-align:right', html)  # el 1 se alinea a la derecha como en Excel

    def test_xlsx_bordes_sangria_alto_y_ajuste(self):
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Side
        libro = Workbook()
        hoja = libro.active
        hoja['A1'] = 'borde'
        hoja['A1'].border = Border(left=Side(style='thin', color='FF0000'), bottom=Side(style='double'))
        hoja['A2'] = 'sangría'
        hoja['A2'].alignment = Alignment(indent=2)
        hoja['A3'] = 'largo con ajuste'
        hoja['A3'].alignment = Alignment(wrap_text=True)
        hoja.row_dimensions[3].height = 30
        hoja.sheet_view.showGridLines = False
        salida = io.BytesIO()
        libro.save(salida)
        html = html_de(salida.getvalue(), 'a.xlsx')
        self.assertIn('border-left:1px solid #FF0000', html)
        self.assertIn('border-bottom:3px double #000000', html)
        self.assertIn('padding-left:21px', html)
        self.assertIn('white-space:pre-wrap', html)
        self.assertIn('<tr style="height:40px">', html)
        self.assertIn('class="xl sin-rejilla"', html)

    def test_xlsx_tabla_dinamica_con_su_estilo(self):
        """El estilo de la tabla dinámica no está en las celdas: se arma con sus filas (rowItems) y su estilo."""
        from openpyxl import Workbook
        from openpyxl.pivot.fields import Index
        from openpyxl.pivot.table import Location, PivotTableStyle, RowColField, RowColItem, TableDefinition
        libro = Workbook()
        hoja = libro.active
        for fila in [('PROVEEDOR', 'RUTA', 'DISTRITO', 'Cuenta'), ('AML', None, None, 3), (None, 'RUTA 1', None, 3),
                     (None, None, 'COMAS', 2), (None, None, 'ANCON', 1), ('Total general', None, None, 3)]:
            hoja.append(fila)
        dinamica = TableDefinition(name='TD', cacheId=1, dataCaption='Valores',
                                   location=Location(ref='A1:D6', firstHeaderRow=1, firstDataRow=1, firstDataCol=3))
        dinamica.rowFields = [RowColField(x=i) for i in range(3)]
        dinamica.rowItems = [RowColItem(r=r, x=[Index(v=0)]) for r in (0, 1, 2, 2)] + [
            RowColItem(t='grand', x=[Index(v=0)])]
        dinamica.pivotTableStyleInfo = PivotTableStyle(name='PivotStyleMedium9')
        hoja._pivots.append(dinamica)
        tema = list(__import__('correo.vista_documento', fromlist=['_TEMA_OFFICE'])._TEMA_OFFICE)
        from correo.vista_documento import _Estilos, _hoja_xlsx
        estilos = _Estilos()
        tabla, _ = _hoja_xlsx(hoja, tema, estilos)
        css = estilos.css()
        self.assertIn('background:#2F5597;color:#FFFFFF', css)  # encabezado: énfasis 1 oscurecido
        self.assertIn('background:#8FAADC', css)  # nivel 1 y total general
        self.assertIn('background:#DAE3F3;border-bottom:1px solid #4472C4', css)  # nivel 2
        self.assertEqual(tabla.count('class="m-filtro"'), 3)  # PROVEEDOR, RUTA, DISTRITO
        self.assertEqual(tabla.count('class="m-abre"'), 2)  # AML y RUTA 1 (las de detalle no)

    def test_xlsx_modo_oscuro_solo_cambia_la_interfaz(self):
        datos = _xlsx([['a']])
        oscuro = html_de(datos, 'a.xlsx', 'oscuro')
        self.assertIn('<html lang="es" class="oscuro">', oscuro)
        self.assertIn('html.oscuro .xl th{background:#2b2b2b', oscuro)
        self.assertIn('.xl td{background:#fff', oscuro)  # las celdas siguen sobre blanco
        self.assertIn('@media (prefers-color-scheme:dark)', html_de(datos, 'a.xlsx'))
        self.assertNotIn('prefers-color-scheme', html_de(datos, 'a.xlsx', 'claro'))

    def test_texto_para_buscar_sin_letras_ni_numeros_de_fila(self):
        from .vista_documento import texto_de
        texto = texto_de(_xlsx([['Probeta', 'f’c'], ['P-01', 210]]), 'orden.xlsx')
        self.assertIn('Probeta', texto)
        self.assertIn('P-01', texto)
        self.assertNotIn(' AA ', f' {texto} ')
        self.assertNotIn('Solo lectura', texto)
        self.assertNotRegex(texto, r'(?m)^\s*\d+\s*$')

    def test_docx_texto_y_tabla(self):
        html = html_de(_zip({'word/document.xml': DOCX_XML}), 'informe.docx')
        self.assertIn('Hola &lt;b&gt;', html)
        self.assertIn('<td>celda</td>', html)

    def test_pptx_diapositivas(self):
        html = html_de(_zip({'ppt/slides/slide1.xml': PPTX_XML}), 'charla.pptx')
        self.assertIn('Diapositiva 1', html)
        self.assertIn('Diapositiva uno', html)

    def test_archivo_danado_no_da_vista(self):
        self.assertIsNone(html_de(b'no es un zip', 'roto.docx'))

