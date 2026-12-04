# Política de privacidad / Privacy Policy

## 🇪🇸 Español

Última actualización: 4 de diciembre de 2026.

Gnometeca es una aplicación de escritorio de uso personal. No tiene servidor ni cuenta propios, y su
autor no recibe ningún dato de quien la usa.

## Qué datos trata

- **Tu colección de cómics:** las rutas de las carpetas que eliges, los nombres de los archivos, las portadas
  (para calcular su huella visual y leer el código de barras) y los metadatos `ComicInfo.xml` que la aplicación
  escribe en tus archivos.
- **Tus ajustes:** carpetas, patrón de nombres, mensaje, modelos y personalidad del asistente de IA, carpeta de las copias de seguridad
  y, si la pones, tu clave de la API de ComicVine.
- **Registros de deshacer** de renombrados, metadatos y transferencias a GCstar.

## Dónde se guardan

Todo queda en tu equipo, en los directorios XDG de usuario:

- `~/.config/gnometeca/config.json`: ajustes, clave de ComicVine (en claro, protegido por permisos 600) y el ancho
  que das a los paneles.
- `~/.local/share/gnometeca/`: índices locales (colección, Grand Comics Database, Universo Marvel y
  Tebeosfera), los índices de tu Handbook y de tus libros del juego de rol, sus traducciones y correcciones (también
  las del inglés leído y los nombres de personaje en español), registros de deshacer y logotipos propios.
- `~/.cache/gnometeca/`: logotipos e iconos descargados, caché del panel web, miniaturas de las páginas de tus fichas
  y carpeta de trabajo del asistente.
- Las copias de seguridad, en la carpeta que tú eliges.
- Si venías del nombre anterior de la aplicación, la primera vez que arranca sus carpetas se mueven a estas: no se
  copia ni se envía nada.

## Con quién se comparte

Con nadie por parte de la aplicación. No incluye analítica, telemetría ni publicidad. La red solo se usa
cuando tú lo pides, y las peticiones salen de tu equipo hacia:

- **Grand Comics Database** (comics.org), **Universo Marvel**, **Tebeosfera** y **ComicVine**, para buscar y
  descargar fichas. A ComicVine se le envía tu clave de API y el texto de la búsqueda
  (en las fichas de personaje, solo cuando abres su pestaña «ComicVine» o buscas en ella: el nombre del personaje; las
  respuestas y las imágenes se guardan en tu equipo). A los demás, la consulta
  o la dirección de la ficha.
- **Wikipedia** en español (es.wikipedia.org), solo cuando pulsas el nombre de un personaje que no tiene ficha en
  Universo Marvel o pulsas su pestaña «Wikipedia»: se le envía ese nombre (o lo que escribas en «Buscar otro»; el
  artículo que elijas se recuerda en `wikipedia.json`), y se descargan el artículo y su imagen
  (esta, de los servidores de Wikimedia). Todo se guarda en tu equipo para no repetir las consultas.
- **Google Imágenes**, solo cuando pulsas «Google» donde se pone una imagen de una ficha de rol: se le envía el texto
  de la búsqueda (de entrada, el nombre del personaje y del poder u objeto; puedes cambiarlo), en una ventana con una
  sesión aparte que no guarda cookies ni historial en disco. La imagen que elijas se descarga del sitio que la aloja a
  tu caché y, si la usas, se copia con tus imágenes. Sin WebKit, la búsqueda se abre en tu navegador.
- Las webs de búsqueda y de compra que abres desde la aplicación, en el panel web integrado o en tu navegador.
  Esas webs tienen sus propias políticas; la aplicación bloquea en el panel la medición y la publicidad de
  Tebeosfera y de Universo Marvel, y consulta esas dos sin cookies. No guarda ninguna cookie en disco: la de
  acceso de comics.org vive solo en memoria.
- **«Preguntar en Claude» o «en ChatGPT» solo si lo pulsas.** La portada y el mensaje (los campos rellenos y los
  primeros candidatos, sin rutas; de «Mi colección» va el nombre del archivo) se copian al portapapeles. El mensaje se entrega
  además a la aplicación elegida en el enlace que la abre, antes de que lo envíes. Pegar y enviar lo haces tú.
