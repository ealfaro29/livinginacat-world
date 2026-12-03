# OpenAI en Entity / OpenAI in Entity

## Español

Creá una clave de proyecto en la plataforma API de OpenAI. La facturación de la API se administra por separado de la suscripción a ChatGPT. [Claves de proyecto](https://platform.openai.com/api-keys) · [Facturación de OpenAI](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform)

En una terminal de la Raspberry, con la cuenta que ejecuta Entity, corré el primer comando y pegá la clave cuando aparezca el campo oculto. El segundo muestra únicamente si Entity tiene una clave y de dónde la toma. Ambos comandos funcionan sin conexión.

```sh
entity models key openai
entity models keys
```

Para reemplazar la clave, repetí los mismos comandos. Las copias de configuración conservan los ajustes previos y dejan vacías las credenciales. Los comentarios quedan en el archivo activo. El próximo cliente de chat o de Decisions toma la clave guardada en el perfil activo sin reiniciar el servicio ni mover el brazo. Si el proceso recibió `OPENAI_API_KEY` en su entorno, esa variable tiene prioridad. El perfil predeterminado es `~/.local/share/entity/active-profile`. Para otra instalación podés elegir su directorio con `ENTITY_HOME`.

El modelo general predeterminado es `openai/gpt-5-mini` mediante la API Responses. Para consultar el modelo seleccionado, ejecutá `entity models`. En una orden de volver a Inicio, la cámara comprueba primero sus referencias locales. Ante una imagen incierta, la API Decisions usa `gpt-6-luna` para clasificar la pantalla. El ejecutor verifica el resultado y controla el siguiente gesto. La clave de la API se comparte entre ambos clientes. [Recorrido de Inicio](inicio.md#español) · [OpenAI Decisions](https://developers.openai.com/api/docs/guides/decisions)

Al abrir un perfil con ProfileGram, Entity consulta por defecto a OpenAI Decisions con la foto del iPhone. Compara el usuario solicitado con el encabezado del perfil, incluidos los puntos y guiones bajos. Una mención en la biografía o el texto de un enlace pueden pertenecer a otra cuenta. El brazo espera a que se confirme el perfil antes de tocar **Seguir**.

## English

Create a project key on the OpenAI API platform. API billing is managed separately from a ChatGPT subscription. [Project keys](https://platform.openai.com/api-keys) · [OpenAI billing](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform)

In a Raspberry Pi terminal, sign in as the user that runs Entity. Run the first command and paste the key at the hidden prompt. The second reports whether Entity has a key and where it comes from. Both commands work offline.

```sh
entity models key openai
entity models keys
```

To replace the key, repeat those commands. Configuration backups preserve the previous settings with credential values cleared. Comments stay in the active file. The next chat or Decisions client reads the saved key from the active profile without restarting the service or moving the arm. If the process received `OPENAI_API_KEY` in its environment, that variable takes precedence. The default profile is `~/.local/share/entity/active-profile`. For another installation, set `ENTITY_HOME` to its profile directory.

The default general model is `openai/gpt-5-mini` through the Responses API. Run `entity models` to inspect the selected model. On a return-to-Home request, the camera first checks its local references. When a frame is inconclusive, the Decisions API uses `gpt-6-luna` to classify the screen. The executor verifies the result and controls the next gesture. Both clients share the same API key. [Home operation](inicio.md#english) · [OpenAI Decisions](https://developers.openai.com/api/docs/guides/decisions)

When ProfileGram opens a profile, Entity sends the iPhone photo to OpenAI Decisions by default. It compares the requested username with the profile header, including periods and underscores. Bio mentions and website links can name a different account. The arm waits for confirmation of the open profile before tapping **Follow**.
