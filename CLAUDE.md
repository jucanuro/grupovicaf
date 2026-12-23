# GRUPO VICAF — Contexto del proyecto

## Qué es esto

Proyecto Django único que sirve **dos sitios** desde el mismo código y la misma base de datos:

| Rol | Dominio | `SITE_ROLE` | URLconf |
|---|---|---|---|
| Web institucional pública | `www.grupovicaf.com` | `web` | `grupovicaf/urls_web.py` |
| LIMS (sistema de laboratorio) | `laboratorio.grupovicaf.com` | `lab` | `grupovicaf/urls_lab.py` |
| Correo (módulo del LIMS) | `email.grupovicaf.com` | `lab` | `grupovicaf/urls_correo.py` |
| Portal de clientes | `clientes.grupovicaf.com` | `clientes` | `grupovicaf/urls_clientes.py` |
| Capacitaciones (módulo del LIMS) | `capacitaciones.grupovicaf.com` | `lab` | `grupovicaf/urls_capacitaciones.py` |

Se ejecutan como **dos procesos gunicorn separados** con distinta variable de entorno
`SITE_ROLE`, para que un informe PDF pesado del laboratorio nunca frene la web pública.

El negocio: laboratorio de ensayo de materiales y geotecnia acreditado por INACAL, con
sede única en Cajamarca. Opera solo en Cajamarca (D-VCF-002): no se crean páginas
ni contenido para otras ciudades.

## Stack

- Django 4.2 · PostgreSQL 16 · Redis 7 · Celery
- Tailwind CSS (`npm run build:css`)
- WeasyPrint / xhtml2pdf / reportlab para informes
- Docker + docker compose (dev y prod)
- Deploy: EC2 única + Nginx + Certbot

## Apps

### Capa LIMS (interna) — NO renombrar, NO romper migraciones

| App | Responsabilidad |
|---|---|
| `core` | Login, dashboard, analítica interna |
| `clientes` | `Cliente` — RUC, razón social, código confidencial, logo, firma |
| `trabajadores` | `TrabajadorProfile`, roles y permisos por módulo |
| `servicios` | Catálogo de ensayos (`Norma`, `Metodo`, `Servicio`), cotizaciones, vouchers |
| `proyectos` | `Proyecto`, recepción de muestras, solicitudes de ensayo, `InformeFinal` |
| `actividades` | Ejecución de ensayos y resultados |
| `correo` | Pantalla de entrada (`/inicio/`) y módulo de correo en `email.` (ver abajo) |
| `capacitaciones` | Capacitaciones del personal en `capacitaciones.` (ver abajo) |

**Correo en su propio host.** `correo.middleware.CorreoHostMiddleware` cambia el
URLconf a `urls_correo.py` cuando el host es `CORREO_HOST` (solo rol `lab`; en
dev `email.localhost:<puerto>`). Las cookies **no** se comparten entre hosts
(regla 5): `laboratorio.` → `email.` usa un enlace firmado de un solo uso
(`correo/enlaces.py`, 60 s). Las cuentas visibles salen siempre de
`correo.cuentas.cuentas_de(user)`; el acceso se revisa en el servidor.

Plataforma (Paso 2): modelos reales en `correo/models.py` (`CuentaCorreo`,
`AccesoCuenta` con rol lectura/gestiona/administra, `Carpeta`, `Hilo`,
`Mensaje`, `Adjunto`, `Firma`, `EventoMensaje` = bitácora, `Asignacion`).
Toda consulta pasa por `correo/cuentas.py` (`exigir_cuenta`, `exigir_mensaje`,
`exigir_hilo`: 404 si la cuenta no es suya, 403 si su rol no alcanza). El HTML
recibido se limpia con nh3 (`correo/sanitizar.py`) y se muestra en un iframe
sandbox sin scripts con CSP propia; las imágenes remotas van bloqueadas. Los
archivos van a `CORREO_ALMACEN_DIR` (privado, nunca MEDIA_ROOT) y se descargan
con enlace firmado de 300 s. El envío es simulado (`ServicioEnvioSimulado`,
cola Celery `correo`; `@falla.invalid` simula un rebote) hasta el Paso 5.
Datos de ejemplo: `python manage.py seed_correo_demo --usuario <username>`
(solo `DEBUG=True`). Quill 2.0.3 está vendorizado en `static/vendor/`.