- **Tu Official Handbook**, si lo añades, se lee y se enseña solo en tu equipo: el índice (nombres y números de
  página, con la ruta de tus archivos) se guarda en tu carpeta de datos. No se envía nada, salvo que pulses «Traducir»:
  entonces los datos de esa ficha que sigan en inglés (no sus páginas) van al traductor elegido, y la traducción se guarda en tu
  carpeta de datos.
- **Tus libros del juego de rol (PDF)**, si los añades, se leen y se enseñan solo en tu equipo: el índice (nombres y
  números de página, con la ruta de tus archivos) se guarda en tu carpeta de datos y no se envía nada, salvo que pulses «Traducir» en una ficha: entonces los datos y textos de ese personaje que sigan
  en inglés (no las páginas) van al traductor elegido. La traducción y tus correcciones se guardan en tu carpeta.
- **«Maquetar con el asistente»**, en una ficha de rol, del Handbook o de ComicVine y solo al pulsarlo, envía al modelo de tu asistente (OpenCode)
  los textos largos sin párrafos de esa ficha, tal como los estás viendo. Si aceptas el resultado, dónde se parte cada
  texto se guarda en `layouts.json`, en tu carpeta de datos (y en las copias de seguridad).
- **Lo leído de las fichas de tus libros** (Handbook y juego de rol) se guarda en tu carpeta de datos, en
  `records.db`, para no leerlas cada vez. No sale de tu equipo ni va en las copias de seguridad.
- **«Traducir lo que falta», en el taller de fichas,** envía al traductor elegido solo el texto en inglés que no
  tiene versión en español, por partes y solo cuando lo pulsas; nunca las páginas ni las imágenes.
- **«Revisar todas»** lee tus libros en tu equipo, sin internet ni modelo.
- **Las fichas corregidas**, si las hay, van dentro del índice de tus libros del juego de rol (`rpg.json`) y de las
  copias de seguridad, y contienen texto de los libros. La aplicación no las envía a nadie.
- **Tus imágenes de las fichas** se copian a `rpg-images/`, en tu carpeta de datos (en formato WebP), y las que usa alguna ficha van en
  las copias de seguridad. Las que ya no usa ninguna puedes mandarlas a la papelera en Ajustes. No salen de tu equipo.
- **Los textos de ComicVine** solo se envían si pulsas «Traducir» en la ficha, a **Google** (la opción de serie, sin clave
  ni cuenta) o al modelo de tu asistente, según elijas en Ajustes: viajan sus textos (resumen, poderes e historia), por
  partes, hasta que termina o lo detienes. Con Google se usa la misma petición que hace la web de translate.google.com,
  que ve tu dirección IP y se rige por sus condiciones; el nombre del personaje se sustituye por una marca para que no
  se traduzca. La traducción se guarda en tu equipo.
- **Con qué se traduce.** En el Manual, tus libros del juego de rol, el taller y ComicVine, «Traducir» usa de serie
  **Google** (translate.google.com, sin clave ni cuenta) o, si lo eliges en Ajustes → Traducción, el modelo de tu
  asistente. Con Google, el texto de la ficha (también el leído de tus libros, nunca las páginas ni las imágenes) sale
  a Google solo cuando lo pulsas.
- **El nombre y la personalidad** que pongas al asistente se guardan en tus ajustes y viajan con el primer mensaje al
  modelo que uses.
- Las **plantillas de asistente** que guardes (nombre, personalidad, saludo, fondo e icono) quedan en tu carpeta de
  datos (`assistants.json` y `asistentes/`) y van en las copias de seguridad.
- **El asistente de IA («Preguntar a Uatu») es opcional y usa tu propia sesión.** Si lo usas, la aplicación ejecuta tu
  OpenCode y le entrega un mensaje y la portada (su ruta y, si lo admite, la imagen). Lo que OpenCode envíe
  al proveedor del modelo se rige por sus políticas, no por esta. Qué puede hacer
  el asistente y qué te pregunta antes lo decide su propia configuración, no Gnometeca.
