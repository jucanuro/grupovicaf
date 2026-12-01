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
        self.assertIn('<h2>Ensayo</h2>', html)
        self.assertIn('&lt;script&gt;x&lt;/script&gt;', html)
        self.assertIn('>12</td>', html)
        self.assertNotIn('<script>x', html)

    def test_xlsx_conserva_celdas_combinadas_colores_y_negritas(self):
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        libro = Workbook()
        hoja = libro.active
        hoja.title = 'Orden'
        hoja.column_dimensions['B'].width = 30
        hoja['B2'] = 'ORDEN DE ENSAYOS'
        hoja.merge_cells('B2:D3')
        hoja['B2'].font = Font(bold=True)
        hoja['B2'].fill = PatternFill('solid', fgColor='1F3864')
        lado = Side(style='thin', color='000000')
        hoja['B5'] = 'Cliente'
        hoja['B5'].border = Border(left=lado, right=lado, top=lado, bottom=lado)
        hoja['A1'] = 'Código | Versión'
        hoja['A1'].alignment = Alignment(text_rotation=180)
        salida = io.BytesIO()
        libro.save(salida)
        html = html_de(salida.getvalue(), 'orden.xlsx')
        self.assertIn('colspan="3"', html)
        self.assertIn('rowspan="2"', html)
        self.assertIn('background:#1F3864', html)
        self.assertIn('font-weight:700', html)
        self.assertIn('border-left:1px solid #000000', html)
        self.assertIn('writing-mode:vertical-rl', html)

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

