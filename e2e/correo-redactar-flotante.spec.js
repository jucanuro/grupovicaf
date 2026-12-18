// VCF-LIMS · HU-LIMS-60 (redactar en ventana flotante) y HU-LIMS-61 (divisoria arrastrable)
// con los datos de `seed_correo_demo --usuario e2e.coordinador` (playwright.config.js).
const { test, expect } = require('@playwright/test');
const { iniciarSesion } = require('./ayudas');
const { LAB_URL, USUARIOS } = require('./datos');

async function abrirCorreo(page, cuenta) {
    await iniciarSesion(page, USUARIOS.coordinador);
    await page.goto(`${LAB_URL}/correo/abrir/${cuenta ? `?cuenta=${cuenta}` : ''}`);
    await expect(page).toHaveURL(/email\.localhost/);
    return new URL(page.url()).origin;
}

function vigilarCsp(page) {
    const violaciones = [];
    page.on('console', (m) => {
        if (m.type() === 'error' && /Content Security Policy/.test(m.text())) { violaciones.push(m.text()); }
    });
    return violaciones;
}

const ventanas = (page) => page.locator('[data-flotante]');

test.describe('HU-LIMS-60 · redactar en ventana flotante', () => {
    test.use({ viewport: { width: 1440, height: 900 } });

    test('responder se abre abajo a la derecha y el correo de atrás sigue a la vista', async ({ page }) => {
        const violaciones = vigilarCsp(page);
        await abrirCorreo(page, 'informes');
        await page.locator('.fila__enlace', { hasText: 'Solicitud de cotización' }).first().click();
        const url = page.url();
        await page.locator('.mensaje--ultimo').getByRole('link', { name: 'Responder', exact: true }).click();

        // EARS 1 y 2: no se cambia de página; la lista y la lectura siguen visibles.
        await expect(ventanas(page)).toHaveCount(1);
        expect(page.url()).toBe(url);
        await expect(page.locator('.hilo__asunto')).toBeVisible();
        await expect(page.locator('.lista')).toBeVisible();
        const marco = page.frameLocator('[data-flotante-marco]');
        await expect(marco.locator('#r-asunto')).toHaveValue(/^RE: /);
        // El título de la ventana sigue al asunto.
        await expect(ventanas(page).locator('[data-flotante-titulo] strong')).toHaveText(/^RE: /);

        // Abajo a la derecha, sin tapar la lista.
        const caja = await ventanas(page).boundingBox();
        const lista = await page.locator('.lista').boundingBox();
        expect(caja.x + caja.width).toBeGreaterThan(1440 - 40);
        expect(caja.y + caja.height).toBeGreaterThan(900 - 4);
        expect(caja.x).toBeGreaterThan(lista.x + lista.width);

        // EARS 7: el redactor de siempre (autocompletado, firma, adjuntos, Enviar).
        await expect(marco.getByRole('button', { name: 'Enviar' })).toBeVisible();
        await expect(marco.locator('[data-autocompletar]').first()).toBeVisible();
        await expect(marco.locator('.ql-editor')).toBeVisible();
        expect(violaciones).toEqual([]);
    });

    test('un enlace escrito o pegado queda como link', async ({ page }) => {
        await abrirCorreo(page, 'informes');
        await page.locator('.lateral').getByRole('link', { name: 'Nuevo correo' }).click();
        const marco = page.frameLocator('[data-flotante-marco]');
        const editor = marco.locator('.ql-editor');
        await editor.click();
        await editor.pressSequentially('Carpeta: https://1drv.ms/f/c/9710f6c2a80a3eb0/abc. Saludos');
        await expect(editor.locator('a[href="https://1drv.ms/f/c/9710f6c2a80a3eb0/abc"]')).toHaveText(
            'https://1drv.ms/f/c/9710f6c2a80a3eb0/abc');
        // La barra de formato va abajo, junto a Enviar; todo en una fila.
        const barra = marco.locator('.redactor__pie .editor__barra');
        expect((await barra.boundingBox()).y).toBeGreaterThan((await editor.boundingBox()).y);
        await expect(marco.locator('.redactor__pie').getByRole('button', { name: 'Enviar' })).toBeVisible();
        // Todo el formato en una sola fila (con la lista y el enlace a la vista).
        await expect(barra.locator('.ql-list').first()).toBeVisible();
        await expect(barra.locator('.ql-link')).toBeVisible();
        expect((await barra.boundingBox()).height).toBeLessThanOrEqual(34);
    });

    test('minimizar, abrir, expandir y Esc', async ({ page }) => {
        await abrirCorreo(page, 'informes');
        await page.locator('.lateral').getByRole('link', { name: 'Nuevo correo' }).click();
        const v = ventanas(page);
        await expect(v).toHaveCount(1);
        const marco = page.frameLocator('[data-flotante-marco]');
        await expect(marco.locator('#r-asunto')).toBeVisible();
        await marco.locator('#r-asunto').fill('Enlace OneDrive');
        await expect(v.locator('[data-flotante-titulo] strong')).toHaveText('Enlace OneDrive');

        // EARS 3: minimizar deja una barra con el asunto; al tocarla vuelve con lo escrito.
        await v.getByRole('button', { name: 'Minimizar' }).click();
        await expect(v).toHaveClass(/flotante--min/);
        await expect(page.locator('[data-flotante-marco]')).toBeHidden();
        await v.locator('[data-flotante-titulo]').click();
        await expect(v).not.toHaveClass(/flotante--min/);
        await expect(marco.locator('#r-asunto')).toHaveValue('Enlace OneDrive');

        // EARS 4: expandir la centra sobre un fondo atenuado; Esc o el fondo la reducen.
        await v.getByRole('button', { name: 'Expandir' }).click();
        await expect(v).toHaveClass(/flotante--expandida/);
        await expect(page.locator('.flotantes__velo')).toBeVisible();
        const caja = await v.boundingBox();
        expect(caja.width).toBeGreaterThan(1000);
        await page.keyboard.press('Escape');
        await expect(v).not.toHaveClass(/flotante--expandida/);
        await v.getByRole('button', { name: 'Expandir' }).click();
        await page.locator('.flotantes__velo').click({ position: { x: 5, y: 5 } });
        await expect(v).not.toHaveClass(/flotante--expandida/);
    });

    test('varias ventanas que siguen abiertas al cambiar de carpeta y al recargar', async ({ page }) => {
        await abrirCorreo(page, 'informes');
        await page.locator('.fila__enlace', { hasText: 'Solicitud de cotización' }).first().click();
        await page.locator('.mensaje--ultimo').getByRole('link', { name: 'Responder', exact: true }).click();
        await expect(page.frameLocator('[data-flotante-marco]').first().locator('#r-asunto')).toHaveValue(/^RE: /);
        await page.locator('.lateral').getByRole('link', { name: 'Nuevo correo' }).click();
        await expect(ventanas(page)).toHaveCount(2);
        await expect(page.frameLocator('[data-flotante-marco]').nth(1).locator('#r-asunto')).toBeVisible();
        await ventanas(page).first().getByRole('button', { name: 'Minimizar' }).click();

        // EARS 2 y 9: otra carpeta (página nueva) y recarga: las ventanas vuelven como estaban.
        await page.locator('.grupo-cuenta[data-cuenta="informes"]').getByRole('link', { name: 'Enviados' }).click();
        await expect(ventanas(page)).toHaveCount(2);
        await expect(ventanas(page).first()).toHaveClass(/flotante--min/);
        await expect(ventanas(page).nth(1)).not.toHaveClass(/flotante--min/);
        await page.reload();
        await expect(ventanas(page)).toHaveCount(2);
        await expect(ventanas(page).first().locator('[data-flotante-titulo] strong')).toHaveText(/^RE: /);

        // EARS 6: cerrar guarda y deja el borrador en Borradores.
        await ventanas(page).first().getByRole('button', { name: /Cerrar/ }).click();
        await ventanas(page).first().getByRole('button', { name: /Cerrar/ }).click();
        await expect(ventanas(page)).toHaveCount(0);
        await expect(page.locator('[data-aviso-flotante]').first()).toContainText('Borradores');
        await page.reload();
        await expect(ventanas(page)).toHaveCount(0);
    });

    test('descartar desde la ventana la cierra sin recargar la bandeja', async ({ page }) => {
        page.on('dialog', (d) => d.accept());
        await abrirCorreo(page, 'informes');
        await page.locator('.lateral').getByRole('link', { name: 'Nuevo correo' }).click();
        const marco = page.frameLocator('[data-flotante-marco]');
        await expect(marco.locator('#r-asunto')).toBeVisible();
        const url = page.url();
        await marco.getByRole('button', { name: 'Descartar' }).click();
        await expect(ventanas(page)).toHaveCount(0);
        await expect(page.locator('[data-aviso-flotante]')).toContainText('descartado');
        expect(page.url()).toBe(url);
    });

    test('un borrador abierto por enlace directo pasa a ventana sobre su bandeja', async ({ page }) => {
        const origen = await abrirCorreo(page, 'informes');
        await page.goto(`${origen}/redactar/?cuenta=informes&flotante=1`);
        const pk = await page.locator('[data-redactar-flotante]').getAttribute('data-pk');
        await page.goto(`${origen}/redactar/${pk}/`);
        await expect(page).toHaveURL(/\/c\/informes\/bandeja\/$/);
        await expect(ventanas(page)).toHaveCount(1);
        await expect(page.frameLocator('[data-flotante-marco]').locator('#r-asunto')).toBeVisible();
        // «Pantalla completa» sigue disponible tal cual.
        await page.goto(`${origen}/redactar/${pk}/?completo=1`);
        await expect(page.locator('.app--completo #form-redactar')).toBeVisible();
    });

    test('en el celular redactar sigue a pantalla completa', async ({ page }) => {
        await page.setViewportSize({ width: 390, height: 844 });
        await abrirCorreo(page, 'informes');
        await page.locator('.barra__acciones').getByRole('link', { name: 'Nuevo correo' }).click();
        await expect(page).toHaveURL(/\/redactar\/\d+\/$/);
        await expect(page.locator('#form-redactar')).toBeVisible();
        await expect(ventanas(page)).toHaveCount(0);
    });
});

