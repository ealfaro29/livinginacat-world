# Continuar con Alfonsito y Entity · Continue working on Alfonsito and Entity

[Español](#español) · [English](#english)

## Español

Abrí **Living in a Cat World** en Codex. Este repositorio reúne el prototipo V1 **Alfonsito**, el diseño de una segunda máquina V2, el sitio público y el código de **Entity by Sentient** que corre en la Raspberry. El servicio y el ejecutable se llaman Entity y usan un único perfil privado para la calibración, la cola y OpenAI. El punto de partida de upstream es `4e10ddf48774f408904a6a23715c24528d719eb5`. Para desarrollar continuá sobre la versión de este repositorio. [Instrucciones del proyecto](../AGENTS.md) · [Código de Entity](../software/entity/) · [Atribuciones](ATTRIBUTION.md)

### Prompt para un chat nuevo

> Continuemos con Alfonsito y Entity by Sentient en el repositorio ealfaro29/livinginacat-world. Leé AGENTS.md y docs/CONTINUITY.md. Usá el MCP alfonsito y llamá primero a alfonsito_estado. Decime si la máquina está lista, qué tarea está ejecutando y qué hay en la cola. Esperá mi instrucción antes de enviar una tarea o mover el carro. Respondeme en español y mantené la interfaz y la documentación en español e inglés.

### Dónde trabajar

| Si querés… | Abrí… |
| --- | --- |
| Configurar la clave de OpenAI y las decisiones visuales | [OpenAI en Entity](../software/entity/guides/openai.md#español) |
| Volver a Inicio o medir dos gestos seguidos entre Inicio y Fotos | [Recorridos con el brazo](../software/entity/guides/inicio.md#español) |
| Mandar instrucciones, programarlas o cambiar su prioridad | [Tareas y cola](https://entity.livinginacat.world/tareas?lang=es) · [Guía del operador](ENTITY.md#español) · [Adaptador MCP y configuración en otra computadora](../software/entity/remote/mcp/README.md#español) |
| Pasar una imagen o un video al iPhone | [Enviar a Fotos](https://entity.livinginacat.world/medios?lang=es) · [Guía de medios y atajo](../software/entity/guides/medios.md#español) |
| Abrir una URL en Safari desde el tablero de acciones del iPhone | [Acciones](https://entity.livinginacat.world/iphone/acciones?lang=es) · [Instalar Entity Safari](https://entity.livinginacat.world/atajos?lang=es#entity-safari) |
| Ubicar los diez íconos de Inicio y las cuatro apps del Dock | [Íconos y funciones](../software/entity/remote/shortcuts/README.md#pantalla-de-inicio) |
| Abrir un perfil por usuario desde el ícono rosado ProfileGram en Inicio | [Configurar el ícono y ver ejemplos](../software/entity/remote/shortcuts/README.md#entity-instagram) · [Instalar Entity Instagram](https://entity.livinginacat.world/atajos?lang=es#entity-instagram) |
| Abrir «Nueva publicación» en Instagram | [Cómo abrir Nueva publicación](https://entity.livinginacat.world/atajos?lang=es#entity-instagram-post) |
| Publicar una imagen en Instagram, limpiar Fotos y volver a Inicio | [Flujo y atajo de limpieza](../software/entity/remote/shortcuts/README.md#publicar-una-imagen-en-instagram-y-limpiar-fotos) |
| Buscar en Instagram, YouTube o X con el portapapeles | [Atajos e instrucciones](../software/entity/remote/shortcuts/README.md#buscar-desde-el-portapapeles) |
| Cambiar el comportamiento de Entity o del portal | [Mapa de código, pruebas y despliegue](../software/entity/guides/operaciones.md#español) · [Pi y túnel](../software/entity/remote/pi/) · [Worker y autenticación](../software/entity/remote/edge/) · [Interfaz web](../software/entity/remote/pages/site/ui/) |
| Calibrar o revisar un toque | [Teléfono y calibración](../software/entity/guides/telefono.md) · [Controles de cámara](https://entity.livinginacat.world/camara?lang=es) · [Recorrido](../software/entity/src/entity/entity/travel.py) · [Juego Pulso](../software/entity/guides/pulso.md) |
| Cambiar la pantalla física de 320 × 240 | [Firmware, parche Makerbase, compilación y recuperación](../software/entity/firmware/entity-panel/) · [Pantallas y uso](../software/entity/guides/pantalla.md) |
| Revisar piezas de Alfonsito | [CAD original V1](../hardware/ft412/) · [Cuna revisada](../hardware/ft412-cradle-rev01/) · [Acoplador revisado](../hardware/ft412-coupler-rev01/) · [Placas Bambu y accesorios](../hardware/ft412-accessories/) · [Guía ilustrada](ASSEMBLY-ES.md) |
| Continuar con la V2 impresa | [Diseños CAD, fuentes y primeras placas](../hardware/ft412-v2/) · [Compras y alimentación](../data/v2-catalog.json) · [Visor](https://livinginacat.world/es/v2/#viewer) |
| Modificar y publicar el sitio | [Desarrollo y publicación](../README.md#development) · [Plantillas](../scripts/presentation.mjs) · [Guías](../scripts/guides.mjs) |

### Qué quedó comprobado

El 27 de noviembre se registraron en el perfil privado de la Raspberry los diez íconos de la cuadrícula y las cuatro apps del Dock de la única pantalla de Inicio. La cámara permitió medir AssistiveTouch en el espacio libre del borde derecho entre Clean y Alfonsito. El perfil conserva su posición y su zona de toque. Cuatro fotos de la cámara confirmaron el mapa de Inicio. Para abrir un perfil, el brazo toca **Clipboard** y luego **ProfileGram** en esa pantalla. [Mapa de Inicio](../software/entity/remote/shortcuts/README.md#pantalla-de-inicio)

El 27 de noviembre, con el iPhone en 390 × 844 puntos, la cámara reconoció los 15 blancos y el teléfono confirmó los cinco toques de precisión. El desvío máximo entre la orden y el toque fue de 0,46 mm. La tarea 129 abrió Clipboard y ProfileGram, y se detuvo en el campo de usuario. En la continuación manual 130, el brazo pegó el usuario, abrió el perfil, marcó el post más reciente con un doble toque y volvió a Inicio. Dos capturas mostraron el corazón rojo. Las cuatro esquinas exteriores quedaron desactivadas después de un sobrepaso. Hay que volver a medirlas antes de usar el arranque automático desde el tope trasero izquierdo.

La tarea 131 interpretó «busca @usuario en Instagram y síguelo» como una búsqueda general y abrió SearchGram. En la continuación 132, el brazo comprobó Inicio, tocó Clipboard y ProfileGram, mantuvo presionado el campo, pegó el usuario y tocó **Done**. La lectura automática del perfil omitió el cero de «0 publicaciones». Tras verificar visualmente el usuario, se completó el seguimiento con un toque supervisado. La cámara confirmó **Following** en el botón principal y el regreso a Inicio.

El 27 de noviembre, con la corrección activa en la Raspberry, la referencia pasó los cinco puntos con un desvío máximo de 0,33 mm entre la orden y el toque. En la tarea 139, la cola normal ejecutó «busca @usuario en Instagram y síguelo» en 76 segundos. El brazo tocó Clipboard y ProfileGram, pegó el usuario y tocó **Done**. Entity leyó **Following** en el perfil solicitado, conservó el seguimiento existente y verificó el regreso a Inicio. Las pruebas previas identificaron dos casos que ahora reconoce: el cambio de color de los íconos después de estacionar el carro y un perfil vacío de Instagram con fondo oscuro.

En la tarea 139 transcurrieron 8,58 s hasta abrir ProfileGram, 50,51 s desde ahí hasta aceptar el usuario y 16,79 s para cerrar en Inicio. La ruta memorizada comienza con una foto de Inicio y espera el recibo de Clipboard para esta tarea. Encadena los cinco contactos con la punta levantada entre controles y deja el estacionamiento y la lectura del perfil para después de **Done**. La lectura final verifica el usuario y, cuando corresponde, el estado de seguimiento. El cierre reutiliza la imagen del perfil verificado para regresar a Inicio. [Guía de atajos](../software/entity/remote/shortcuts/README.md#pantalla-de-inicio)

La tarea 141 repitió la 139 con el brazo y las coordenadas guardadas. Desde que Entity tomó la tarea, tardó 16,38 s en verificar el perfil y el estado **Following**, y otros 5,76 s en volver a Inicio y cerrar la tarea. El total bajó de 75,88 a 22,14 s en esta prueba. El brazo ejecutó los cinco contactos sin estacionarse ni consultar la cámara entre ellos. Antes de la medición se verificaron por separado los cinco puntos de referencia, con un desvío máximo de 0,45 mm.

La tarea 142 abrió el perfil con Clipboard y ProfileGram en 18,485 s. Seleccionar y leer el primer carrusel sin fijar llevó 22,736 s. Tres intentos sobre el corazón y sus comprobaciones llevaron 58,115 s. La decisión de cerrar, el regreso a Inicio y su confirmación llevaron otros 27,394 s. El total fue de 126,730 s. En la continuación 143, el registro del primer doble toque mostró 705 ms entre las dos órdenes de contacto. El corazón siguió vacío y el brazo volvió a Inicio.

En la tarea 144 se activó la corrección de perspectiva con los 15 puntos de cámara del mismo iPhone. Los cinco blancos de referencia pasaron con un desvío máximo de 0,54 mm. En una prueba aparte, el iPhone registró dos contactos en el centro, ambos a 0,25 mm del blanco. Los reportes de inicio de contacto llegaron a la Raspberry separados por 662 ms. Un toque en la posición del corazón quedó a 1,51 mm del blanco, con 1,49 mm de desplazamiento horizontal hacia la izquierda. [Cámara y calibración](../software/entity/guides/telefono.md)

La tarea 145 abrió el perfil en 18,46 s. La caja propuesta para abrir el carrusel cruzó dos filas de la cuadrícula. La ejecución se detuvo al aparecer la segunda fila y antes de dar un like. En la continuación supervisada 146, abrir y verificar el carrusel correcto desde la cuadrícula llevó 13,86 s. El doble toque y las dos comprobaciones del corazón llevaron 14,97 s. El corazón seguía vacío. Volver a Inicio y cerrar la tarea llevó 16,60 s.

La tarea web 152 pidió abrir un usuario y seguirlo sin mencionar Instagram. Entity buscó los controles con la cámara en cada paso. La corrección activada el 27 de noviembre reconoce esa instrucción y los pedidos de like al último post con un `@usuario`. Al reproducir el texto de las tareas 147, 148, 150 y 152 en el software instalado, las cuatro eligieron ProfileGram. La comprobación física 154 verificó cinco blancos y devolvió el iPhone a Inicio. [Ejemplos para Tareas](../software/entity/remote/shortcuts/README.md#buscar-desde-el-portapapeles)

La tarea 155 abrió el perfil correcto, pero la advertencia de poca luz impidió confirmarlo. En la repetición física 157, OpenAI Decisions comprobó el encabezado en 0,55 s. El brazo tocó **Seguir** una vez, comprobó **Following** y guardó la coordenada. La tarea terminó en Inicio en 51,2 s. [Verificación del perfil](../software/entity/guides/openai.md#español)

El 28 de noviembre se trasladó el conjunto de Alfonsito. Después de recuperar el servicio y reconectar la C922, el operador centró la punta levantada sobre el círculo naranja. Entity registró 18 toques, recalculó la perspectiva con 15 puntos y verificó cinco blancos. El mayor error del toque medido por el iPhone fue de aproximadamente 0,59 mm. Alfonsito volvió a Inicio y la cola quedó habilitada.

El 28 de noviembre, la tarea 161 abrió el perfil correcto con Clipboard y ProfileGram. El tono azulado de la cámara impidió reconocer **Following**. En la continuación supervisada 162, el brazo eligió **Unfollow**, la cámara confirmó **Follow** en el mismo perfil y el iPhone volvió a Inicio. Entity compara el fondo del control con el de **Message** en la misma imagen para compensar el tono de la cámara. Si el OCR lee «Onfollow», comprueba que la hoja pertenezca al usuario solicitado y verifica el rótulo con OpenAI Decisions antes de tocar.

La tarea 163, «Follow evolving.ai on instagram», eligió cada toque por separado porque la orden de seguir exigía que el usuario empezara con `@`. Dos fotos del perfil confirmaron **Following** después del toque. Entity acepta el usuario sin `@` cuando la orden menciona Instagram y usa Clipboard y ProfileGram para abrirlo. OpenAI Decisions comprueba por separado el usuario exacto en el encabezado y la pantalla de perfil. La comprobación de Inicio admite cambios de tono que coincidan entre varios íconos y sigue detectando si Clipboard y SS Upload intercambiaron lugares.

El 27 de noviembre de 2026, el operador confirmó en el iPhone de Alfonsito que mantener presionada la app Instagram en el Dock y elegir **Nueva publicación** abre el selector. Los enlaces del atajo anterior y de la prueba abrieron el perfil o el feed. [Acceso desde Inicio](https://entity.livinginacat.world/atajos?lang=es#entity-instagram-post)

La tarea **Nuevo post** aprende las posiciones del ícono del Dock y de la opción del menú al abrir el selector por primera vez desde Inicio y verificarlo. A partir de ahí, comprueba Inicio, ejecuta los dos gestos de memoria con la calibración vigente y verifica que el selector quede abierto. La primera ejecución física queda pendiente del próximo arranque. [Guía de tareas de Instagram](../software/entity/remote/shortcuts/README.md#nueva-publicación-en-instagram)

En la tarea 120, el brazo abrió el perfil con Clipboard e Instagram, dio un doble toque sobre el carrusel y volvió a Inicio. Varias capturas consecutivas mostraron el corazón rojo en el mismo post. Entity ahora corrige la perspectiva de la cámara al calcular las coordenadas de toque. Para fijar la cámara al travesaño V1, usá el [soporte de una pieza para el clip de la C922](../hardware/ft412-accessories/marco-camara/FT412_Soporte_C922_Encaje_REV02/).

Con la distribución anterior, el 26 de noviembre de 2026 la tarea 118 salió de la primera página de Inicio, tocó Clipboard e Instagram en sus posiciones guardadas de la segunda página y pegó el usuario. El brazo abrió el perfil a los 74 segundos y confirmó Inicio a los 103 segundos. Para reproducirlo, el atajo Clipboard debe convertir la descarga a texto y copiar ese texto. [Configurar Clipboard](../software/entity/remote/shortcuts/README.md#configurar-clipboard)

El 24 de noviembre de 2026, desde la web autenticada de producción se programaron dos tareas, se cambió su orden, se volvió a abrir la página y se retiraron ambas. La MKS y el portal leyeron la misma cola. Una tarea de texto enviada desde la web devolvió **72** para 8 × 9. El adaptador MCP también leyó el estado real, envió una tarea repetida con la misma clave conservando su ID, cambió prioridades y retiró las tareas de verificación. Estas pruebas se hicieron con el carro quieto. Consultá el estado actual en cada sesión. [Panel](https://entity.livinginacat.world/?lang=es)

Un cambio de posición de la cámara o del iPhone requiere revisar la calibración. En precisión se miden por separado los blancos reconocidos por la cámara y los toques que recibe el teléfono. Conservá el origen establecido y las cuatro esquinas de estacionamiento de cada máquina. Calibración, credenciales, base de datos de tareas y capturas reales se guardan en la instalación privada. Un clon nuevo dispone de código, ejemplos de servicios y herramientas de configuración. [Guía de operación y despliegue](../software/entity/guides/operaciones.md#español)

La **V2** tiene un [proyecto de Bambu Studio con las 17 piezas en nueve placas](../hardware/ft412-v2/Fabricacion/02-Proyecto-completo-R01/) y un STEP de referencia. El diseño fija 100 mm entre el vidrio y el lente por la medida física de Alfonsito. Quedan por verificar el montaje real, la tensión de las correas, los cables, la temperatura y la libertad de los patines con las piezas impresas.

## English

Open **Living in a Cat World** in Codex. This repository contains the working Alfonsito V1, a separate V2 console design, the public website, and Entity by Sentient for the Raspberry Pi. Entity runs as a single service and CLI with one private profile for calibration, the queue and OpenAI. The original code is credited to PhysiClaw at commit `4e10ddf48774f408904a6a23715c24528d719eb5`. Continue development here. [Project instructions](../AGENTS.md) · [Entity source](../software/entity/)

### Prompt for a new chat

> Continue work on Alfonsito and Entity by Sentient in ealfaro29/livinginacat-world. Read AGENTS.md and docs/CONTINUITY.md. Use the alfonsito MCP server and call alfonsito_estado first. Tell me whether the machine is ready, what is running and which tasks are waiting. Wait for my instruction before submitting a task or moving the carriage. Reply in English and keep the interface and documentation in English and Spanish.

### Project map

| Work area | Entry points |
| --- | --- |
| Managing the OpenAI key and visual decisions | [OpenAI in Entity](../software/entity/guides/openai.md#english) |
| Returning to Home or timing two consecutive gestures between Home and Photos | [Arm operations](../software/entity/guides/inicio.md#english) |
| Sending and scheduling work | [Tasks and queue](https://entity.livinginacat.world/tareas?lang=en) · [Operator guide](ENTITY.md#english) · [Codex MCP adapter and setup](../software/entity/remote/mcp/README.md#english) |
| Sending images and videos to iPhone | [Send to Photos](https://entity.livinginacat.world/medios?lang=en) · [Media and shortcut guide](../software/entity/guides/medios.md#english) |
| Opening a URL in Safari from the iPhone action board | [Actions](https://entity.livinginacat.world/iphone/acciones?lang=en) · [Install Entity Safari](https://entity.livinginacat.world/atajos?lang=en#entity-safari) |
| Finding the ten Home Screen icons and four Dock apps | [Icon labels and functions](../software/entity/remote/shortcuts/README.md#home-screen) |
| Opening a profile by username using the pink ProfileGram icon on Home | [Set up the icon and see examples](../software/entity/remote/shortcuts/README.md#entity-instagram-1) · [Install Entity Instagram](https://entity.livinginacat.world/atajos?lang=en#entity-instagram) |
| Opening the New post screen in Instagram | [How to open New post](https://entity.livinginacat.world/atajos?lang=en#entity-instagram-post) |
| Post an Instagram image, clear Photos and return to Home | [Workflow and cleanup shortcut](../software/entity/remote/shortcuts/README.md#post-an-instagram-image-and-clear-photos) |
| Searching Instagram, YouTube, or X from the clipboard | [Shortcuts and instructions](../software/entity/remote/shortcuts/README.md#search-from-the-clipboard) |
| Pi, web gateway and task execution | [Service map, verification and deployment](../software/entity/guides/operaciones.md#english) · [Cloud edge](../software/entity/remote/edge/) · [Web interface](../software/entity/remote/pages/site/ui/) |
| Phone, vision and physical controls | [Phone setup](../software/entity/guides/telefono.md#english) · [Camera settings](https://entity.livinginacat.world/camara?lang=en) · [Pulse](../software/entity/guides/pulso.md#english) · [Touchscreen firmware and recovery](../software/entity/firmware/entity-panel/) |
| Mechanical source | [V1 release](../hardware/ft412/) · [Alfonsito accessories and print plates](../hardware/ft412-accessories/) · [V2 editable models and print preparation](../hardware/ft412-v2/) |
| Website | [Templates](../scripts/presentation.mjs) · [Guide renderer](../scripts/guides.mjs) · [Build and publish](../README.md#development) |

On November 27, the ten grid icons and four Dock apps on the single Home Screen were enrolled in the Raspberry Pi’s private profile. Camera images located AssistiveTouch in the open space at the right edge between Clean and Alfonsito. The profile stores its position and touch area. Four camera images confirmed the Home map. To open a profile, the arm taps **Clipboard** and then **ProfileGram** on that screen. [Home layout](../software/entity/remote/shortcuts/README.md#home-screen)

On November 27, with the iPhone at 390 × 844 points, the camera detected all 15 targets and the phone confirmed all five accuracy taps. The largest difference between a commanded and registered tap was 0.46 mm. Task 129 opened Clipboard and ProfileGram and stopped at the username field. In manual continuation 130, the arm pasted the handle, opened the profile, double-tapped the newest post and returned to Home. Two photos showed the filled red heart. The four outer parking corners were disabled after the carriage overran its travel. Remeasure them before using automatic startup from the rear-left stop.

Task 131 interpreted “look up @username on Instagram and follow them” as a general search and opened SearchGram. In continuation 132, the arm verified Home, tapped Clipboard and ProfileGram, held the field, pasted the username and tapped **Done**. Automatic profile recognition missed the zero in “0 posts”. After visual confirmation of the username, the arm tapped the primary follow button under supervision. The camera confirmed **Following** on that button and the return to Home.

On November 27, with the fix running on the Raspberry Pi, all five reference points passed. The largest difference between the commanded and registered touch was 0.33 mm. Task 139 ran “look up @username on Instagram and follow them” through the normal queue in 76 seconds. The arm tapped Clipboard and ProfileGram, pasted the handle and tapped **Done**. Entity read **Following** on the requested profile, preserved the existing follow and verified the return to Home. Earlier runs revealed two cases the fix now recognizes: a shift in icon color after parking and an empty Instagram profile in dark mode.

Task 139 took 8.58 s to open ProfileGram, 50.51 s from that point to submitting the username, and 16.79 s to finish at Home. The saved route starts with a Home photo and waits for this task’s Clipboard receipt. It runs all five contacts with the stylus raised between controls, then parks and reads the profile after **Done**. The final observation verifies the handle and, when requested, the follow state. The closing step reuses the verified profile image to return to Home. [Shortcut guide](../software/entity/remote/shortcuts/README.md#home-screen)

Task 141 repeated task 139 with the physical arm and saved coordinates. From the moment Entity claimed the task, it took 16.38 s to verify the profile and its **Following** state, then 5.76 s to return to Home and finish. Total time fell from 75.88 to 22.14 s in this run. The arm made all five contacts without parking or checking the camera between them. A separate check before the timed run verified all five reference points, with a maximum deviation of 0.45 mm.

Task 142 opened the profile with Clipboard and ProfileGram in 18.485 s. Selecting and reading the first unpinned carousel took 22.736 s. Three attempts on the heart and their visual checks took 58.115 s. The decision to finish, the Home gesture and confirmation took another 27.394 s, for a total of 126.730 s. In supervised continuation 143, the first double tap had 705 ms between contact commands. The heart remained empty and the arm returned to Home.

Task 144 activated perspective correction using the 15 camera targets measured on the same iPhone. All five reference targets passed, with a maximum deviation of 0.54 mm. In a separate test, the iPhone recorded two contacts at the center, both 0.25 mm from the target. The touch-start reports reached the Raspberry Pi 662 ms apart. A tap at the heart position landed 1.51 mm from its target, with a horizontal displacement of 1.49 mm to the left. [Camera and calibration](../software/entity/guides/telefono.md)

Task 145 opened the profile in 18.46 s. The model proposed a box that crossed two grid rows. The run stopped when the second-row post appeared, before reacting to it. In supervised continuation 146, opening and checking the correct carousel from the grid took 13.86 s. The double tap and two checks of the heart took 14.97 s. The heart remained empty. Returning to Home and closing the task took 16.60 s.

Web task 152 asked Entity to open a handle and follow the page without naming Instagram. Entity located the controls with the camera at each step. The November 27 update recognizes this instruction and requests to like the latest post from an `@account`. Replaying the text of tasks 147, 148, 150 and 152 against the installed software selected ProfileGram in all four cases. Physical reference check 154 verified five targets and returned the iPhone to Home. [Examples for Tasks](../software/entity/remote/shortcuts/README.md#search-from-the-clipboard)

Task 155 reached the correct profile, but a low-light warning prevented confirmation. In physical retry 157, OpenAI Decisions checked the header in 0.55 s. The arm tapped **Follow** once, confirmed **Following**, and saved the coordinate. It finished on Home in 51.2 s. [Profile verification](../software/entity/guides/openai.md#english)

The assembled Alfonsito rig was moved on November 28. After the service and C922 reconnected, the operator centered the raised stylus over the orange circle. Entity recorded 18 taps, refit the camera perspective from 15 points, and verified five targets. The largest touch error measured by the iPhone was approximately 0.59 mm. Alfonsito returned to Home and the queue was enabled.

On November 28, task 161 opened the correct profile with Clipboard and ProfileGram. A blue cast in the camera image prevented recognition of **Following**. In supervised continuation 162, the arm selected **Unfollow**, the camera confirmed **Follow** on the same profile, and the iPhone returned to Home. Entity compares the control background with **Message** in the same image to account for the camera’s color cast. If OCR reads “Onfollow,” Entity checks the sheet against the requested username and verifies the label with OpenAI Decisions before tapping.

Task 163, “Follow evolving.ai on instagram,” chose one touch at a time because the follow command required a username starting with `@`. Two photos of the profile confirmed **Following** after the touch. Entity accepts the username without `@` when the command names Instagram, and uses Clipboard and ProfileGram to open it. OpenAI Decisions checks the exact username in the header and the profile screen separately. Home verification accepts consistent color shifts across several icons and still detects when Clipboard and SS Upload trade places.

On November 27, 2026, the operator confirmed that holding the Instagram app icon in the Dock on Alfonsito’s iPhone and choosing **New post** opens the post picker. The previous shortcut and the test link opened the profile or feed. [Home Screen shortcut](https://entity.livinginacat.world/atajos?lang=en#entity-instagram-post)

The **New post** task learns the positions of the Dock icon and the menu item the first time it opens and verifies the picker from Home. On subsequent runs it checks Home, performs both gestures from memory using the current calibration, and verifies that the picker stays open. The first physical run is pending the next startup. [Instagram task guide](../software/entity/remote/shortcuts/README.md#new-post-on-instagram)

With the previous layout, task 118 on November 26, 2026 started on the first Home Screen page, tapped Clipboard and Instagram at their saved positions on the second page, and pasted the username. The arm opened the profile at 74 seconds and confirmed Home at 103 seconds. To reproduce the run, the Clipboard shortcut must convert the download to text and copy that text. [Set up Clipboard](../software/entity/remote/shortcuts/README.md#set-up-clipboard)

In task 120, the arm opened the profile using Clipboard and Instagram, double-tapped the carousel, and returned to Home. Successive photos showed the filled red heart on the same post. Entity now corrects camera perspective when calculating touch coordinates. To fit the camera to the V1 crossbar, use the [one-piece mount for the C922’s clip](../hardware/ft412-accessories/marco-camara/FT412_Soporte_C922_Encaje_REV02/).

On November 24, 2026 the production operator portal successfully added, scheduled, reordered and removed tasks. The MKS read the same order. A real, text-only agent task returned **72** for 8 × 9. The registered MCP adapter also read the live state, submitted a task twice with the same ID, reordered and removed its future test tasks. The carriage stayed still. Request live state at the start of a session. After moving the phone or camera, check calibration. The phone touch count and camera target count measure different things. Calibration, the task database, credentials and phone captures belong to the private installation. [Dashboard](https://entity.livinginacat.world/?lang=en)

The [complete V2 Bambu Studio project](../hardware/ft412-v2/Fabricacion/02-Proyecto-completo-R01/) contains 17 printable parts across nine plates, alongside the reference assembly STEP. The 100 mm glass-to-lens height comes from a V1 measurement. Physical V2 fit, belt tension, cable clearance, temperature and full carriage travel still need to be tested on a printed machine.

## Verificación local / Local verification

Sitio público desde la raíz. Public site from the repository root.

```sh
npm ci
npm test
npm run build
npm run check
```

Software desde una copia limpia. Software from a clean checkout.

```sh
cd software/entity
uv sync --locked --group dev
uv run --locked pytest -q tests/entity tests/core/server
node --test remote/edge/*.test.mjs remote/pages/*.test.mjs
```

El firmware se compila por separado con la revisión Makerbase documentada. La guía del MCP explica el transporte HTTPS que usa Codex para llegar al operador. The firmware builds separately against the documented Makerbase revision. The MCP guide explains how the adapter reaches the operator portal over HTTPS. [Firmware](../software/entity/firmware/entity-panel/README.md) · [MCP](../software/entity/remote/mcp/README.md)
