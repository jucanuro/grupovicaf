# VCF-LIMS · Rotura de probetas · Requisitos, Fase A (BORRADOR)

| Dueño | Versión | Fecha | Estado |
|---|---|---|---|
| DLF (Claude) | v0.2 borrador (Fase A implementada en rama, sin aprobar) | 2026-12-01 | Pendiente de aprobación del Gerente (G2). Origen: `proc/VCF-LIMS_HU_CU_rotura-probetas_v2.md` (v2.1) |

> Alcance de esta fase: HU-LIMS-50 (edad en horas), HU-LIMS-51 (corrección T/HR), HU-LIMS-52 (certificados de equipos).
> Fuera: incertidumbre (HU-54), anexo FOR-152 (HU-54), textos condicionales (HU-57) y controles de norma (HU-58). Esperan DP-28, DP-30, DP-23 y DP-31.
> Decisiones ya tomadas por el Gerente y usadas aquí: DP-20 A (corrección solo si L/D ≤ 1,75), DP-22 C (repetibilidad por técnico con respaldo del laboratorio, no se usa en esta fase), DP-27 A (edad solo en horas bajo 3 días).

## Requisitos (EARS)

### HU-LIMS-50 · Edad con hora de moldeo y de ensayo
- **REQ-LIMS-R01** CUANDO se registre la fecha de fabricación de una probeta, EL SISTEMA DEBE permitir registrar la hora de inicio del moldeo. (Verificable.)
- **REQ-LIMS-R02** SI la edad solicitada o calculada es menor a 3 días ENTONCES EL SISTEMA DEBE exigir la hora de moldeo y la hora de ensayo antes de terminar el ensayo. (Verificable.)
- **REQ-LIMS-R03** EL SISTEMA DEBE calcular la edad como fecha-hora de ensayo menos fecha-hora de moldeo. (Verificable.)
- **REQ-LIMS-R04** SI la edad es de 3 días o más ENTONCES EL SISTEMA DEBE reportarla en días enteros y «-» en horas. (Verificable.)
- **REQ-LIMS-R05** SI la edad es menor a 3 días ENTONCES EL SISTEMA DEBE reportarla en horas enteras, en la fila «horas», y «-» en la fila «días». (Verificable.)

### HU-LIMS-51 · Corrección de T y HR con el certificado del termohigrómetro
- **REQ-LIMS-R06** DONDE el equipo sea termohigrómetro, EL SISTEMA DEBE guardar por certificado los puntos de calibración de T y de HR (lectura del equipo y corrección). El valor convencional es lectura más corrección. (Verificable.)
- **REQ-LIMS-R07** EL SISTEMA DEBE calcular A y B por mínimos cuadrados con esos puntos (equivalente a PENDIENTE e INTERSECCION.EJE). Caso de referencia: TMG-006 → A_T 1,02037, B_T −0,47531, A_HR 1,24804, B_HR −13,57386. (Verificable con el libro 5160.)
- **REQ-LIMS-R08** CUANDO se registre T o HR en una sesión, EL SISTEMA DEBE guardar la lectura cruda y la corregida Y = A·X + B con el certificado vigente a la fecha de la sesión. Caso de referencia: T 19,5 → 19,42; HR 75,3 → 80,40. (Verificable.)
- **REQ-LIMS-R09** EL SISTEMA DEBE imprimir en el FOR-039 los valores corregidos con 2 decimales. (Verificable.)
- **REQ-LIMS-R10** SI el termohigrómetro no tiene puntos de calibración ENTONCES EL SISTEMA DEBE impedir usarlo en una sesión nueva. [Propuesto, DP-21 A pendiente de confirmar: se implementa con A.] (Verificable.)

### HU-LIMS-52 · Certificados de calibración
- **REQ-LIMS-R11** DONDE el equipo sea prensa, EL SISTEMA DEBE guardar por certificado la tabla «carga nominal (kN) → incertidumbre expandida (%) con k = 2» y la resolución (kN). Caso de referencia: PRC-001, 10 puntos de 101 a 995 kN. (Verificable.)
- **REQ-LIMS-R12** DONDE el equipo sea vernier, EL SISTEMA DEBE guardar por certificado los coeficientes de U = (X^a + Y^b·L^c)^d en µm, el factor k y la resolución (mm). Caso de referencia: VER-001 → X 11,7; a 2; Y 0,01; b 2; c 2; d 0,5; k 2; resolución 0,02. (Verificable.)
- **REQ-LIMS-R13** DONDE el equipo sea termohigrómetro, EL SISTEMA DEBE guardar los 3 puntos de T y de HR del párrafo de HU-51. (Verificable.)
- **REQ-LIMS-R14** EL SISTEMA DEBE conservar los certificados anteriores y usar en cada ensayo el vigente en su fecha. (Verificable.)
- **REQ-LIMS-R15** EL SISTEMA DEBE usar los datos del equipo que se eligió en la sesión, no valores fijos. (Verificable.) [Corrige E-02 y E-04 del análisis.]
- **REQ-LIMS-R16** SOLO quien tiene `equipos.editar` PUEDE cargar certificados, y el cambio queda en la bitácora. (Verificable.)

## Criterios no verificables en esta fase
- Ninguno. Los valores de los certificados reales de PRC-002, VER-002, VER-003 y los TMG se cargarán cuando lleguen (F-05). Para las pruebas se usan los datos del libro 5160.

## Trazabilidad
| Requisito | HU | Decisión | Prueba |
|---|---|---|---|
| R01-R05 | HU-50 | DP-27 A | `proyectos/test_fase_a.py` · `EdadTests` (implementado: edad.py, hora_moldeo, hora_ensayo, edad_horas). R01 en el formulario de datos de la probeta. |
| R06-R10 | HU-51 | DP-21 A | `proyectos/test_fase_a.py` · `CorreccionAmbienteTests`, `CertificadoVigenteTests` (implementado: certificados.py, SesionEnsayo.corregir_ambiente, bloqueo R10 al abrir sesión, FOR-039 con corregidos). R06 (guardar puntos) depende de la interfaz de certificados. |
| R11-R16 | HU-52 | — | Modelo `CertificadoCalibracion` y `vigente_a` implementados. Falta la interfaz para cargar certificados de prensa y vernier (R11, R12, R13, R16), pendiente. |