test.describe('HU-LIMS-61 · divisoria entre la lista y la lectura', () => {
    test.use({ viewport: { width: 1440, height: 900 } });

    test('se arrastra, se recuerda, doble clic restablece y responde al teclado', async ({ page }) => {
        await abrirCorreo(page, 'informes');
        const lista = page.locator('.paneles > .lista');
        const divisoria = page.locator('[data-divisoria]');
        await expect(divisoria).toHaveAttribute('role', 'separator');
        const antes = (await lista.boundingBox()).width;

        // EARS 1 y 3: arrastrar ensancha la lista y el ancho queda al recargar.
        const d = await divisoria.boundingBox();
        await page.mouse.move(d.x + d.width / 2, d.y + 200);
        await page.mouse.down();
        await page.mouse.move(d.x + d.width / 2 + 150, d.y + 200, { steps: 8 });
        await page.mouse.up();
        const despues = (await lista.boundingBox()).width;
        expect(despues).toBeGreaterThan(antes + 120);
        await page.reload();
        expect(Math.abs((await lista.boundingBox()).width - despues)).toBeLessThan(3);

        // EARS 1: nunca deja a la lectura con menos de 420 px.
        const d2 = await divisoria.boundingBox();
        await page.mouse.move(d2.x + 4, d2.y + 200);
        await page.mouse.down();
        await page.mouse.move(d2.x + 1400, d2.y + 200, { steps: 8 });
        await page.mouse.up();
        expect((await page.locator('.paneles > .lectura').boundingBox()).width).toBeGreaterThanOrEqual(419);

        // EARS 4: doble clic vuelve al ancho de siempre.
        await divisoria.dblclick();
        await expect.poll(async () => Math.round((await lista.boundingBox()).width)).toBe(Math.round(antes));

        // EARS 5: con el foco, ← y → la mueven de 20 en 20.
        await divisoria.focus();
        await page.keyboard.press('ArrowRight');
        await page.keyboard.press('ArrowRight');
        await expect.poll(async () => Math.round((await lista.boundingBox()).width)).toBe(Math.round(antes) + 40);
        await divisoria.dblclick();
    });

    test('no aparece en el celular', async ({ page }) => {
        await page.setViewportSize({ width: 390, height: 844 });
        await abrirCorreo(page, 'informes');
        await expect(page.locator('[data-divisoria]')).toBeHidden();
    });
});
