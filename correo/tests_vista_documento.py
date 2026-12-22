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
        self.assertIn('<h2 id="hoja-1">Ensayo</h2>', html)
        self.assertIn('&lt;script&gt;x&lt;/script&gt;', html)
        self.assertIn('>12</td>', html)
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
        # El texto sigue sobre las celdas vacías de la derecha, como en Excel, hasta la siguiente con datos.
        self.assertIn('colspan="3">1. Información del cliente</td>', html)
        self.assertIn('>fin</td>', html)

    def test_xlsx_varias_hojas_tiene_enlaces(self):
        from openpyxl import Workbook
        libro = Workbook()
        libro.active['A1'] = 'uno'
        libro.create_sheet('Datos')['A1'] = 'dos'
        oculta = libro.create_sheet('Oculta')
        oculta['A1'] = 'secreto'
        oculta.sheet_state = 'hidden'
        salida = io.BytesIO()
        libro.save(salida)
        html = html_de(salida.getvalue(), 'libro.xlsx')
        self.assertIn('href="#hoja-2">Datos</a>', html)
        self.assertNotIn('secreto', html)

    def test_xlsx_filas_parejas(self):
        """Cada fila tiene las mismas columnas aunque las celdas del final estén vacías."""
        html = html_de(_xlsx([['a', 'b', 'c'], [1]]), 'orden.xlsx')
        filas = html.split('<tr>')[1:]
        self.assertEqual(filas[0].count('<td'), 3)
        self.assertEqual(filas[1].count('<td'), 3)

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

