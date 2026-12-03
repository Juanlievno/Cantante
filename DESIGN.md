# Cantante 0.4.8 — DESIGN.md (propuesta visual)

## 1. Modo de diseño

**Operate.** El visitante (operador de escenario) completa tareas: conectar voz, asignar bocas, configurar audio/MIDI, gestionar estados, ejecutar SHOW. Scanability, consistencia y affordances nativas outran expression. La marca vive en detalles precisos: color morado de Cantante, símbolo CANTANTE, personaje Synthia.

## 2. Paleta de color (tokens)

Los tres morados de Cantante son inamovibles (AGENTS.md):

| Token | Valor | Uso |
|-------|-------|-----|
| `--color-purple-light` | `#C6A0E2` | Títulos, acentos activos, botones primarios, símbolos |
| `--color-purple-mid` | `#9861C4` | Botones primarios hover, estados seleccionados, barras de progreso |
| `--color-purple-dark` | `#5D387C` | Pestañas activas, bordes de foco, elementos presionados |
| `--color-bg-surface` | `#0B0D11` | Fondo principal (casi negro) |
| `--color-bg-panel` | `#14181E` | Paneles, tarjetas, modales |
| `--color-bg-input` | `#1C222A` | Inputs, selects, áreas de texto |
| `--color-text-primary` | `#F3F4F7` | Texto principal |
| `--color-text-secondary` | `#C9CBD2` | Etiquetas, subtítulos, texto auxiliar |
| `--color-text-muted` | `#9B9FAB` | Placeholder, texto deshabilitado, secundario |
| `--color-border` | `#383D49` | Bordes de paneles, inputs inactivos |
| `--color-border-focus` | `--color-purple-light` | Bordes de foco, inputs activos |
| `--color-error` | `#E74C3C` | Botones de eliminación, estados de error |
| `--color-success` | `#2ECC71` | Estados conectados, dispositivos disponibles |
| `--color-warning` | `#F1C40F` | Cambios sin aplicar, advertencias |

## 3. Tipografía

| Token | Familia | Tamaño | Peso | Uso |
|-------|---------|--------|------|-----|
| `--font-heading` | Segoe UI | 27px | 700 | Títulos de página (CANTANTE, Synthia, Biblioteca, Estados, etc.) |
| `--font-title` | Segoe UI | 18px | 600 | Subtítulos de sección (Vista del escenario, Conversación, SHOW) |
| `--font-label` | Segoe UI | 13px | 600 | Etiquetas de formulario, nombres de pestañas |
| `--font-body` | Segoe UI | 14px | 400 | Texto principal, descripciones, placeholders |
| `--font-small` | Segoe UI | 12px | 400 | Tooltips, pie de página, texto secundario |
| `--font-mono` | Consolas | 12px | 400 | Claves API, diagnósticos, logs |

## 4. Espaciado y layout

Escala base: 4px (0.25rem). Múltiplos permitidos: 4, 8, 12, 16, 20, 24, 32, 40, 48.

| Token | Valor | Uso |
|-------|-------|-----|
| `--space-xs` | 4px | Padding interno de botones pequeños, gaps entre iconos |
| `--space-sm` | 8px | Margen entre elementos relacionados |
| `--space-md` | 16px | Padding de paneles, margen entre secciones |
| `--space-lg` | 24px | Separación entre bloques principales |
| `--space-xl` | 32px | Margen exterior de la ventana, separación de columnas |

Layout de ventana principal:
- Sidebar izquierdo: 240px fijo
- Área central: flexible, personaje centrado + contenido
- Panel derecho: 360-420px flexible, contenido contextual
- Header: 60px fijo
- Footer (barra de estado): 48px fijo

## 5. Componentes base

### Botón primario (morado)
- Fondo: `--color-purple-light`
- Texto: `#101216`
- Border: `--color-purple-light`
- Border-radius: 8px
- Padding: 10px 20px
- Hover: fondo `--color-purple-mid`
- Pressed/Active: fondo `--color-purple-dark`, texto `#F3F4F7`
- Disabled: fondo `#1C1F26`, texto `#9B9FAB`, border `#383D49`

### Botón secundario (outline)
- Fondo: transparente
- Border: 1px `--color-border`
- Texto: `--color-text-primary`
- Hover: border `--color-purple-light`, texto `--color-purple-light`

### Input / Select
- Fondo: `--color-bg-input`
- Border: 1px `--color-border`
- Border-radius: 6px
- Padding: 8px 12px
- Texto: `--color-text-primary`
- Focus: border `--color-purple-light`, outline none

### Tarjeta (card)
- Fondo: `--color-bg-panel`
- Border: 1px `--color-border`
- Border-radius: 12px
- Padding: 16px

### Pestaña activa
- Fondo: `--color-purple-dark`
- Texto: `#F3F4F7`
- Pestaña inactiva: fondo `--color-bg-panel`, texto `--color-text-secondary`

### Scrollbar
- Ancho: 12px
- Fondo: `--color-bg-surface`
- Handle: `--color-border`, hover `--color-purple-mid`

## 6. Estados de interacción

| Estado | Visual |
|--------|--------|
| Hover | Subtle lift o cambio de fondo 10% más claro |
| Focus | Anillo 2px `--color-purple-light` |
| Disabled | Opacidad 50%, cursor not-allowed |
| Loading | Spinner morado centrado, contenido opaco 40% |
| Error | Border rojo `--color-error`, icono de alerta |
| Success | Border verde `--color-success`, check icono |

## 7. Estructura de la ventana (8 pantallas)

Todas comparten:
- **Header:** Logo CANTANTE (izquierda), selector de perfil (centro-izquierda), VOLTA + botones Escenario / Preparación (derecha)
- **Sidebar:** Actuación, Biblioteca, Estados, Audio, MIDI y teclas, Voz e IA, Perfiles y pantalla, Diagnóstico
- **Área central:** Según pantalla activa
- **Panel derecho:** Controles contextuales (Conversación / SHOW / Estado aplicado / etc.)
- **Footer:** Entrada / Salida / MIDI + Ver diagnóstico

## 8. Restricciones (no romper)

- Todos los `objectName` de Qt se conservan para que señales y `connect()` sigan funcionando.
- Motores (audio, MIDI, streaming, face, LLM, TTS, STT) sin cambios.
- Tests existentes deben seguir pasando (255 tests).
- Configuración JSON existente sin cambios de estructura.
- Archivos de motor intactos (`engine_sources_unchanged: true` de ui-048-integrity.json).

## 9. Siguiente paso (Slice 2)

Aplicar tokens a `presentation.py` (STYLE QSS) manteniendo todos los `objectName` y conexiones existentes.