- Para **avisarte de que tu asistente se ha quedado sin cuota**, mientras contesta se mira el registro de OpenCode
  (`~/.local/share/opencode/log/opencode.log`): solo lo añadido desde que arrancó y solo lo del agente de la
  aplicación. No se copia, no se guarda y no se envía.

Las portadas de tus archivos no se envían a ningún servidor de la aplicación, que no existe.

## Cómo borrar tus datos

Elimina `~/.config/gnometeca/`, `~/.local/share/gnometeca/` y `~/.cache/gnometeca/`, y las
copias de seguridad que hayas creado. Los metadatos `ComicInfo.xml` escritos en tus archivos se pueden deshacer
desde Ajustes antes de borrar los registros. Desinstalar la aplicación no borra esos datos por sí solo.

## Cambios en esta política

Si cambia, se actualizará este documento y la fecha de arriba; el historial está en el repositorio.

## Contacto

Jose Antonio Seguido Doblado · jose.antonio.seguido@gmail.com

---

## 🇺🇸 English

Last updated: December 4, 2026.

Gnometeca is a desktop application for personal use. It has no server or account of its own, and its
author does not receive any data from the people who use it.

## What data it handles

- **Your comic collection:** the paths of the folders you choose, file names, covers (to compute their visual
  fingerprint and read the barcode) and the `ComicInfo.xml` metadata that the application writes into your files.
- **Your settings:** folders, naming pattern, AI assistant message, models and personality, backup folder and, if you set it, your
  ComicVine API key.
- **Undo logs** for renames, metadata and GCstar transfers.

## Where it is stored

Everything stays on your computer, in the user's XDG directories:

- `~/.config/gnometeca/config.json`: settings, ComicVine key (in clear text, protected by 600 permissions) and the
  width you give the panels.