Correo real en local: `docker-compose.dev.yml` levanta **Mailpit** (bandeja web
http://localhost:8025, SMTP localhost:1025) y pone `CORREO_ENVIO=smtp`. Lo que
se envía sale como MIME real (`correo/envio.py`) hacia Mailpit; lo que llega a
una cuenta VICAF vuelve a su bandeja cada 15 s por `correo/mailpit.py` (beat),
que usa la misma `RecepcionEML` (`correo/recepcion.py`) que tendrá el webhook
de Cloudflare. Comandos: `simular_entrante` (un cliente escribe o responde,
solo DEBUG), `recibir_eml archivo.eml` (correos reales exportados) y
`traer_mailpit`. En producción `CORREO_SMTP_*` apuntará al SMTP de Amazon SES.

Paso 3 (archivos y administración): `CORREO_ALMACEN=local` (dev/pruebas,
carpeta privada) o `r2` (prod: bucket **privado** de Cloudflare R2 vía
django-storages, `CORREO_R2_*` en el `.env`; boto3 solo se importa en ese
modo). Una descarga primero valida el enlace firmado propio y luego redirige
a una URL prefirmada de R2 de `CORREO_URL_FIRMADA_SEGUNDOS` (300 s); las
imágenes del cuerpo (cid:) siguen pasando por Django por la CSP del iframe.
Cuentas y accesos se gestionan en `email.<dominio>/administrar/`
(`correo/administracion.py`): superusuario o permiso `correo.administrar`
crea/activa cuentas (solo dominios `CORREO_DOMINIOS`); el rol «administra»
de una cuenta gestiona sus accesos. Administrar no da lectura. Todo cambio
queda en `EventoCuenta` (bitácora).

Pasos 4 y 5 (correo real): `correo/webhooks.py`. `POST /api/entrante/` en el
host del correo recibe el .eml crudo del Email Worker de Cloudflare
(`deploy/cloudflare/correo-entrante.js`), firmado con HMAC-SHA256 y fecha
(`CORREO_WEBHOOK_SECRET`); rechaza con 404 las cuentas inexistentes, deja el
.eml en el almacén y la tarea `recibir_entrante` lo pasa por `RecepcionEML`
(idempotente). `POST /api/ses/<CORREO_SES_TOKEN>/` recibe de SNS los rebotes
y quejas de SES (`procesar_evento_ses`: rebote permanente = «Falló el envío»).
`CORREO_SES_CONFIG_SET` añade la cabecera de conjunto de configuración. Guía:
`deploy/cloudflare/README.md`.

**Enviados fuera de la Bandeja de entrada (pedido del Gerente 2026-12-23).** SES reescribe el Message-ID: la copia de un correo
propio que vuelve por Cloudflare (la cuenta en Para/CC/CCO) no coincidía y entraba como recibida. `ServicioEnvioSMTP` lee el
MessageId de la respuesta del DATA («250 Ok <id>») y lo guarda en `Mensaje.id_proveedor`; `RecepcionEML` descarta la copia propia
(`recepcion.enviado_original`: por ese id o por asunto + hora ±10 min) y lo que la cuenta envió desde otro programa va a Enviados
(salvo suplantación o bloqueo). `hilo_para` y los rebotes de SES también buscan por `id_proveedor`. Lo ya mezclado:
`manage.py reubicar_enviados [--cuenta] [--aplicar]` (copias → Papelera, el resto → Enviados; no borra; sin `--aplicar` solo informa).
Entre cuentas de la misma persona (p. ej. Raquel gestiona informes@ y la suya): lo recibido de otra cuenta VICAF guarda
`Mensaje.enviado_por` (quién lo envió desde el sistema); `filas_de_hilos`, los avisos y el push no se lo muestran a esa persona
(los demás de la cuenta sí) y en su cuenta personal llega leído. El mismo comando lo anota en lo ya recibido.

**Barra lateral y modo oscuro (pedido de Frank, 2026-12-22).** Bajo el calendario pequeño va «Actividades para hoy»
(`correo_tags.actividades_de_hoy`: las del día que la persona ve según `actividades/visibilidad.py`, sin canceladas, hasta 6
y «y N más»; solo con `calendario.ver`; enlazan al calendario del LIMS en ese día). El cuerpo del correo (iframe) va siempre
sobre blanco, también en modo oscuro (se deshizo el oscurecido del PR #163); solo la interfaz es oscura.

**Redactar flotante y divisoria (HU-LIMS-60/61, escritorio ≥ 1024 px).** «Nuevo correo», «Responder…», «Reenviar» y los
borradores abren el mismo redactor (`correo/_redactor.html`) en una ventana flotante abajo a la derecha
(`static/correo/js/redactar_flotante.js`): un marco con `/redactar/<pk>/?flotante=1` (`redactar_flotante.html`, única vista con
`frame-ancestors 'self'` y `X-Frame-Options: SAMEORIGIN`; el resto sigue con `'none'`). Minimizar, expandir, cerrar (guarda y queda en
Borradores), hasta 3 abiertas; se recuerdan en `sessionStorage` y vuelven al cambiar de página. Enviar/descartar con `flotante=1`
responden `redactar_flotante_listo.html`, que avisa a la bandeja por `postMessage`. Un borrador abierto por enlace directo pasa a
ventana sobre la bandeja de su cuenta (`?completo=1` sigue a pantalla completa). En el celular nada cambia. La línea entre lista y
lectura se arrastra (`static/correo/js/divisoria.js`, `--ancho-lista`, `localStorage` `correo.ancho_lista`, doble clic restablece).

**Vista previa de Excel como en Excel (pedido del Gerente 2026-12-23).** `correo/vista_documento.py` dibuja cada hoja de un
xlsx/xls como la cuadrícula de Excel (letras A, B, C… y números de fila fijos, cuadrícula, anchos y altos, colores con tinte HLS,
bordes por lado, sangría, ajuste de texto, combinadas, el texto que sigue sobre las celdas vacías) y una hoja a la vez con pestañas
abajo (radios + `<label>`: la página va con sandbox y sin scripts; abre en la hoja activa). El estilo de las tablas dinámicas y de
las tablas no está en las celdas: `_formato_tablas` lo arma con `rowItems`, `location` y el nombre del estilo (Light/Medium/Dark
N → énfasis del tema): encabezado con filtros, subtotales por nivel con ⊟, total general. Valores guardados, sin calcular
fórmulas. Modo oscuro (cookie `vicaf_tema` o el del sistema) solo cambia encabezados y pestañas; las celdas van sobre blanco.

**Deshacer el envío (HU-LIMS-62, pedido del Gerente 2026-12-22).** `encolar_envio` (`correo/respuestas.py`) guarda el cuerpo sin la
cita en `Mensaje.cuerpo_antes_de_enviar` y lanza `enviar_mensaje` con `countdown=CORREO_DESHACER_SEGUNDOS` (10; 0 lo apaga) y un «turno»
(la fecha de puesta en cola: una tarea vieja no envía un mensaje deshecho y vuelto a enviar). `deshacer_envio` (mismo bloqueo de fila que
la tarea, `nowait`) solo para quien lo envió y antes del primer intento: vuelve a Borradores con lo escrito y los adjuntos, quita el
evento de envío y deja «deshizo el envío». Web: el aviso de la bandeja (`_app.html`, marca `deshacer:<pk>`) y el de la ventana flotante
traen «Deshacer (N)» → `POST /redactar/<pk>/deshacer/` y reabren el borrador. App: `POST correo/mensajes/<id>/deshacer/` desde el aviso
del redactor (`avisarEnviado`). «Reintentar» un fallido no espera ni se deshace.

**Resultados de ensayo (fase 1).** Cada línea de la solicitud
(`DetalleSolicitudEnsayo`) tiene un `ResultadoEnsayo` (antes `EnsayoCompresion`)
con `plantilla`: «compresion» (ASTM C39 / EC001, lo de abajo) o «general»
(fecha, resumen, «hoja de resultados» privada en `ENSAYOS_FOTOS_DIR` —Excel, ODS, CSV, PDF o foto del formato en papel, con botón «Foto del formato» en celular— y una galería
de fotos tipo `general`: mínimo 1, hasta 12, sin recorte, se quitan con
trazabilidad; no pide sesión). «Tomar foto» abre la cámara en la página en la
PC (`static/js/camara_foto.js`, getUserMedia; el `capture` del input solo
sirve en el celular, que sigue usando la cámara nativa). Rutas en `/proyectos/resultados/` (las viejas `/compresion/`
redirigen con 301). El estado de la `SolicitudEnsayo` lo pone
`sincronizar_estado()`: en proceso con el primer resultado, finalizado cuando
todas las líneas terminan; «Finalizar» a mano se bloquea sin todos los
resultados. Quien ejecutó una línea no la devuelve ni la aprueba (ISO 17025).
En la lista de solicitudes, ▶ inicia (pasa a «en proceso») y el icono verde
abre `/proyectos/resultados/solicitud/<id>/` (pantalla completa con los pasos
Iniciar → Registrar resultados → Revisión → Informe y cada ensayo por
registrar); ya no se finaliza a mano. Quien ve todos los ensayos puede pasar el
formato en papel a nombre del técnico asignado: abre su sesión
(`?tecnico=<id>`) y la línea queda «Ejecutado por» el técnico y
`registrado_por` quien la escribió.
El registro de compresión sigue el orden del laboratorio: 1 datos del cliente
(el técnico los copia; `DatosClienteProbetaForm`), 2 medidas y masa, 3 fotos
en la prensa antes de ensayar, 4 carga + resultado preliminar + foto del
display, 5 probeta rota (falla y 2 fotos); orden en `FotoEnsayo.ORDEN_TOMA`.
«Medir y pesar todas primero» (`/resultados/solicitud/<id>/medidas/`) guarda
masa, D y L de todas las probetas de corrido. Trazabilidad: toda corrección de
un dato ya guardado (también datos del cliente y fotos reemplazadas) queda en
`CambioResultado` (`proyectos/trazabilidad.py`) y se ve en la revisión.
Plazo de entrega (oferta VCF-LAB-FOR-001, `proyectos/plazos.py`): probetas 24 h
después del ensayo; sábado/domingo → lunes. Se ve en la pantalla de la
solicitud y en la lista de revisión (vencido en rojo).

**Programa del día (HU-LIMS-24).** El supervisor entrega una hoja por cliente y
por día, no por recepción: `/proyectos/programa/` (`proyectos/programa.py`,
vistas en `views_compresion.py`) junta las probetas de compresión cuya fecha
prevista (moldeo + edad; si no, `RecepcionMuestra.fecha_ensayo_programado`) es
ese día, aunque vengan de varias solicitudes; hoy suma las atrasadas. La hoja
del cliente se imprime, tiene «Medir y pesar todas» (mismo lote que la
solicitud, `_medidas_en_lote`) y cada «Romper» vuelve a la hoja
(`?desde=programa`). El técnico ve el código confidencial del cliente, no su
nombre. Cada probeta sigue en su solicitud e informe. El panel de proyectos
tiene pestañas por etapa (acción más urgente) y filtro por `fecha_inicio`.

**Guardado automático (HU-LIMS-26).** El registro por probeta, el de ensayos
generales y «Medir y pesar todas» guardan solos al salir de cada campo
(`static/js/autoguardado.js` → `accion=autoguardar` en la misma URL;
`_autoguardar` / `_autoguardar_medidas` en `views_compresion.py`, modo tolerante:
lo inválido se salta y se avisa). No termina el ensayo; un dato ya guardado que
cambia queda en la trazabilidad. Sin señal reintenta solo. Mis ensayos marca
«En curso · Continuar». Las pruebas se corren con
`DJANGO_SETTINGS_MODULE=grupovicaf.settings.test_local CORREO_ENVIO=simulado`.

**Nueva recepción (HU-LIMS-31).** `/proyectos/recepcion/nueva/` elige el proyecto a
pantalla completa (`_seleccionar_proyecto_recepcion`: más recientes primero, grupos
Hoy/Ayer/Esta semana…, `?orden=`, muestras y recepciones por proyecto). En el formulario
las muestras se registran en un modal a pantalla completa
(`static/js/recepcion_muestras.js`, reemplaza `gestion_muestras.js`): la tabla de la
página es la fuente de verdad (`tr[data-nueva]` con campos ocultos `tipo_muestra_id[]`,
`cantidad[]`, `unidad_medida_id[]`, `masa[]`, `descripcion[]`, `observaciones[]`; las ya
guardadas son `tr[data-existente]`, solo lectura y no se reenvían). El borrador local
guarda el HTML de `#tbody-muestras` y `RecepcionMuestras.reconstruir()` redibuja los
botones al restaurar.

**Solicitud de ensayo en una pantalla (HU-LIMS-32).** `ensayos_form.html` +
`static/js/solicitud_ensayo.js`: al elegir la cotización se abre un modal a pantalla completa
(`#se-modal`: ensayos a la izquierda, incidencias al costado, guardar fijo); una fila por ensayo pendiente de la cotización
(`api_obtener_detalles_cotizacion`), con selector de varias muestras, técnico y
entrega; al guardar el JS arma los mismos arreglos de siempre (`muestra_id[]`,
`servicio_id[]`, `norma[]`, `metodo[]`, `tecnico_id[]`, `entrega_detalle[]`,
`incidencia_*[]`), una línea por muestra. Lo ya asignado se agrupa por ensayo y se corrige en el modal
(`edit_detalle_id[]`/`edit_tecnico_id[]`/`edit_entrega[]`, `quitar_detalle_id[]`; el servidor lo
rechaza si la línea ya tiene resultado o falta `ensayos.editar`); las incidencias previas son de
solo lectura. **Una fila por unidad cotizada** (Decisión Gerente 2026-12-10, escritorio y app): cada ensayo abre tantas filas como su
`cantidad` en la cotización (6 → 6; `estado_asignacion` la manda), llenas en orden con las muestras de la recepción y la entrega
programada; cada fila tiene su muestra, técnico y entrega. **Sin cabecera ni controles por ensayo** (Decisión Gerente 2026-12-10): cada ensayo son exactamente N
filas, cada una con su servicio, norma y «k de N», siempre a la vista (no se pliegan); lo que vale para todo va solo arriba:
«Técnico/Entrega para todos» se aplica al elegir (el botón «Aplicar a todos» lo repite);
las filas sin muestra o sin técnico quedan pendientes y no se guardan (con técnico y sin entrega no deja guardar); no hay «+ Fila» ni
✕ por fila: nunca más filas que las cotizadas (otro ensayo = «Añadir ensayo»; un borrador local viejo se recorta a la cantidad y no repite
adicionales). Lo ya asignado se ve igual (solo filas) y se corrige fila por fila. La muestra se elige y se muestra como «código · tipo —
descripción» de la recepción (debajo de la elegida, su descripción si agrega algo; también en lo ya asignado), en escritorio y app.
**Prellenado por tipo de muestra** (Decisión Gerente 2026-12-10): cada ensayo se llena primero con las muestras de su tipo, en el
orden de la recepción (`tipos_muestra` en `estado_asignacion`, de `proyectos/tipos_ensayo.py`: el catálogo no relaciona ensayo y tipo,
así que es un mapeo explícito por código del tarifario: EC→C, ES/EE→S, EA→AG, ER→R y algunos EQ/EDC por código); las de otro tipo no
se prellenan (esa fila queda vacía) pero siguen en el selector; si no hay ninguna de su tipo, se usan todas como antes. «Todas las
muestras» sigue la misma regla. Escritorio (`muestrasPara`) y app (`FilaAsignar.candidatas`).
**Resumen al guardar** (Decisión Gerente 2026-12-10): `proyectos/solicitudes.resumen_solicitud` (cotización, proyecto, cliente,
recepción, cada ensayo con sus filas —muestra con tipo y descripción, técnico, entrega—, incidencias, total de líneas y entrega
programada). Escritorio: al guardar vuelve a `editar_solicitud?guardado=1`, que lo muestra arriba (`#se-resumen-guardado`, con Ver
solicitud / PDF / Volver al proyecto) y no abre el modal (`noAbrir`); al editar siempre se ve. App: la API lo devuelve en `resumen` al
guardar y se abre `PantallaResumenSolicitud` («Ver» abre la solicitud). **La entrega programada (o el plazo en días) es la primera
fecha**: va en «Entrega para todos» y en cada fila sin fecha o que aún tenía la entrega anterior (`fechaPorDefecto` / `_fechaPorDefecto`;
al escribir «2» y luego «20» las filas quedan con la de 20 días); lo cambiado a mano en una fila se respeta.
**Unidades en distintos días** (Decisión Gerente 2026-12-10): un ensayo sigue pendiente mientras le falten unidades
(`cantidad` cotizada − líneas guardadas en todas las solicitudes de la cotización: `proyectos.models.lineas_por_unidad` /
`unidades_por_asignar`); «Asignar ensayos» abre solo las filas que faltan, numeradas sobre lo cotizado («2 de 6 … 6 de 6»), sin
prellenar las muestras que ya tienen ese ensayo (`muestras_asignadas`). Lo guardado sigue su flujo (iniciar, resultados, programa,
revisión) y lo nuevo se agrega a la misma solicitud. `sincronizar_estado` no pasa a «finalizado» con unidades por asignar y
`guardar_solicitud` lo vuelve a llamar (una finalizada vuelve a «en proceso» si se agregan líneas). El panel mantiene «Asignar…»
mientras falten unidades («Asignar N ensayos que faltan» si no quedan muestras sin ensayo). El resumen al guardar avisa cuántas faltan. El
servidor no cambió: ya guardaba una línea por muestra con su técnico y entrega. El borrador local guarda el estado en JSON
(`#estado_borrador`) y `SolicitudEnsayo.restaurarBorrador()` lo repone.

**PDF de la solicitud y lista (HU-LIMS-33).** `proyectos/templates/proyectos/ensayos_pdf.html`
sigue el formato VCF-LAB-FOR-089 v03 (A4 horizontal, WeasyPrint): datos generales, detalle por
muestra/ensayo, reporte de incidencias de la solicitud, modo de supervisión, técnicos y firmas.
`lista_solicitudes` ordena pendiente → proceso → finalizado y cada fila lleva un botón
principal por estado (`accion-estado--iniciar` / `--registrar`). En `/proyectos/resultados/solicitud/<id>/`
(diseño aprobado 2026-12-11) los pasos van en horizontal arriba con el avance (`.rs-cabecera`), «Ensayos de la solicitud» es una tabla
a casi todo el ancho (`.rs-tabla`, filtros Por registrar/En proceso/Terminados, fotos N de 6, Registrar) y a la derecha `.rs-lateral`
(sesión de ensayo, datos del cliente que faltan como etiquetas, notas del informe en resumen con «Editar»); el CSS va bajo
`[data-resultados-solicitud]` en `ensayos.css` (no toca programa ni medidas) y su modo oscuro en `tema_oscuro.css`.

**Registro único de resultados (HU-LIMS-36).** Todo ensayo se registra en `compresion_registro.html`
(`/proyectos/resultados/<detalle>/`): 6 fotos fijas (2 antes, 2 durante, 2 después; `FotoEnsayo.TIPOS_COMPRESION`) en un
panel propio y el formulario en otro (PC: lado a lado; celular y tablet: pestañas «Fotos» y «Llenar formulario»). La
compresión conserva su bloque de medidas (FOR-009, sesión y equipos). Los demás servicios usan el formulario que se define
en el administrador (`PlantillaFormulario`: lista JSON de campos, `servicios` que la usan; ayuda en la pantalla del
admin); `ResultadoEnsayo.crear_para(detalle)` copia esa lista a `esquema` y lo registrado va en `datos`
(`proyectos/formularios_ensayo.py` valida, lee y muestra cada tipo). Cada corrección de un campo queda en `CambioResultado`
(`campo='dato:<clave>'`). Sin plantilla se usa el formulario básico (resumen). El FOR-009 completo (datos del cliente, medidas,
verificaciones, defectos, carga, fractura) se muestra y guarda en TODO ensayo (`_aplicar_todo`); solo en compresión es
obligatorio. Las fotos se suben con un asistente (`[data-asistente]`): un solo botón dice cuál foto sigue; en celular
«Tomar foto», en PC «Cargar fotos» (varias, en orden) y cámara del equipo; los 3 grupos son `<details>` plegables. El registro es una pantalla completa (`.rs-completo.rg-completo`): arriba requisitos, y en el centro un resumen en vivo
de lo llenado (`[data-resumen-cuerpo]`, armado por JS desde los campos) junto al panel de fotos; el formulario completo va en un
modal a pantalla completa (`[data-modal-formulario]`, columnas CSS) que se abre con «Llenar/Editar formulario» y se cierra con «Listo».
El código del cliente sale de la cotización (`codigo_cliente_oficial`, solo lectura); `muestra-codigo_cliente` es el ID de la muestra.
Antes de esto el formulario iba en columnas, la sesión de ensayo integrada (`_sesion_en_registro.html`; se abre por AJAX contra `abrir_sesion_ensayo` con
`X-Requested-With`, sus campos usan `form="form-sesion"`), una lista de requisitos arriba y las fotos sin botones por recuadro
(«Repetir esta foto» usa el asistente). Ya no se sube hoja de cálculo; el
campo `hoja_calculo` y su descarga solo sirven a ensayos viejos.

**Ensayos extra en la solicitud (HU-LIMS-48).** En el modal «Asignar ensayos», «Añadir ensayo» agrega filas (`f.extra`, ids `x<n>`) con un
buscador del catálogo (`api_buscar_servicios`, `/proyectos/api/servicios/?q=`). Al guardar, el JS manda `servicio_id[] = 'x<Servicio.pk>'`; el servidor
(`_detalle_adicional`) usa la línea de la cotización si el servicio ya estaba o crea una en el grupo «Ensayos adicionales (agregados en la solicitud)» con
precio 0 (la oferta queda a la vista para ponerle precio) y requiere `ensayos.editar`. Las filas extra entran también en el borrador local. Un ensayo añadido es **una sola fila** desde el inicio: el buscador en la primera columna
y muestra, técnico y entrega ya listos a la derecha; al elegirlo la misma fila muestra nombre, norma y «Adicional» (lápiz = cambiar,
papelera = quitar). No lleva «Registrar incidencia»: al elegirlo se agrega sola la incidencia «Ensayo adicional agregado: …» en el
panel de la derecha (como la app) y se quita si se cambia o quita el ensayo. Sin elegir el ensayo no cuenta en el resumen.

**Envío inteligente del informe (HU-LIMS-47).** «Enviar al cliente» (en `revision_compresion` y en Informes) abre `/proyectos/informe/<id>/enviar/`:
correo o WhatsApp. El correo (`proyectos/envio_informe.py`) busca en las bandejas del usuario el pedido del cliente (por su correo y por el código de
solicitud/cotización en el asunto), prepara en el módulo de correo una **respuesta** a ese hilo con el PDF y el enlace de validación (Para: el contacto;
CC: quien envió o recibió el pedido; si lo reenvió otra persona, ella va en copia), desde la cuenta de la empresa (avisa si es un buzón personal) y abre el
borrador por un enlace firmado al host del correo. `InformeFinal.mensaje_envio` liga el borrador: al salir (`correo.tasks.enviar_mensaje`) el informe pasa a
«enviado» con `canal_envio='correo'`; WhatsApp lo registra al abrir el chat. La revisión de una solicitud es una pantalla completa (`revision.css`) con trazabilidad plegable.

**Informe con el diseño oficial (HU-LIMS-46).** Los bloques del editor dibujan el formato del laboratorio: `caratula` = VCF-LAB-FOR-064
(secciones 1–5), `notas` = secciones 6–7, `firmas` = QR + «Informe autorizado por», y `resultados` = una hoja FOR-039 por ensayo (también los que no son compresión: llevan el FOR-009 registrado, con los cálculos hechos al vuelo si no se guardaron, y sus resultados propios en «Resultados del ensayo») con su registro
fotográfico de 5 fotos (carga, 2 antes, 2 después), esquema de fracturas, equipamiento y firma (`informe_bloques/`, estilos `.fmt-*` en `informe_hoja.css`, cabecera común en
`_formato_cab.html`; el bloque `fotos` quedó incluido en `resultados`). `documento_inicial` arma carátula + notas + firma y luego una hoja por línea;
los borradores viejos siguen funcionando. El sello de INACAL, la marca de agua y los dibujos de fracturas salen del informe oficial (`static/img/informe/`); el pie (con «Fin del Informe» en la última hoja) usa elementos `running()` y páginas con nombre (`caratula`/`probeta`). `regenerar_informes_diseno [--aplicar] [--codigo]` pasa los informes ya emitidos y los borradores al diseño actual y regenera el PDF (omite los que tienen bloques editados y los subidos a mano). `html_informe` regenera el QR si su archivo falta. «Revisión de resultados» tiene solo «Por revisar» y «Sin firmar» (`?vista=sin_firmar`); lo emitido
se ve en «Informes» (`informes_lista.css`), que ya no tiene emisión manual (se eliminó `gestionar_informe`).

**Revisión por ensayo con marcas (HU-LIMS-45).** Quien tiene `informes.aprobar` abre un ensayo terminado en `/proyectos/resultados/<id>/revisar/`
(`revisar_ensayo` → `_registrar(revision=True)`: la pantalla del registro en solo lectura, «En revisión»). En la hoja (`static/js/hoja_resumen.js`) toca un dato,
el video, los defectos o, en el panel de fotos, «Marcar como mal»: queda en rojo con un comentario opcional y se guarda en
`ResultadoEnsayo.marcas_revision` ({clave: comentario}; la clave es el `name` del campo o `foto:<tipo>`) por `marcar_revision`. «Devolver» (`_devolver`)
pasa el ensayo a borrador con esas marcas; el técnico ve el aviso y los datos en rojo (hoja, formulario, menú de secciones, fotos) y al volver
a terminar `_cerrar_linea` las limpia. La aprobación sigue siendo por solicitud en `revision_compresion`. Quien ejecutó el ensayo no puede devolverlo.

**Solicitudes por etapa (HU-LIMS-44).** `lista_solicitudes` calcula la etapa de cada una (`_etapa_solicitud`): por iniciar (pendiente),
por registrar (en marcha sin ningún `ResultadoEnsayo`), en proceso (con resultados) y terminados; pestañas con conteo (`?etapa=`), orden
registrar → proceso → iniciar → terminados, botón verde «Registrar» o ámbar «En proceso · N %» (terminados / ensayos). La pantalla
`resultados_solicitud` agrupa las líneas: en proceso, por registrar, terminados (`d.grupo`).

**Lista de resultados en filas (HU-LIMS-43).** `compresion_lista.html` + `static/css/resultados_lista.css`: pestañas separadas
Pendientes / Terminados con su conteo («faltan N», «N en curso») y una lista de filas (`.rr`) agrupada por fecha de entrega
(pendientes) o por el día en que se terminaron (terminados, más recientes primero); ya no hay tarjetas de «en curso» aparte.
`?recepcion=<id>` filtra por recepción. «Datos de probetas» ya no existe: quedó fuera el botón, la vista y la ruta.

**Formulario por secciones y hoja de resumen (HU-LIMS-41).** El formulario del registro ya no usa columnas CSS (causaban scroll
horizontal): `.rg-marco` = menú lateral `.rg-rail` (`[data-ir-sec]`) + secciones `.rg-sec[data-sec=cliente|medidas|rotura]`, una visible
a la vez en PC; bajo 900 px se apilan todas (solo scroll vertical). El resumen de la pantalla es una hoja tipo FOR-009 armada en JS
(`pintarResumen`) con los datos fijos de `hoja_estatica` (`json_script`, de `views_compresion.py`; la sesión sale de `_datos_sesion`,
que también devuelve el AJAX de `abrir_sesion_ensayo`). Las fotos de un lote van de a una por recuadro: en el recorte se marca el
recuadro «subiendo» antes de cerrar el modal para que la cola no repita el mismo. El modal de la sesión ocupa casi toda la pantalla.

**Registro compacto, video y equipos (HU-LIMS-40).** La pantalla del registro cuelga del `<body>` (JS la reubica) para quedar por
encima de todo el sistema; el formulario va en columnas CSS compactas dentro del modal. Guardar/Terminar viven bajo las fotos con
`form="form-registro"`. El video (`ResultadoEnsayo.video_archivo`, 300 MB, carpeta privada) se sube por XHR a
`subir_video_ensayo` y se baja por `video_ensayo`; nginx del host `laboratorio.` admite 320 MB (`deploy/nginx/grupovicaf.conf`:
hay que recargar nginx al desplegar). Los equipos se dan de alta desde la sesión con `crear_equipo_ajax` (permiso
`equipos.editar`). Las fotos se centran solas (`CentradoFoto.sugerir`) y se suben sin recorte; si no detecta nada, abre el recorte.
En PC solo se cargan archivos; en celular y tablet hay cámara y galería y, al abrir el formulario sin las 2 fotos de antes, un aviso.

**Panel de pantalla (HU-LIMS-29).** El «panel» (título, búsqueda, filtros y acciones)
de las 25 pantallas con `data-command-header` va siempre visible arriba: no hay
botón «Panel» ni X. El CSS está al final del `<style>` de `base_vicafpro.html`; una
pantalla nueva solo copia el bloque `command-header` de otra. El panel de
proyectos filtra por **movimiento** (`avance.con_movimiento`), «Hoy» por defecto.
Diseño (HU-LIMS-30): el panel es una sola barra [título | controles | acciones]; la
acción principal es el botón con degradado y la secundaria lleva
`command-header__action--secondary`. Para que una fila de controles quede debajo del
título se le pone la clase `command-header__fila`.

**Plantillas de cotización (HU-LIMS-28).** La plantilla y la cotización son la misma
pantalla: comparten `static/js/cotizacion-config.js` (la plantilla lo configura
con `window.CotizacionConfig.esPlantilla` y `condicionesJsonUrl`), los estilos
(`servicios/includes/_cot_estilos.html`) y el modal del detalle
(`servicios/includes/_detalle_modal.html`). Se guarda por fetch (JSON) y la norma
y el método de cada ítem van por código. Un cambio en esa pantalla se hace una
vez y vale para las dos. Se borraron `plantilla-config.js` y
`acordeon_plantilla.js` (copias viejas que ninguna pantalla cargaba).

**Borrador local (HU-LIMS-27).** Cotización, recepción de muestras, solicitud de
ensayo y datos de probetas guardan un borrador en el navegador
(`static/js/borrador_local.js`, `localStorage` por usuario y pantalla, 7 días);
al volver a abrir ofrecen «Restaurar borrador / Descartar». No toca la base: una
cotización a medias gastaría número de oferta. Se guarda solo tras un gesto de
la persona (el JS de la página mueve campos al arrancar) y se borra al guardar
bien (otra pantalla o redirección; con error de validación se conserva). La
cotización restaura antes de armar sus tablas (`temprano`); las pantallas con
filas dinámicas guardan el HTML de su tabla (`contenedores`).

**Informe tipo Word (fase 2).** Todo informe, también el de compresión, pasa por el
editor: al aprobar los resultados se abre `/proyectos/resultados/informe/<id>/editor/`
(`views_informe_editor.py`, `informe_editor.py`, permiso `informes.aprobar`).
TipTap 2.27.1 va empaquetado en `static/vendor/tiptap-2.27.1/` (sin CDN). El
`BorradorInforme` guarda el JSON del editor con autoguardado y control de
versión (409 si otra pestaña guardó antes) y un `VersionInforme` cada 10 min o
al cambiar de autor. Los «bloques de datos» (carátula, resultados, fotos,
equipos, firmas) solo guardan tipo y referencia y se dibujan desde la base
(`templates/proyectos/informe_bloques/`); el JSON se valida con lista blanca
antes de guardar y de renderizar. Emitir exige los bloques obligatorios y que
quien firma no haya ejecutado ningún ensayo; congela `html_emitido` y Celery
(`generar_informe_editor`) arma el PDF con WeasyPrint. El texto de los bloques
se puede seleccionar y copiar; con el permiso `informes.editar_datos` (no se da a
ningún rol por defecto) un bloque de carátula, resultados, equipos o notas se
puede «Convertir en texto editable» (nodo `bloqueEditado`): queda en el
historial, ya no se actualiza solo y el servidor rechaza (403) que alguien sin
el permiso lo cree o cambie su texto. El editor se abre a pantalla completa
(como Word: barra arriba, hoja A4 con cortes de página aproximados, barra de
estado con palabras, páginas y zoom); «Salir» vuelve a la vista con el menú.

**Ensayo de compresión (HU-LIMS-14).** `proyectos/views_compresion.py`:
el técnico registra en el celular cada probeta de ASTM C39 / EC001 asignada
(`/proyectos/resultados/`) con 6 fotos obligatorias recortadas con proporción
fija (2 antes, 2 durante la carga —probeta y display— y 2 después; Cropper.js 1.6.2 vendorizado; carga 18:7, probeta 4:7, en
`FotoEnsayo.PROPORCIONES`). La foto «durante la carga» (`durante`) queda en el registro y la revisión; el informe sigue usando las otras 5. Al abrir el recorte, `static/js/centrado_foto.js`
coloca el marco sobre la probeta o el display (en el celular, sin librerías;
si no encuentra nada claro deja el marco centrado). Antes de ese centrado general, `static/js/detector_ensayo.js` busca las
referencias del equipo del laboratorio (adaptado del programa de escritorio «REC FOTOS VICAF»): placas rojas y cinta blanca (probeta),
pizarra (fotos con pizarra) y marco azul con dígitos rojos (visor, foto «carga»); `CentradoFoto.analizar` arma con eso el marco de la
proporción fija. Si la foto parece de otro recuadro (display en uno de probeta o al revés), el recorte avisa y ofrece «Pasar a «…»» al
recuadro libre de su clase. La app hace lo mismo en el celular (`app_movil/lib/fotos/`, mismo detector en Dart, paquete `image`): si
cambia uno, cambiar el otro. Los umbrales son los del programa original: recalibrar con fotos reales si cambia el equipo o la luz. Sin las 6 fotos y la fecha no se puede terminar. El f'c se puede escribir en kg/cm² o MPa (`fc_unidad`, FOR-009): se guarda siempre en kg/cm².
Las fotos van a `ENSAYOS_FOTOS_DIR` (privado, nunca MEDIA_ROOT; en prod debe
existir, ser escribible por el servicio y entrar en el backup) y se sirven
por una vista con sesión. Permiso `ensayos.registrar`.
Medidas y cálculos (HU-LIMS-11 a 13): el formulario aparte de datos FOR-004 de la recepción se eliminó (HU-LIMS-43): esos datos y la
ubicación del proyecto se copian en el registro de cada ensayo;
el técnico abre una `SesionEnsayo` (T/HR y los 6 equipos con calibración
vigente; `Equipo` en `/proyectos/equipos/`, permisos `equipos.ver`/`equipos.editar`)
y registra masa, D1-D2, L1-L3, carga y fractura. Como en el formato de registro en papel
(versión 09): la sesión también pide anillos retenedores, neoprenos (con n.º de
usos) y la comprobación funcional de equipos (`SesionEnsayo.COMPROBACION`; si un
equipo no pasa, no se abre la sesión), y cada probeta lleva la verificación del
diámetro (calculada, ≤ 2 %), perpendicularidad y planitud (las marca el técnico),
defectos a-e (`tipos_defecto` + texto de «Otros») y si se grabó video. Las reglas de cálculo están en
`proyectos/calculos_compresion.py` (π = 3,1416 como la hoja del laboratorio) y
su copia de vista previa en `static/js/compresion_calculos.js`: si cambia una,
cambiar la otra.
Revisión e informe (HU-LIMS-15 a 19, `views_informe_compresion.py`): quien
tiene `informes.aprobar` devuelve o aprueba en `/proyectos/resultados/revision/`;
al aprobar (todas terminadas y sesiones cerradas) se pasa al editor del informe;
el PDF antiguo (`informe_compresion_pdf.html`, `generar_informe_compresion`)
solo queda para regenerar informes emitidos antes del editor. Excel con openpyxl (`informes.exportar`); envío al cliente con
`enviar_informe_cliente`.

**Cotización y tareas desde el correo (HU-LIMS-50).** «+ Req. Ensayo» se quitó (el ensayo siempre sale de una cotización);
en su lugar «+ Cotización» (barra y panel Lab / Tareas, solo con `cotizaciones.crear` y rol «gestiona») abre una ventana con lo que
`correo/cotizacion.py` leyó del correo: cliente (contacto guardado → correo del cliente → cotización anterior → RUC → participante →
dominio no gratuito → razón social en el texto; la lista de clientes tiene buscador: `select[data-buscador]` en `inspector.js`), contacto, teléfono, proyecto, referencia SOL y ensayos del catálogo con cantidad
(`REGLAS_ENSAYO` por código del tarifario). Verde = leído, ámbar = falta o dudoso. «Continuar» (fetch: la CSP del correo no deja un POST
que termine en otro host) firma los datos (`token_cotizacion`, 2 h, atado al usuario) y abre `servicios:crear_cotizacion?desde_correo=`
en el LIMS: la pantalla de siempre sin guardar nada (el número de oferta se asigna al guardar); al guardar queda un `VinculoHilo`.
Los requerimientos viejos siguen visibles. Las tareas se crean en una ventana como la del calendario (`_tarea_modal.html`:
título, fecha y hora, prioridad, responsable, correo vinculado, vista previa); `tarea_crear` acepta `vence_fecha`/`vence_hora`.

**Calendario ↔ correo (HU-LIMS-49).** El icono de dashboard del correo también abre en la misma pestaña. El calendario del LIMS trae «✉ Correo» (`data-abrir-correo`, solo si `puede_entrar_correo`) que abre `correo:abrir` — el correo con la sesión actual — en la misma pestaña (hay iconos para ir y volver); el icono de calendario de la barra del correo también. La barra superior del LIMS (`cabecera_base.html`) trae el mismo acceso como icono celeste de correo junto a Cotizaciones/Muestras/Ensayos (`puede_ver_correo` en `permisos_usuario`).

**Capacitaciones del personal (`capacitaciones`, HU-LIMS-80 a 92, DP-LIMS-80 a 87, Decisión Gerente 2026-12-21).** Rehace en
tablas el piloto del proveedor (`/mnt/project-files/capacitaciones-proveedor/`, un JSON único sobre Sites) con el mismo diseño y flujo.
Host propio `capacitaciones.<dominio>` en el proceso `lab` (`capacitaciones.middleware`, como el correo; dev
`capacitaciones.localhost:<puerto>`), URLconf `urls_capacitaciones.py`, CSP sin scripts en línea, `noindex`. **Única vía de ingreso:**
código de 6 dígitos por correo (`acceso.py`: hash HMAC, 10 min, uso único con `select_for_update`, 5 fallos bloquean 15 min
con `core/limites.py`, máx. 3 pedidos en 15 min, respuesta neutra), sesión de 30 días. **Acceso directo desde el LIMS** (pedido del Gerente 2026-12-21): icono «Capacitaciones» en `cabecera_base.html` (`puede_ver_capacitaciones` = perfil activo) → `capacitaciones:abrir` (`views_lab.py`) emite un enlace firmado de un solo uso (60 s, `capacitaciones/enlaces.py`) a `/entrar/`; «← Sistema» vuelve al LIMS (solo usuarios con clave). Quien no usa el LIMS sigue con el código. Portal en listas (`.linea`), no tarjetas; «Pendientes» = evaluaciones del piloto (también «en espera», sin contarlas). Convocar: buscador y contador sobre la lista de activos (con su correo) y «Convocar por correo» (`CapacitacionForm.por_correo`: correos pegados del personal registrado y activo; como el piloto, un correo desconocido o de baja se rechaza: el alta es solo en Personal). Cada persona es un `TrabajadorProfile` +
companion `PerfilCapacitacion` (regla 1); quien no usa el LIMS tiene usuario sin clave y rol «Personal (solo capacitaciones)» sin
permisos. Permisos `capacitaciones.administrar` (RR. HH.) y `capacitaciones.ver`. Reglas en `operaciones.py` y `reglas.py`
(ventana = mismo día del mes siguiente a la ejecución o recuperación, 5 días; nota = 20 % reacción + 80 % conocimiento, eficaz
≥ 4,00, calculada en el servidor; un envío por persona y versión; editar un examen respondido crea versión nueva con confirmación,
anula las respuestas y reabre). Avisos en campana y correo desde `capacitaciones@` por el SMTP de SES (`tasks.py`, Celery;
`Aviso.clave` deduplica; beat diario `barrido_diario` 07:00). Evidencias en el almacén privado del correo (`capacitaciones/…`),
descarga por Django. Bitácora `EventoCapacitacion`. Alta inicial: `manage.py capacitaciones_alta`. Despliegue:
`deploy/capacitaciones/README.md`. **Fase 2 (piloto, administración)**: retroalimentación por resultado bajo el umbral (`op.registrar_retroalimentacion`, aviso al trabajador), etapas del plan como el piloto (`op.estado_capacitacion`: Preparar examen, Revisión de RR. HH., En espera/En evaluación/Vencida, Volver a dictar solo con todas las respuestas, Eficaz), seguimiento con filtros rápidos, «Reabrir por N días» (`op.reabrir_vencidas`), primer examen con plazo vencido pide confirmar un plazo nuevo (`op.PlazoVencido`), FOR-008 imprimible (`/resultados/<id>/formato/`), CSV con `;`+BOM y sin fórmulas (`expedientes.py`), expediente ZIP por capacitación y por lote (Celery `armar_expedientes` → aviso con enlace; `capacitaciones/lotes/<perfil>/` en el almacén), Indicadores (anillos y columnas en SVG, barras `<progress>`: la CSP no admite estilos en línea), Inasistencias con CSV y Configuración (`ConfiguracionCapacitacion`, se copia a la capacitación al publicar su primer examen; recordatorio 0 = último día). Pendiente: OneDrive. **Examen en línea del capacitador** (pedido de RR. HH. 2026-12-22, como el «Crear examen en línea» del piloto): «Entregar examen» (`entregar_examen`) abre el mismo editor de 10 preguntas con clave (`_preguntas_editor.html`, compartido con el de RR. HH.); guarda borrador (`op.armar_examen_capacitador`) y «Entregar a RR. HH.» exige las 10 completas, marca `Examen.entregado_en` y avisa; RR. HH. lo revisa y publica en su editor y el sistema califica solo. Adjuntar archivo sigue como opción. Un borrador del capacitador sin entregar no cuenta como entregado (`Examen.ENTREGADO`); lo que guarda RR. HH. sí. Con examen publicado el capacitador ya no lo cambia. **Ajustes de RR. HH. (2026-12-22)**: varias fotos de la sesión como etiquetas (`VariasFotosField`, hasta 30 por envío; «Agregar más fotos» en la ficha, quitar deja al menos una), «Editar» también en ejecutadas/canceladas solo con los datos (`op.CAMPOS_DATOS`, convocatoria intacta) y «Eliminar» (`op.eliminar`, regla estricta, Decisión Gerente 2026-12-23: solo programada o cancelada sin evidencias ni examen y con motivo; lo dictado o con evidencias solo se cancela; borra la actividad de la Agenda y la bitácora guarda el motivo). **Otras evidencias** (registro firmado, examen del capacitador, recuperación): el capacitador solo las sube; «Corregir» (archivo nuevo y, entre registro y examen, el tipo, con motivo) es solo de RR. HH. (`op.corregir_evidencia`, pedido del Gerente 2026-12-23): el archivo anterior queda en el almacén y la bitácora guarda ruta, sha256 y motivo. Iconos en `_icono.html`.

**Calendario (HU-LIMS-21).** `CalendarioCategoria` es el «calendario»: de
equipo (con `CalendarioMiembro` que ve o ve y crea; sin miembros lo ven todos)
o personal (solo su dueño, ni el superusuario). Una actividad con participantes
la ven solo ellos y quien la creó. Toda consulta pasa por
`actividades/visibilidad.py` (404 si no se ve, 403 si no puede crear en ese
calendario). El cliente es opcional (solo referencia); «Enviar aviso al
cliente» encola `actividades.tasks.enviar_aviso_cliente` (sin observaciones).
Frontend en `static/js/calendario.js` + `static/css/calendario.css`.

**API de la app móvil (VCF-APP, app `api`).** REST con DRF bajo `/api/v1/` solo en `urls_lab.py` (la web y el
host del correo dan 404). v1 = autenticación JWT (simplejwt): `auth/login/` (usuario o correo, mismo backend que
el login web), `auth/refresh/` (rota y anula el anterior; rechaza cuentas inactivas), `auth/logout/` (lista negra)
y `auth/me/` (ficha, rol y permisos `módulo.acción` de `api/perfil.py`, lista blanca), `auth/cambiar-clave/` (anula los refresh
de todos los celulares). Con clave temporal, todo endpoint salvo `me` y `cambiar-clave` da 403 (`api/permissions.SinClaveTemporal`,
en los permisos por defecto: un endpoint nuevo lo hereda). Sin sesión ni CSRF: solo
`Authorization: Bearer`. Límite de intentos por IP y por usuario (`api/throttles.py`, cache Redis;
`API_NUM_PROXIES=1` en prod para leer la IP de nginx). Contrato en `docs/api/openapi-v1.yaml` (drf-spectacular):
regenerarlo al cambiar la API. Guía en `docs/api/README.md`.
Correo en la app (`api/correo.py`, HU-APP-01 a 08; bandeja de 20 en 20, «Cargar más»): `correo/cuentas/`, `.../carpetas/<id>/hilos/`, `correo/hilos/<id>/` (lo
marca leído), `leido/`, `responder/` (202, Celery `correo`; `clave` evita doble envío), `asignar/`, `atendido/` y
`correo/adjuntos/<id>/enlace/`; v1.1: `correo/borradores/` (crear, PATCH, adjuntos multipart, `enviar/`), `contactos/` y
`buscar/` (`correo/buscador.py`, el mismo filtro que la pantalla Buscar); avisos push: `dispositivos/` (`DispositivoMovil`) y
`api.tasks.avisar_correo_nuevo` (FCM HTTP v1, solo remitente y asunto; apagado sin `FCM_CREDENCIALES`). Sin lógica propia: reutiliza `correo/cuentas.py`, `presentacion.py`, `respuestas.py`
(responder/reenviar y cola de salida, también lo usa la web) y `asignaciones.py`. Un cambio en esas reglas vale para las dos.
Paridad con el correo de escritorio (Decisión Gerente 2026-12-05, `docs/api/paridad-correo-app.md`): `api/correo_gestion.py`
(acciones, carpetas, seguimiento, etiquetas, notas, tareas, vínculos, plantillas, firmas, reintentar, vencimientos,
«+ Cotización», contacto) sobre `correo/acciones.py` y `correo/gestion.py`, que también usan las vistas web.
**App Flutter (`app_movil/`, Android).** Consume esta API sin lógica propia: bandeja de 20 con «Cargar más», filtros,
selección múltiple, hilo con Seguimiento y Actividad, redactar/responder siempre como borrador, buscar con filtros,
«+ Cotización», Pendientes, tema claro/oscuro (`lib/tema.dart`), todo en español de Perú (`locale` es-PE y `GlobalMaterialLocalizations.delegates` en `main.dart`: selectores de fecha y hora, «Aceptar/Cancelar») y avisos FCM. `API_URL` y Firebase van por `--dart-define`. El HTML del
correo se pinta con widgets nativos (`flutter_widget_from_html_core`), sin WebView. Pruebas: `flutter test` (servidor
falso) y `test/contrato_test.dart` contra un LIMS real. CI aparte (`.github/workflows/app-movil.yml`) con APK de prueba.
Agenda en la app (Decisión Gerente 2026-12-05): `api/agenda.py` (`agenda/calendarios|personas|actividades/`) sobre
`actividades/visibilidad.py` y los permisos `calendario.*` de la web; pestaña «Agenda» (mes + día, crear, editar, completar,
eliminar, invitar). Diseño estilo Gmail con la letra Figtree empaquetada (`app_movil/assets/fuentes`, OFL).
LIMS en la app (Decisión Gerente 2026-12-09): pestaña «Inicio» (la app abre ahí) = dashboard del LIMS por `GET lims/dashboard/`
(`api/dashboard.py`, lista blanca sobre `core/dashboard.construir_dashboard`: un cambio en el dashboard web vale para los dos);
gráficos con widgets propios en `lib/pantallas/dashboard.dart`.
Muestras en la app (Decisión Gerente 2026-12-09, DP-APP-11 a 14; HU-APP-15 a 19): barra Inicio·Correo·Laboratorio·Agenda·Más (Pendientes pasó al menú del correo y a Más). `api/muestras.py` (`lims/recepciones/` lista de 20 y alta, `<id>/`, `<id>/muestras/`, `<id>/pdf/` enlace firmado de 300 s, `<id>/whatsapp/`, `lims/proyectos/`, `lims/catalogos/muestras/`; permisos `muestras.ver|crear|editar`, `clave` evita doble guardado) sobre `proyectos/recepciones.py`, que también guarda la recepción de la web (`guardar_desde_web`): un cambio en esa lógica vale para las dos. El PDF firmado se abre sin sesión en `proyectos:pdf_recepcion_firmado`. Pantallas: `lista_recepciones.dart`, `recepcion.dart`, `nueva_recepcion.dart`. La recepción sigue el formulario de escritorio (FOR-022; Decisión Gerente 2026-12-10): pasos 01 Control (razón social, procedencia* y responsable de entrega* con mínimo 2 letras, teléfono, fecha y hora de arribo, fecha de muestreo) y 02 Muestras (registro a pantalla completa con el ID de laboratorio V-M-AAAA-SIGLA-NNNN por adelantado —`prefijo` y `siguiente` en el catálogo—, «Agregar a la lista», editar, duplicar, quitar y «Nuevo tipo» por `proyectos/recepciones.crear_tipo_muestra`, que usa también la web).
Tope de muestras (Decisión Gerente 2026-12-10): el proyecto prevé `numero_muestras` (suma de la cotización, corregible solo con el permiso `muestras.exceder`) y una fila de muestra cuenta como una; pasarse lo bloquea, en web y app, salvo con ese permiso («Autorizar muestras adicionales», sin rol por defecto), y queda en la bitácora con el motivo. Regla única en `proyectos/recepciones.controlar_tope`; la API responde 409 con `codigo` `excede_bloqueado` o `excede_autorizable` (la app pide el motivo y reenvía `motivo_exceso`). Sin previstas (0) no hay tope.
Laboratorio = panel de proyectos (Decisión Gerente 2026-12-09, DP-APP-15 a 18; HU-APP-20 a 22): el proyecto nace de una cotización aprobada y de él cuelgan muestras, ensayos, resultados e informes, como en escritorio. `api/panel.py` (`lims/panel/proyectos/` y `<id>/`, permiso `proyectos.ver`; `lims/recepciones/?proyecto_id=`) reutiliza `proyectos/avance.py` (avance por muestra, acción más urgente, pestañas y filtro de movimiento, «Hoy» por defecto): un cambio ahí vale para la web y la app. Laboratorio abre solo en el panel (`laboratorio.dart` + `proyectos.dart`); muestras, ensayos e informes viven dentro de cada proyecto (`proyecto.dart`: cadena cotización → proyecto → muestras → ensayos → informes, cada etapa «Hecha» o «Siguiente etapa»; «Registrar muestras» abre Nueva recepción con el proyecto ya elegido). Ensayos en la app (Decisión Gerente 2026-12-10, HU-APP-23 a 26): la etapa «Ensayos» del proyecto abre sus solicitudes (`solicitudes.dart`: etapas por iniciar/por registrar/en proceso/terminados, avance N de M, ▶ Iniciar) y «Asignar ensayos» (`asignar_ensayos.dart`, como el modal de escritorio: una tarjeta por ensayo pendiente con varias muestras, técnico y entrega; «Para todos»; plazo en días ↔ entrega; «Añadir ensayo» del catálogo con su incidencia; corregir o quitar lo asignado sin resultado; incidencias). `api/ensayos.py` (`lims/panel/proyectos/<id>/solicitudes|asignacion/`, `lims/solicitudes/<id>/`, `iniciar/`, `pdf/` firmado 300 s → `proyectos:pdf_solicitud_firmado`, `lims/catalogos/servicios/`) arma los mismos arreglos del formulario web y llama a `proyectos/solicitudes.py` (`guardar_solicitud`, `estado_asignacion`, `etapa_solicitud`, `iniciar_solicitud`), que también usa `gestionar_solicitud_ensayo`: un cambio en esa lógica vale para las dos. «Asignar ensayos a N muestras» del panel ya se hace en la app (`ACCIONES_EN_APP`). Programa del día en la app (Decisión Gerente 2026-12-10, HU resultados_v1, Entrega A = HU-APP-30 a 32; regla: la app hace exactamente lo de escritorio): Laboratorio trae «Programa del día» y «Mis ensayos» (también para el técnico sin `proyectos.ver`). `api/programa.py` (`lims/programa/?fecha=`, `lims/programa/<fecha>/clientes/<id>/` y `.../medidas/` GET/POST con `autoguardar`, `lims/mis-ensayos/?vista=`) usa `proyectos/programa.py` (`lineas_del_dia`, `agrupar_por_cliente`, `hoja_cliente`), `proyectos/medidas_lote.py` (rangos, fecha mínima, `autoguardar`/`guardar`, trazabilidad) y `proyectos/mis_ensayos.py` (`listar`, `estado_visible`), que también usan `programa_dia`/`programa_cliente`/`_medidas_en_lote`/`mis_ensayos_compresion`: un cambio vale para las dos. Pantallas `programa_dia.dart`, `medidas.dart` (guarda al salir de cada campo, reintenta sin señal), `mis_ensayos.dart`. Registro de la probeta en la app (Entrega B, HU-APP-33 a 38; regla: exactamente lo de escritorio): `api/registro.py` (`lims/resultados/<id>/` GET/POST, `.../fotos/<tipo>/`, `lims/fotos/<id>/`, `lims/sesion/`, `abrir/`, `cerrar/`) no tiene reglas propias: pone el usuario del token en la petición de Django y llama a `views_compresion._registrar` (guardar/autoguardar/terminar con `_aplicar_todo`, cálculos del servidor, sesión con la misma fecha, `_cerrar_linea`, trazabilidad), `subir_foto_compresion`/`foto_compresion` (recorte al centro con la proporción fija) y `abrir_sesion_ensayo`/`cerrar_sesion_ensayo` (mismo `AbrirSesionForm`); la app manda formularios `x-www-form-urlencoded`/multipart con los mismos nombres de `compresion_registro.html` y convierte los mensajes en JSON. Un cambio en esas vistas vale para las dos. Pantallas `registro.dart` (orden del laboratorio: cliente, medidas, fotos antes, carga + resultado + fotos durante, rotura + fotos después; generales con el formulario del admin; marcas de devueltas en rojo) y `sesion_ensayo.dart`; fotos con `image_picker`. Video, reabrir, revisión con marcas, aprobación e informe siguen en PC. **Resultados de la solicitud en la app** (Decisión Gerente 2026-12-10): la pantalla de la
solicitud iniciada muestra lo mismo que `/proyectos/resultados/solicitud/<id>/` (`lims/solicitudes/<id>/resultados/` sobre
`views_compresion.datos_resultados_solicitud`, que también dibuja la web): los 4 pasos, avance, aviso de datos del cliente, la sesión
de cada técnico con «Abrir», «Medir y pesar todas primero» (`lims/solicitudes/<id>/medidas/`, `lineas_medidas_solicitud` + la misma
`medidas_lote`; `PantallaMedidas(ruta:)` sirve a la hoja del día y a la solicitud) y cada ensayo (en proceso / por registrar /
terminados, fotos N de 6) abre su registro (`PantallaRegistro`). Pantalla `resultados_solicitud.dart`.
**Capacitaciones en la app** (Decisión Gerente 2026-12-23, DP-APP-30/31 A y luego «lo que tiene escritorio en modo app»):
`api/capacitaciones.py` (`/api/v1/capacitaciones/…`, 35 rutas; RR. HH. corrige evidencias con POST `evidencias/<id>/`) sobre `capacitaciones/operaciones.py`, los mismos formularios y
`capacitaciones/acceso.py` (sin reglas propias; `views.datos_indicadores` lo comparten web y API). Solo usuarios del LIMS con
`PerfilCapacitacion`; el personal sin clave sigue entrando con el código en la web. Descargas por `capacitaciones/enlace/`
(enlace firmado de un solo uso a la web). Pantallas en `app_movil/lib/pantallas/capacitaciones/`.
Guía en `app_movil/README.md`. Si cambia un endpoint, actualizar `app_movil/lib/api/` y `test/datos.dart`.
**Oferta técnico-económica (FOR-001 v7).** El PDF de la cotización
(`servicios/oferta_pdf.py` + `templates/servicios/oferta_pdf.html`, WeasyPrint)
copia el Word oficial: marco gris con cuadro naranja, cabecera con logo y
contactos (`static/img/oferta/`), código del formato girado con «Página X de Y»,
tabla de ítems con categorías A/B y subcategorías a/b, notas numeradas,
secciones 2… con grupos, contactos, datos de pago y firmas. Los textos de
condiciones salen del Word a `servicios/seeds/condiciones.py`
(`python cargar_condiciones.py --apply [--solo-word]`): lo resaltado en el Word
que es un dato a completar va entre llaves dobles (amarillo en el formulario, sin
llaves en el PDF); los párrafos resaltados completos son alternativas sin marcar.
Si cambia la versión del Word, actualizar `FORMATO` en `oferta_pdf.py` y el seed.

### Capa web (pública) — prefijo `web_` obligatorio

| App | Responsabilidad |
|---|---|
| `web_inicio` | Carrusel y home |
| `web_nosotros` | Misión, visión, documentos |
| `web_acreditacion` | Acreditación INACAL y alcance |
| `web_catalogo` | Publicación sobre `servicios`, `clientes` y `trabajadores` |
| `web_zonas` | **Descartada** (D-VCF-002): no se crean landing pages por ciudad |
| `web_contacto` | Mensajes y solicitud de cotización pública |
| `web_empleo` | Convocatorias y postulaciones |
| `web_portal` | **Reemplazada** por `portal_clientes` en su propio subdominio (abajo) |

**Portal de clientes (`portal_clientes`, VCF-WEB_PROPUESTA-PORTAL_v1).** Tercer rol `SITE_ROLE=clientes`
(`urls_clientes.py`, sin admin; en dev `http://clientes.localhost:8002`, servicio `clientes` del compose). Cuenta =
`auth.User` + `CuentaPortal`; el vínculo con la empresa es `MembresiaCliente` y no da acceso hasta que el laboratorio la
aprueba en el admin del LIMS (acción «Aprobar acceso»). `core.backends` separa internos y externos: el portal solo admite
cuentas del portal sin perfil de personal; LIMS, correo, admin y API rechazan las cuentas del portal. Toda consulta pasa por
`portal_clientes/acceso.py` (404 si no es de su empresa); los estados para el cliente salen de `seguimiento.py` (5 etapas).
Solo se ven cotizaciones Enviada/Aceptada/Rechazada; «Aceptar» deja `RespuestaCotizacion` y el estado lo sigue poniendo
`aprobar_cotizacion`. Ingreso y registro usan la misma pantalla del login del LIMS (`login.css` + `.pa-*` en `portal.css`); el registro elige
Empresa (RUC + razón social) o Persona natural (DNI; se busca su RUC 10) y crea ya el pedido de acceso. «Continuar con
Google» es OAuth propio (`google_iniciar`/`google_volver`, sin librerías; `GOOGLE_OAUTH_CLIENT_ID/SECRET`, redirección
`<PORTAL_URL>/google/volver/`); sin credenciales el botón avisa que no está activo. Correos por Celery (`PORTAL_REMITENTE`;
en dev el worker los manda a Mailpit). Datos de prueba:
`python manage.py seed_portal_demo [--clave …]` (cuenta demo@cliente.pe; imprime la clave; solo DEBUG).

**El prefijo `web_` es obligatorio**: `core`, `clientes`, `trabajadores` y `servicios` ya
existen en la capa LIMS y Django no admite dos apps con el mismo label.

## Reglas no negociables

1. **Nunca duplicar modelos del LIMS.** Las apps `web_*` no definen `Cliente`, `Servicio`
   ni `Trabajador`. Leen los modelos del LIMS y añaden, cuando hace falta, un modelo
   companion con `OneToOneField` (ej. `web_catalogo.ServicioPublicado`).

2. **Lista blanca de campos en toda vista pública.** La BD contiene RUCs, montos,
   vouchers y `codigo_confidencial`. Usar `.only()` / `.values()` con campos explícitos.
   Prohibido pasar un modelo del LIMS completo a una plantilla pública.

3. **Campos prohibidos en cualquier respuesta pública:**
   `Cliente.codigo_confidencial`, `Cliente.ruc`, `Cliente.firma_electronica`,
   `Proyecto.monto_cotizacion`, `Proyecto.codigo_voucher`,
   todo `Cotizacion` salvo la del propio cliente autenticado,
   `TrabajadorProfile.firma_electronica`.

4. **`urls_web.py` no incluye `admin/`.** El admin vive solo en `urls_lab.py`.

5. **Cookies de sesión aisladas** vía `SESSION_COOKIE_NAME = f'gv_{SITE_ROLE}_sessionid'`.

6. **Nada de secretos en el código.** Todo por `.env`. `.env.example` sí se versiona,
   con claves pero sin valores.

7. **Toda tarea de más de ~1 segundo va a Celery**: PDF, QR, correo, SMS.

8. `AUTH_USER_MODEL` es el `auth.User` por defecto. No cambiarlo: `actividades` y
   `proyectos` importan `django.contrib.auth.models.User` en migraciones ya aplicadas.

## Reglas SEO (aplican a toda página pública)

9. **Un H1 por página**, con la keyword objetivo. Nunca cero, nunca dos.

10. **Una keyword principal por URL.** Dos páginas compitiendo por la misma frase se
    canibalizan. Antes de crear una página, verifica que su keyword no esté ya asignada.

11. **Todo modelo con página propia hereda de `SeoModel`** (`grupovicaf/seo.py`):
    slug, meta_title (≤60), meta_description (≤160), noindex, imagen_og.

12. **Canonical absoluto en toda página**, construido con `SITE_URL`.

13. **Datos estructurados JSON-LD** según el tipo: `LocalBusiness` global,
    `Service` en servicios y zonas, `FAQPage` donde haya preguntas frecuentes,
    `BreadcrumbList` en toda página interna, `JobPosting` en convocatorias.

14. **NAP consistente.** Nombre, dirección y teléfono idénticos en JSON-LD, footer y
    página de contacto. Definidos en un solo lugar, nunca hardcodeados por plantilla.

15. **`noindex` obligatorio** en `/portal/`, `/proyectos/v/` y cualquier vista con datos
    de cliente. Excluidas del sitemap.

16. **Nunca generar contenido de zona o servicio por plantilla sustituyendo la ciudad.**
    Eso es una doorway page y Google la penaliza. Dejar placeholder marcado como
    PENDIENTE DE REDACCIÓN y avisar.

17. **Rendimiento es ranking**: `output.css` purgado, imágenes con `width`/`height` y
    `loading="lazy"`, fuentes con `font-display: swap`, sin JS bloqueante en el `<head>`.

18. **Toda URL que cambie necesita un 301** desde la ruta antigua de vicafpro.

## Comandos

### Docker (desarrollo)

Servicios: `db` (Postgres 16), `redis` (Redis 7), `lab` (:8000), `web` (:8001),
`node` (Tailwind en modo watch, se activa en F3).

```bash
docker compose -f docker-compose.dev.yml up -d
docker compose -f docker-compose.dev.yml exec lab python manage.py migrate
docker compose -f docker-compose.dev.yml exec lab python manage.py test
docker compose -f docker-compose.dev.yml exec lab python manage.py auditar_seo
docker compose -f docker-compose.dev.yml logs -f lab web
docker compose -f docker-compose.dev.yml down          # conserva el volumen postgres_data
```

Si el puerto 8000 del host ya está ocupado por otro proyecto, fija
`LAB_HOST_PORT=<puerto libre>` en `.env` (el contenedor sigue escuchando en
8000 internamente; solo cambia el mapeo hacia el host).

`db` y `redis` **no publican puertos al host** por defecto: `lab`/`web` los
resuelven por nombre de servicio (`db`, `redis`) dentro de la red de Compose.
Para entrar con un cliente psql/redis-cli desde el host, usa
`docker compose -f docker-compose.dev.yml exec db psql -U grupovicaf`.

`grupovicaf/settings/dev.py` usa Postgres solo si `DB_HOST` está definido en
el entorno (así lo inyecta `docker-compose.dev.yml` vía `.env`); sin Docker,
sigue cayendo a `db.sqlite3` como hasta ahora.

### Pruebas E2E (Playwright)

```bash
E2E_PYTHON=venv/bin/python npm run test:e2e   # levanta lab y web, siembra y prueba
```

Detalle en `e2e/README.md`. Datos fijos con `python manage.py sembrar_e2e`
(solo `DEBUG=True`). Job `e2e` en `.github/workflows/ci.yml`.

### Restaurar/migrar datos al Postgres del contenedor

**Estado: hecho.** `db.sqlite3` (backup, no se borra) ya se migró al Postgres
del contenedor dev. No hay un volcado `.sql` versionado (los
`.sql`/`.gz`/`.zip`/`.dump` están en `.gitignore`). El volcado se acota a las
apps del LIMS — `auth.user`, `clientes`, `trabajadores`, `servicios`,
`proyectos`, `actividades` — porque las apps `web_*` y `siteconfig` traen su
propio seed vía migraciones de datos (`RunPython`) y algunas (`web_nosotros`)
ya tenían contenido propio en Postgres que no viene de `db.sqlite3` y no debe
pisarse:

```bash
# 1. Volcar desde sqlite (fuera de Docker, con DB_HOST vacío para no apuntar a Postgres)
DB_HOST= SITE_ROLE=lab DJANGO_SETTINGS_MODULE=grupovicaf.settings.dev \
  venv/bin/python manage.py dumpdata auth.user clientes trabajadores servicios proyectos actividades \
  --natural-foreign --natural-primary \
  --indent 2 -o db_dump.json

# 2. Con los contenedores arriba y el volumen de código montado en /app:
docker compose -f docker-compose.dev.yml exec lab python manage.py migrate
docker compose -f docker-compose.dev.yml exec lab python manage.py loaddata db_dump.json
rm db_dump.json   # no versionar el volcado
```

`--natural-primary` solo afecta a `auth.User` (el único modelo del volcado
con `natural_key()`); el resto conserva su PK explícita de sqlite, así que
`loaddata` sobreescribe por PK cualquier fila placeholder que ya existiera en
Postgres (p. ej. las `Norma`/`Metodo`/`CategoriaServicio` de prueba creadas a
mano mientras la tabla estaba vacía).

> **Resuelto**: el desborde conocido de `Servicio.objects.get(pk=16).nombre`
> (156 caracteres contra `max_length=150`) ya no existe — el campo se amplió
> a `max_length=255` en un commit posterior. Una auditoría completa de los
> 173 `CharField`/`SlugField` de las 13 apps propias contra los datos reales
> de `db.sqlite3` (2026-08-31) no encontró ningún campo desbordado.

### Restaurar el dump de Postgres en producción (EC2)

Volcado generado con `pg_dump -F c` (formato *custom*, comprimido, admite
`pg_restore --clean` para reemplazar el esquema existente):

```bash
# En el host de producción, con el contenedor db arriba:
docker compose cp grupovicaf_YYYYMMDD.dump db:/tmp/grupovicaf.dump
docker compose exec db pg_restore -U grupovicaf -d grupovicaf --clean --if-exists /tmp/grupovicaf.dump
docker compose exec db rm /tmp/grupovicaf.dump
docker compose exec lab python manage.py migrate   # por si el dump es de una revisión anterior
```

### Actualizar contenido web sin tocar el LIMS

AWS es la fuente de verdad del LIMS (`clientes`, `trabajadores`, `servicios`,
`proyectos`, `actividades`) y **nunca se sobrescribe** desde dev. Cuando lo
que cambió en local es solo contenido web (`web_inicio`, `web_nosotros`,
`web_acreditacion`, `web_catalogo`, `web_contacto`,
`siteconfig`), se sube con este procedimiento en vez de `pg_restore`.

**El problema de fondo**: `LineaServicio.ensayos` (M2M), `Acreditacion.
servicios_acreditados` (M2M) y `ServicioPublicado.servicio` (FK) apuntan a
`servicios.Servicio`. Los IDs de esa tabla NO coinciden entre bases (dev
tiene 99 `Servicio` de prueba, AWS tiene los 14 reales) — subir esos campos
tal cual enlazaría cada línea/ensayo al `Servicio` equivocado. Además,
`ServicioPublicado.categoria` es un FK NOT NULL a `servicios.
CategoriaServicio`, y en dev esa tabla solo tiene categorías placeholder
("Categoria 1", "cATEGORÍA 2"...) sin ningún significado real — no hay nada
que emparejar por nombre ahí, así que el volcado no puede traer esa columna.

**1. En dev, generar el paquete** (no se versiona, ver `.gitignore`):

```bash
docker compose -f docker-compose.dev.yml exec lab python manage.py exportar_datos_web --output-dir /tmp
docker compose -f docker-compose.dev.yml cp lab:/tmp/web_dump.json .
docker compose -f docker-compose.dev.yml cp lab:/tmp/web_dump_relink.json .
```

Produce dos archivos:
- `web_dump.json`: fixture estándar de Django (todo `web_*`/`siteconfig`
  excepto `ServicioPublicado`), con `LineaServicio.ensayos`,
  `Acreditacion.servicios_acreditados`, `ServicioPublicado.servicio`,
  `SolicitudCotizacionWeb.cliente/cotizacion` y `MensajeContacto.
  atendido_por` vacíos.
- `web_dump_relink.json`: lo que depende del catálogo LIMS — cada
  `ServicioPublicado` (con su `servicio` original como snapshot de
  nombre/código, no de ID) y las listas de `Servicio` que cada
  `LineaServicio`/`Acreditacion` tenía vinculadas.

**2. Copiar ambos archivos al host de producción** (`scp`, no por git) y, con
los contenedores arriba:

```bash
docker compose cp web_dump.json lab:/tmp/web_dump.json
docker compose cp web_dump_relink.json lab:/tmp/web_dump_relink.json

# 2a. Recrea ServicioPublicado con su mismo pk y una categoría placeholder
#     explícita ("Sin categorizar (pendiente)") — hay que reasignarla a mano
#     desde el admin después. Sin este paso, el loaddata de 2b falla: NOT
#     NULL en categoria_id apuntando a un modelo que no se sube.
docker compose exec lab python manage.py cargar_servicios_publicados /tmp/web_dump_relink.json

# 2b. Todo lo demás, con PK preservada (PreguntaFrecuente,
#     ZonaCobertura.servicios, SolicitudCotizacionItem ya resuelven bien
#     porque ServicioPublicado quedó cargado en el paso anterior).
docker compose exec lab python manage.py loaddata /tmp/web_dump.json

# 2c. Revincula por código de facturación / nombre normalizado contra el
#     catálogo REAL de esta base. Dry-run por defecto — revisa el reporte
#     antes de repetir con --apply.
docker compose exec lab python manage.py revincular_catalogo /tmp/web_dump_relink.json
docker compose exec lab python manage.py revincular_catalogo /tmp/web_dump_relink.json --apply

docker compose exec lab rm /tmp/web_dump.json /tmp/web_dump_relink.json
```

`revincular_catalogo` nunca adivina: los casos ambiguos (dos `Servicio` con
nombre parecido) o sin match quedan reportados para vincular a mano desde el
admin (`autocomplete_fields`), igual que ya advierte
`poblar_catalogo_ensayos.py` para los ensayos con variantes en el LIMS.

**3. Pendiente manual después de aplicar**: reasignar en el admin la
categoría real de cada `ServicioPublicado` (quedó en "Sin categorizar
(pendiente)") y resolver los casos que `revincular_catalogo` reportó como
ambiguos o sin match.

### Producción

```bash
docker compose build
docker compose up -d
docker compose exec lab python manage.py migrate
docker compose exec lab python manage.py collectstatic --noinput
```

Los servicios `worker` (Celery, `-A grupovicaf worker`) y `beat`
(`-A grupovicaf beat`) corren en dev y prod. Tareas de más de ~1s:
estampado de QR + notificación del `InformeFinal` y los correos del
formulario de contacto (`web_contacto.tasks`). Periódicas (`beat`):
barrido diario de proyectos con `fecha_entrega_estimada` vencida
(`proyectos.tasks.notificar_proyectos_vencidos`, 07:30 America/Lima).
Sin `nginx` todavía — se añade en una fase posterior.

El **cache** usa Redis en la DB 0; el **broker/backend de Celery** en la
DB 1 de la misma instancia, para que limpiar el cache no borre la cola
(`_redis_db()` en `settings/base.py`; override con `CELERY_BROKER_URL` /
`CELERY_RESULT_BACKEND`).

Los estáticos/media viven en volúmenes nombrados (`static_volume`,
`media_volume`) compartidos entre `lab` y `web`, listos para que nginx los
sirva directamente cuando se añada.

### Local sin Docker

```bash
SITE_ROLE=lab python manage.py runserver 8000
SITE_ROLE=web python manage.py runserver 8001
SITE_ROLE=lab celery -A grupovicaf worker -l info   # requiere Redis local
SITE_ROLE=lab celery -A grupovicaf beat -l info     # tareas periódicas
```

## Flujo de trabajo

- Una rama por fase: `feat/f1-settings-split`, `feat/f2-docker`, etc.
- Revisar toda migración generada antes de commitear.
- Antes de cada commit: `SITE_ROLE=web python manage.py check --deploy`.
- Referencia del proyecto web anterior: `_ref/vicafpro` (solo lectura, ignorado por Git).
  Fixtures en `_ref/fixtures/`, media en `_ref/media_vicafpro/`.
