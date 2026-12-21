// VCF-LIMS: campos de fecha en todo el sistema (static/js/fechas.js).
// SI una pantalla redibuja la fila o envía el filtro al cambiar la fecha, ENTONCES EL SISTEMA DEBE dejar escribir
// el año completo (antes quedaba en 0002 al teclear el primer dígito del año).
const { test, expect } = require('@playwright/test');
const { LAB_URL, USUARIOS } = require('./datos');
const { entrarAlLab } = require('./ayudas');

test.describe('Campos de fecha', () => {
    test.use({ locale: 'en-US' });

    test('el año se escribe completo aunque la fila se redibuje en cada cambio', async ({ page }) => {
        await entrarAlLab(page, USUARIOS.coordinador);
        await page.evaluate(() => {
            const zona = document.createElement('div');
            zona.id = 'zona-fecha';
            document.body.prepend(zona);
            window.cambiosFecha = [];
            function pintar(valor) {   // como «Asignar ensayos»: cada cambio vuelve a dibujar el campo
                zona.textContent = '';
                const campo = document.createElement('input');
                campo.type = 'date';
                campo.id = 'fecha-dinamica';
                campo.value = valor || '';
                campo.addEventListener('change', () => { window.cambiosFecha.push(campo.value); pintar(campo.value); });
                zona.appendChild(campo);
            }
            pintar('');
        });
        await page.focus('#fecha-dinamica');
        await page.keyboard.type('12202026');   // en-US: mm/dd/aaaa
        await expect(page.locator('#fecha-dinamica')).toHaveValue('2026-12-20');
        expect(await page.evaluate(() => window.cambiosFecha)).toEqual(['2026-12-20']);
    });

    test('cada campo de fecha limita el año a 1900-2100', async ({ page }) => {
        await entrarAlLab(page, USUARIOS.coordinador);
        const campo = page.locator('#dash-desde');
        await campo.focus();
        await expect(campo).toHaveAttribute('min', '1900-01-01');
        await expect(campo).toHaveAttribute('max', '2100-12-31');
    });
});