- `~/.local/share/gnometeca/`: local indexes (collection, Grand Comics Database, Universo Marvel and
  Tebeosfera), the indexes of your Handbook and role-playing books, their translations and corrections (also the
  corrections of the English read and the characters' Spanish names), undo logs and your own logos.
- `~/.cache/gnometeca/`: downloaded logos and icons, web panel cache, thumbnails of your records' pages and the
  assistant's working folder.
- Backups, in the folder you choose.
- If you came from the application's previous name, the first time it starts its folders are moved to these ones:
  nothing is copied or sent.

## Who it is shared with

No one, on the application's part. It includes no analytics, telemetry or advertising. The network is only
used when you ask for it, and requests go from your computer to:

- **Grand Comics Database** (comics.org), **Universo Marvel**, **Tebeosfera** and **ComicVine**, to search and
  download records. ComicVine receives your API key and the search text (on character pages, only when you open
  the "ComicVine" tab or search in it: the character's name; answers and pictures are stored on your computer). The others receive the query or the
  record's address.
- Spanish **Wikipedia** (es.wikipedia.org), only when you click the name of a character with no page on Universo
  Marvel, or open its "Wikipedia" tab: it receives that name, and the article and its picture are downloaded (the
  latter from Wikimedia's servers). Everything is stored on your computer so queries are not repeated.
  With "search another one" what you type is sent instead, and the article you pick is remembered in `wikipedia.json`.
- **Google Images**, only when you press "Google" where a role-playing record takes a picture: it receives the search
  text (to start with, the character's name and that of the power or item; you can change it), in a window with a
  separate session that stores no cookies or history on disk. The picture you choose is downloaded from the site
  hosting it to your cache and, if you use it, copied with your pictures. Without WebKit, the search opens in your
  browser.
- The search and shopping websites you open from the application, in the built-in web panel or in your
  browser. Those sites have their own policies; the application blocks the measurement and advertising of
  Tebeosfera and Universo Marvel in the panel, and browses those two without cookies. It stores no cookie on disk:
  comics.org's access cookie lives only in memory.
- **"Ask in Claude" or "in ChatGPT" only when you press it.** The cover and the message (the filled-in fields and the
  first candidates, no paths; from your collection, the file name) are copied to the clipboard. The message is also handed to the chosen
  application in the link that opens it, before you send it. You do the pasting and sending.
- **Your Official Handbook**, if you add it, is read and shown only on your computer: the index (names and page
  numbers, with your files' paths) is stored in your data folder. Nothing is sent unless you press "Translate": then
  the data of that record still in English (not its pages) goes to the chosen translator, and the translation is stored in your
  data folder.
- **Your role-playing books (PDF)**, if you add them, are read and shown only on your computer: the index (names and
  page numbers, with your files' paths) is stored in your data folder and nothing is sent unless you press "Translate" on a record: then that character's data and texts still in English
  (not the pages) go to the chosen translator. The translation and your corrections are stored in your folder.
- **"Lay out with the assistant"**, on a role-playing, Handbook or ComicVine record and only when you press it, sends your assistant's model
  (OpenCode) the long texts without paragraphs in that record, as you are seeing them. If you keep the result, where
  each text is split is stored in `layouts.json`, in your data folder (and in backups).
- **What is read from your books' records** (Handbook and role-playing) is stored in your data folder, in
  `records.db`, so they aren't read every time. It doesn't leave your computer and isn't included in backups.
- **"Translate what is missing", in the records workshop,** sends the chosen translator only the English text that
  has no Spanish version, in parts and only when you press it; never the pages or the pictures.
- **"Review all"** reads your books on your computer, with no internet or model.
- **Corrected entries**, if any, are stored inside your role-playing books index (`rpg.json`) and in backups, and
  contain text from the books. The application does not send them to anyone.
- **Your pictures for the records** are copied to `rpg-images/`, in your data folder (as WebP); those used by a record are included in backups.
  Unused ones can be moved to the trash in Settings. They don't leave your computer.
- **ComicVine texts** are only sent if you press "Translate" on a page, to **Google** (the default, with no key or
  account) or to your assistant's model, as you choose in Settings: its texts (summary, powers and history) are sent in
  parts, until it finishes or you stop it. With Google the application makes the same request as the translate.google.com
  website, which sees your IP address and applies its own terms; the character's name is replaced by a marker so that it
  isn't translated. The translation is stored on your computer.
- **What translates.** In the Handbook, your role-playing books, the workshop and ComicVine, "Translate" uses
  **Google** by default (translate.google.com, with no key or account) or, if you choose it in Settings → Translation,
  your assistant's model. With Google, the record's text (including what was read from your books, never the pages or
  pictures) is sent to Google only when you press it.
- **The name and personality** you give the assistant are stored in your settings and travel with the first message to
  the model you use.
- The **assistant templates** you save (name, personality, greeting, background and icon) are kept in your data folder
  (`assistants.json` and `asistentes/`) and are included in backups.
- **The AI assistant ("Ask Uatu") is optional and uses your own session.** If you use it, the application runs your
  OpenCode and hands it a message and the cover (its path and, if supported, the image). What OpenCode sends
  to the model provider is governed by their policies, not this one. What the assistant may do
  and what it asks you first is decided by its own configuration, not by Gnometeca.
- To **tell you that your assistant has run out of quota**, while it answers the OpenCode log is read
  (`~/.local/share/opencode/log/opencode.log`): only what was added since it started and only the lines of the
  application's agent. It is not copied, stored or sent.

The covers of your files are not sent to any server of the application, which does not exist.

## How to delete your data

Remove `~/.config/gnometeca/`, `~/.local/share/gnometeca/` and `~/.cache/gnometeca/`, and any
backups you created. The `ComicInfo.xml` metadata written into your files can be undone from Settings before
deleting the logs. Uninstalling the application does not delete that data by itself.

## Changes to this policy

If it changes, this document and the date above will be updated; the history is in the repository.

## Contact

Jose Antonio Seguido Doblado · jose.antonio.seguido@gmail.com
