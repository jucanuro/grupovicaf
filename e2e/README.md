# Pruebas E2E (Playwright)

Recorren en un navegador real los flujos que cruzan la web pública y el LIMS.
Son la evidencia automática del gate **G4 (QA)**: el job `e2e` del CI las corre
en cada PR contra `dev` y `main`, y un PR con una prueba en rojo no se integra.

| Archivo | Flujo | Criterios |
|---|---|---|
| `cotizacion-web.spec.js` | Formulario de `/contacto/` → bandeja *Cotizaciones › Solicitudes web* del lab | — |
| `validacion-informe.spec.js` | Página del QR del informe (`/proyectos/v/<uuid>/`) sin RUC ni código confidencial, con `noindex` | CLAUDE.md reglas 3 y 15 |
| `tecnico.spec.js` | El técnico ve solo sus ensayos y el código confidencial en vez del cliente | L3 |
| `asistente-whatsapp.spec.js` | Asistente de WhatsApp: menú, cotización, validaciones, enlace `wa.me`, fuera de horario | REQ-WEB-01, 04, 10 a 16, 18 |
| `dashboard.spec.js` | Dashboard del LIMS (KPI, embudo, vencidas, proyectos, periodo, tablas, celular) y marcar cotización como enviada/rechazada | REQ-LIMS-01, 04 a 08, 10 a 20, 22 a 24 |
| `correo-entrada.spec.js` | Pantalla de entrada tras el login (Correos / Sistema en pestaña nueva) y salto firmado a `email.localhost` | Módulo de correo, Paso 1 |
| `panel-proyectos.spec.js` | Panel de proyectos: % de avance, muestras por etapa, cada número y el botón de acción abren su pantalla filtrada, permisos, celular | REQ-LIMS-44 a 47, 51 |
| `cotizacion-modal.spec.js` | Formulario de cotización: pasos en pills, estado vacío, agregar y editar el detalle en el modal, asistente completo, celular | REQ-LIMS-53 a 61 |
| `analisis.spec.js` | Análisis: menú de conjuntos, arrastrar o tocar campos a Filas/Columnas/Valores/Filtros, números en S/, gráficos, Excel, vistas guardadas y permisos | REQ-LIMS-27 a 43 |
| `web-movil.spec.js` | Web en el celular: Sistema Interno en hero y menú, hero sin capa encima, aviso de bienvenida (1.ª visita, 10 s) | REQ-WEB-74 a 79 |
| `calendario.spec.js` | Calendario: quién ve qué (equipo, personal, participantes; usuario `e2e.agenda`), solo lectura, bloques lado a lado en la semana, creación rápida arrastrando, formulario en dos paneles con cliente opcional y aviso por correo, calendario personal nuevo | REQ-LIMS-63, 64, 66 a 71 |
| `gantt.spec.js` | Gantt de ensayos (usuario `e2e.gantt`): agrupado por solicitud con la atrasada primero y «+4 d», cifra de atrasados que filtra, ficha con «Abrir resultados», el técnico `e2e.tecnico.c` solo ve sus líneas, tarjetas en 390 px | REQ-LIMS-74 a 84 |
| `correo-redactar-flotante.spec.js` | Correo en escritorio: responder y nuevo correo en ventana flotante sin perder el correo de atrás, minimizar/expandir/Esc, varias ventanas que siguen al cambiar de carpeta y recargar, cerrar a Borradores, descartar, enlace directo, celular a pantalla completa; divisoria arrastrable recordada, doble clic, teclado | HU-LIMS-60, 61 |

## Correr en local (sin Docker)

```bash
npm ci
npx playwright install chromium          # una sola vez
E2E_PYTHON=venv/bin/python npm run test:e2e
```

Playwright levanta `lab` en :8000 y `web` en :8001 con `grupovicaf.settings.test_local`
(caché en memoria, Celery en modo eager). El lab corre `migrate`,
`sembrar_e2e` y `seed_correo_demo --usuario e2e.coordinador` antes de escuchar. Sin `DB_HOST` usa `db.sqlite3`.

Para ver el navegador: `npx playwright test --headed`; para depurar paso a paso:
`npx playwright test --debug`; reporte con trazas: `npx playwright show-report`.

## Correr contra docker-compose.dev.yml

Si :8000 y :8001 ya responden, Playwright los reutiliza y **no siembra**:

```bash
docker compose -f docker-compose.dev.yml exec lab python manage.py sembrar_e2e
docker compose -f docker-compose.dev.yml exec lab python manage.py seed_correo_demo --usuario e2e.coordinador
npx playwright test
```

## Datos de prueba

`python manage.py sembrar_e2e` (`core/management/commands/sembrar_e2e.py`) es
idempotente y solo corre con `DEBUG=True`. Crea usuarios `e2e.*`, un cliente,
una solicitud `SOL-E2E-0001` con informe y un ensayo publicado
`e2e-proctor-modificado`. Las pruebas leen esos valores de `e2e/datos.js`: si
cambia uno, cambia en los dos lados. Contraseña: `E2E_PASSWORD` o la de
`datos.js` (solo existe en bases de desarrollo y CI).

## Cómo se agrega una prueba nueva

Cada criterio EARS aprobado (`specs/<MOD>/requirements.md`) que se pueda ver
en pantalla se vuelve un `test(...)` con su ID en el nombre, p. ej.
`'... (REQ-WEB-18)'`. La prueba va en el mismo PR que el código que la hace pasar.
