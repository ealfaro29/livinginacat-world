# Alfonsito MCP · Entity by Sentient

[Español](#español) · [English](#english)

## Español

El servidor `alfonsito` conecta Codex a la cola que se ve en el [panel web](https://entity.livinginacat.world/tareas?lang=es) y la MKS. Codex inicia el adaptador en tu computadora. El adaptador inicia sesión por HTTPS en el dominio fijo de Entity. Podés operar desde otra red. La Raspberry debe estar encendida y conectada a Internet.

### Habilitarlo en otra computadora

Necesitás Codex, `uv` y una copia del repositorio. Desde la raíz de Living in a Cat, guardá en privado el usuario y contraseña del panel y registrá la ruta absoluta del adaptador. En la Mac del proyecto el acceso y el registro ya están configurados.

```sh
uv run --script software/entity/remote/mcp/alfonsito.py --login
codex mcp add alfonsito -- "$(command -v uv)" run --script "$(pwd)/software/entity/remote/mcp/alfonsito.py"
codex mcp get alfonsito
```

Abrí un chat del proyecto y pedile que use `alfonsito_estado`. La contraseña se ingresa en la terminal y queda en `~/.config/entity/alfonsito-login.txt` con permisos de propietario. Para una instalación gestionada también podés proporcionar `ENTITY_OPERATOR_USER` y `ENTITY_OPERATOR_PASSWORD` al proceso del adaptador. [Configuración MCP de Codex](https://developers.openai.com/codex/mcp/)

| Herramienta | Qué hace |
| --- | --- |
| `alfonsito_estado` | Lee si el equipo está listo, la tarea activa, las pendientes y el último resultado. Consultarla deja el carro en su sitio. |
| `alfonsito_enviar` | Envía una instrucción para el próximo turno o para una fecha ISO con zona horaria. Conservá el mismo `solicitud_id` si reintentás. |
| `alfonsito_cargar_medio` | Sube un JPEG, PNG, MP4 o MOV local de hasta 90 MB a la bandeja. Reutilizá `solicitud_id` al reintentar la misma carga. |
| `alfonsito_medios` | Lee los envíos y si se confirmaron en Fotos. |
| `alfonsito_controlar_tarea` | Usa el `id` de la tarea actual y una `accion` explícita (`pausar`, `reanudar` o `detener`). Una pausa conserva el progreso. Detener cierra la tarea cuando termina el gesto en curso. |
| `alfonsito_mover` | Sube o baja una tarea pendiente un lugar usando su ID y el de la vecina que se ven en la cola. |
| `alfonsito_eliminar` | Retira una tarea pendiente por su ID. |

Para comenzar, pedí «Consultá el estado de Alfonsito y decime si está listo». Una tarea física se envía cuando el operador la pide. `ready` indica si la cola puede empezar a trabajar. Si es falso, `readiness.reason` indica qué falta en la conexión, la referencia, la calibración o la configuración. Una tarea aceptada tiene un identificador. El resultado aparece en `last` al terminar, hasta que concluye otra tarea.

Para controlar una tarea, leé `current.id` con `alfonsito_estado` y usá ese ID en cada reintento. `current.control` muestra `pausing` o `stopping` mientras se completa el gesto ya iniciado. La pausa se confirma con `paused`. Una detención se confirma con el mismo ID, `state=cancelled` y `result=@operator_stopped`.

Para publicar una imagen en Instagram, pasá el campo `media.id` devuelto por la carga como `medio_id` a `alfonsito_enviar`. Usá el mismo ID de solicitud al reintentar. El campo `publication_stage` distingue un intento de compartir de una publicación confirmada y de la limpieza.

El iPhone importa los medios al tocar **Guardar en Fotos**. Consultá cómo instalar el atajo en la [guía de medios](../../guides/medios.md#español).

## English

The `alfonsito` MCP server connects Codex to the operator queue used by the [web dashboard](https://entity.livinginacat.world/tareas?lang=en) and the physical MKS. Codex launches the adapter locally. The adapter authenticates over HTTPS on Entity’s fixed domain. The operator can be on another network. The Raspberry Pi needs power and internet access.

From the project root, use the three commands above to enter the operator login, register the adapter and inspect its configuration. The project Mac is already configured. Start a project chat and ask it to call `alfonsito_estado`. Credentials stay in `~/.config/entity/alfonsito-login.txt` with owner-only permissions. Managed setups can supply `ENTITY_OPERATOR_USER` and `ENTITY_OPERATOR_PASSWORD` to the adapter process. [Codex MCP configuration](https://developers.openai.com/codex/mcp/)

| Tool | Purpose |
| --- | --- |
| `alfonsito_estado` | Read readiness, the running task, waiting queue and last result without moving the stylus. |
| `alfonsito_enviar` | Submit one instruction for the next available turn or an ISO date with a time-zone offset. Reuse the same request ID on retries. |
| `alfonsito_cargar_medio` | Upload a local JPEG, PNG, MP4 or MOV up to 90 MB. Reuse the same request ID when retrying the upload. |
| `alfonsito_medios` | Read recent transfers and their Photos receipts. |
| `alfonsito_controlar_tarea` | Pass the current task’s `id` and one explicit `accion` (`pausar` to pause, `reanudar` to resume or `detener` to stop). Pausing preserves progress. Stopping closes the task once the current gesture finishes. |
| `alfonsito_mover` | Move a waiting task up or down one position using both adjacent IDs from the queue. |
| `alfonsito_eliminar` | Remove a waiting task by ID. |

Start with “Read Alfonsito’s status and tell me whether it is ready.” Physical work starts when the operator requests a task. `ready` tells you whether the queue can start work. When it is false, `readiness.reason` identifies the missing connection, reference, calibration or setup step. Acceptance returns a task ID. The last completed task and its outcome remain under `last` until another task finishes.

Read `current.id` with `alfonsito_estado` before controlling a task and keep that ID on retries. `current.control` shows `pausing` or `stopping` as an admitted gesture finishes. A paused task shows `paused`. A completed stop shows the same ID, `state=cancelled` and `result=@operator_stopped`.

For an Instagram image post, pass the uploaded `media.id` as `medio_id` to `alfonsito_enviar`. Reuse the same task request ID on retries. The `publication_stage` field distinguishes an attempt to share from a confirmed post and from cleanup.

The iPhone imports media when **Save to Photos** is tapped. See the [media guide](../../guides/medios.md#english) to install the shortcut.
