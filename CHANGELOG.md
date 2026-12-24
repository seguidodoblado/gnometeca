# Changelog

Todos los cambios relevantes de este proyecto se documentarán
en este archivo.

## [Unreleased]

## [2.1.0] - 2026-12-24

### Añadido

- «Metadatos colección»: a partir de una ficha ya elegida (Universo Marvel, Tebeosfera o ComicVine), busca el resto de
  números de la serie, empareja los archivos de la carpeta por su número y portada y escribe los metadatos de todo el
  lote, con un asistente aparte para resolver a mano los que no se emparejan solos.
- «Borrar metadatos carpeta»: quita el `ComicInfo.xml` de todos los cómics de una carpeta en un único lote que se
  deshace desde Ajustes.
- Progreso al escribir metadatos y al indexar, y un resumen de indexar en forma de tabla.
- Colección indica qué números concretos les falta a cada campo, y separa los huecos de un Annual o Extra de los de la
  grapa regular.

### Cambiado

- El patrón de nombrado ya no lleva los años del contenido: solo el año de la edición.
- Las ventanas de Catalogar se pueden maximizar de verdad en Cinnamon.

### Corregido

- Paginación de ComicVine; la ficha de un número lleva el volumen y el título de la historia.
- El equipo creativo de Universo Marvel también sale de cada original USA.
- El lote escribe editorial y serie en la cabecera del `ComicInfo.xml`, y el botón «Saltar» del asistente ya no queda
  desactivado.

### Eliminado

- La búsqueda de los años del material original.

## [2.0.1] - 2026-12-22

### Corregido

- La lupa del lector de cómics funciona también en el modo de scroll vertical.

## [2.0.0] - 2026-12-19

### Añadido

- Estantería visual (issue #51): la colección se recorre por portadas (Tipo, Franquicia o País, Categoría, Serie y
  números), con mapa en el primer nivel (paquete opcional `gir1.2-shumate-1.0`), zoom, nombres bajo cada portada y un
  interruptor «Catalogar» con metadatos, normalizar y leer.
- Lector de cómics propio (sustituye a Comix): páginas sueltas o dobles, scroll continuo, cuatro modos de ajuste, lupa,
  pantalla completa, modo manga y progreso por archivo; las páginas se cargan bajo demanda.
- Colección → Lista: cada serie indica qué metadatos le faltan y a cuántos archivos; el hueco de un número que falta se
  ve en la estantería.
- Ventana de Metadatos: campo «Manga», botón para traducir el Resumen y acciones masivas «Sin título», «Sin resumen» y
  «Formato: Regular».

### Cambiado

- «Mi colección» pasa a llamarse «Colección».
- ComicVine: el índice de números de una serie queda ordenado de verdad y se carga entero sin clics; Identificar
  enseña más series candidatas.
- Depende de `gir1.2-adw-1`; recomienda `gir1.2-shumate-1.0`.

### Corregido

- La frase en verde del resumen y el aviso ámbar de cada serie se ven de verdad.
- La pestaña Colección en inglés decía «Series».
- Se puede volver al mapa desde los pines de Franquicia o País.

## [1.8.0] - 2026-12-14

### Añadido

- ComicVine: al identificar un número, ficha completa con créditos, personajes, equipos, lugares y saga; índice de la
  serie navegable cuando no hay número o no coincide, con «Usar esta ficha» para confirmar.
- Fichas de personaje de ComicVine con las imágenes de la biografía en su sitio y una galería de portadas de los cómics
  en los que sale.

### Cambiado

- Sin cómic abierto, el hueco invita a arrastrar y soltar uno; «Sistema» va primero en tema e idioma; la efigie
  cósmica apagada se ve mejor.

### Corregido

- Traducir con Google ya no descarta un campo entero si falla una parte.
- Los cómics de un personaje de ComicVine ya no salen sin filtrar.
- ComicVine ya no falla en una instalación nueva sin biblioteca catalogada.

### Eliminado

- La transferencia a GCstar y el botón de extraer la portada.

## [1.7.0] - 2026-12-13

### Añadido

- Aspectos múltiples: un poder o manifestación puede ser a la vez Ataque, Defensa y Alteración, sin que marcar uno oculte
  o descarte los datos de otro. El equipamiento es una marca aparte.
- El vehículo tiene naturaleza propia, con Cuerpo, Control, Velocidad y Protección.
- Formas: las manifestaciones pueden variar por forma, hay más datos por forma, «Igual en todas las Formas del
  personaje» como interruptor, y la ficha marca los poderes que cambian de una forma a otra.
- Las tres escalas del juego (corriente, divina y cósmica): al pulsar una banda con rango se despliega dónde cae el valor.
- Rangos Nulo (Shift 0) y Más allá (Beyond).
- Nombre y descripción en inglés de lo que añades (poderes, objetos, talentos, contactos y manifestaciones).
- En el taller, cada bloque se pliega (con botones para todos), las formas se reordenan y el índice empieza plegado.

### Cambiado

- Rediseño del formulario de edición de un elemento: cabecera, imagen en su columna, datos separados, cambio claro entre
  «Personaje» y «Afecta a otro», y ventana más grande y maximizable.
- La imagen se edita solo en el taller; la ficha la muestra y permite ampliarla.
- «Mover a» otro personaje pasa a ser «Copiar a»: el bloque se queda también en el de origen.
- «Sustituir en todo» cambia el nombre inglés solo en tu traducción española y en lo añadido, no en el texto del libro.
- La ficha abre siempre con solo Características y el resumen desplegados; ya no recuerda los pliegues.
- En pantalla completa, Talentos, Contactos, Interpretación e Historia pasan a la columna izquierda.
- Los datos guardados se convierten al nuevo modelo al abrir el taller, con copia de seguridad previa y confirmación.

### Eliminado

- El buscador de imágenes de Google y el relleno de datos desde el texto del libro; los sustituirá una ayuda con el
  asistente.

## [1.6.0] - 2026-12-11

### Añadido

- Poder unificado y con tipo: un poder u objeto es un único Poder con su tipo (Ataque, Defensa, Alteración o
  Equipamiento), y lo que tiene nombre propio pasa a ser una **manifestación**, un hijo del poder a un solo nivel que se
  pliega y despliega (con un chip que da su número y «Plegar todo» / «Desplegar todo» en la sección). En el resumen de
  poderes salen aunque no tengan cifras. Al abrir el taller con datos anteriores se ofrece «Unificar», con copia de
  seguridad previa y un resumen de lo que cambia, que funde antes los poderes que el libro reparte en varias entradas de
  un mismo bloque.
- Efecto de un poder: puede afectar a otro personaje en vez de al propio, con texto libre.
- Un poder guarda nivel, material, daño, alcance y munición distintos por forma, con su propio saneo y remapeo al cambiar
  de forma.
- Fila «Sustituir en todo» por personaje en el taller, sobre todo lo escrito, en los dos idiomas y en lo ya añadido.
- Identificador interno, oculto y estable, para cada poder, talento, contacto u objeto propio y para los añadidos con
  nombre propio (o que un objeto otorga) a un bloque del libro: primer paso para las futuras manifestaciones y efectos,
  y para que Gnocromicón pueda reutilizar estos datos. Los datos guardados antes de este cambio se convierten solos, con
  copia de seguridad previa (en la carpeta de copias configurada, o junto al índice si no hay ninguna) y un resumen de
  qué va a cambiar antes de aplicarlo.

### Corregido

- El resumen de poderes ya no falla con una guarda sin tipo, y las manifestaciones de Forma marcadas como Defensa ya no
  la crean sin él.
- El desglose de un vehículo (Cuerpo, Control, Velocidad) ya no vuelve a convertirse en manifestaciones sueltas al
  unificar, un poder repartido en una entrada por forma conserva esa distinción, y «material» cuenta como contexto para
  resaltar un rango en la descripción.
- En el título de un poder de un solo dato, el chip de nivel vuelve a quedar junto a los iconos de tipo.
- Aviso de GTK «Trying to snapshot GtkBox … without a current allocation» al abrir el retoque a mano: el rótulo del zoom
  se cambiaba en pleno pintado del lienzo.
- Al cambiar el contenido del panel de fichas se suelta antes el foco, para evitar el aviso de GTK
  «gtk_widget_is_ancestor» visto al buscar un personaje en ComicVine.
- Aviso de GTK «GtkBox (header) reported min width -2» al abrir una ficha del Taller: entre cerrar una y que llegue la
  siguiente, el cuaderno de personajes se queda sin páginas y GTK mide su cabecera de pestañas con ancho negativo; ahora
  se ocultan mientras no hay nada que mostrar.

### Cambiado

- El taller es el único sitio donde se corrige una ficha de rol: el editor en línea de la ficha (nombre en español,
  correcciones y «Guardar cambios») desaparece y el botón redondo de editar abre esa ficha en el taller. El icono
  grande de editar bajo el PDF desaparece por redundante.
- Qué poder otorga un objeto ya no se deduce por tener nivel propio: solo cuenta si lo marcas tú. «Resiste» pasa a
  llamarse «Resistencia» y se quita el original en inglés de la fórmula de Salud y Karma.
- «Ocupar también el centro» oculta ahora toda la izquierda (portada y búsqueda), y arrastrando los divisores a mano ya
  no se puede ensanchar la ficha hasta sus tres columnas. Datos personales se coloca junto a Características cuando el
  panel es lo bastante ancho.
- Alineación con el estándar de proyectos Debian: el job de pruebas del CI usa el Python y los paquetes del sistema y deja
  las pruebas de la interfaz a su propio job; se añaden `debian/control` y `debian/rules`, y `pyproject.toml` declara la
  licencia GPL-3.0 o posterior y la autoría.
- Pruebas de la interfaz sobre el andamiaje común: proceso sin red y con el entorno construido desde cero, bus D-Bus sin
  activación de servicios, y fallo también ante excepciones no recuperables y errores registrados no esperados.

## [1.5.0] - 2026-12-05

### Cambiado (icono de equipamiento)

- Marcado, el icono de **equipamiento** se enciende como el de forma, que se ve también en el tema oscuro.

### Cambiado (detalles de un bloque)

- El botón **«Datos e imagen»** del taller se llama **«Detalles»**.
- En la ficha, editar y quitar una imagen suelta van en dos botones redondos a la derecha de la propia imagen.

### Orden de poderes y datos

- En el taller de fichas, cada bloque de texto se puede subir o bajar dentro de su apartado; lo añadido a un poder le sigue.
- En la ventana de datos de un bloque, también en el taller, lo añadido (datos, mejoras, imágenes) se puede reordenar. Cada imagen va con lo suyo, y una imagen suelta lleva su propio título, para saber qué se mueve.

### Añadido (años del contenido)

- Al normalizar, el botón con el icono de **Universo Marvel**, junto al de ComicVine, enseña lo que compone la serie (anuales y especiales incluidos, con la fecha de las fichas ya guardadas), marcas **Primero** y **Último** y pone los años del contenido a partir de sus originales (y los de la edición, si faltan). Solo se consultan esas dos fichas.

### Cambiado (datos de un poder u objeto)

- El formulario de **Datos** va ordenado, con cada rótulo delante de sus casillas, y los botones de añadir aparte.
- **«Google…»** busca la imagen del propio poder u objeto (en inglés si se sabe), no la del personaje.

### Corregido (lista del taller)

- Al abrir una ficha en el taller, la lista se queda en ella (la vista se iba al final o al principio).

### Añadido (modelo para identificar)

- El modelo del asistente para identificar se elige también en **Ajustes → Asistente**; cambiarlo allí o en el panel vale en los dos sitios.

## [1.4.0] - 2026-12-04

### Corregido (títulos de bloque en rol)

- El botón de traducir de una ficha de rol traduce también los **títulos de bloque** (nombres de poderes, talentos y demás subtítulos), sin pasar por el taller; el taller los recoge.

### Cambiado (regeneración)

- Al editar una ficha, la durabilidad tiene la casilla **Se regenera ↻**, para marcarlo cuando el libro no lo dice (o quitarlo).
- El símbolo **↻** de una durabilidad regenerativa se explica al pasar el ratón y en la leyenda del ⓘ.

### Corregido (dos trajes en el Handbook)

- Un personaje con **dos láminas y dos fichas seguidas** (Lobezno, Sabretooth, Nébula, Hércules…) ya no se junta
  en una: son dos versiones, cada una con su lámina, numeradas en la fila «Versión». Los libros añadidos antes hay
  que volver a añadirlos.

### Cambiado (poderes de ComicVine)

- Los **poderes** de una ficha de ComicVine van **agrupados por familias** (físicos, mente y sentidos, energía y
  elementos, místicos y cósmicos, movimiento, combate, equipo) en etiquetas de color; al pasar el ratón se ve el
  nombre en inglés.

### Añadido (sin ficha)

- Un personaje que no sale en tus libros se puede **marcar como «Sin ficha»**, por separado en el Handbook y en
  Rol: no se vuelve a buscar ni a proponer otra. La marca se quita desde su propia pestaña.

### Cambiado (ajustes)

- El recuadro «Traducción» pasa a ser **«Traducción y maquetación»**, explica qué hace cada icono de las fichas y
  deja elegir el modelo también con Google, porque maquetar siempre usa tu asistente.

### Añadido (extractor de imágenes)

- Al elegir la zona se puede **ampliar la página**: Mayús + rueda hace zoom, y la rueda o Mayús + arrastrar la
  mueven. También hay botones de alejar, acercar y «Ver entera».

### Cambiado

- Las aclaraciones atenuadas (traducción automática, maquetando, fichas corregidas…) van en **letra más pequeña**.

### Añadido (taller y normalización)

- En el **taller de fichas**, cada libro de la lista se **pliega y despliega** pulsando su rótulo. Se recuerda
  mientras Gnometeca esté abierta; al buscar se ve todo lo que coincida.

### Corregido (taller y normalización)

- Al abrir una ficha en el taller, la lista se desplaza hasta ella.
- «Normalizar carpeta» tiene su **propio patrón de carpeta** (sin `{numero}`) y otro para los archivos; si el de
  archivos lleva `{numero}`, el número va donde lo pongas.

### Añadido (aviso de cuota agotada)

- Si tu asistente se queda **sin cuota** (los modelos gratuitos de OpenCode tienen un límite), el chat, las
  traducciones y «Maquetar con el asistente» lo dicen al momento en vez de quedarse esperando. En el saludo, la
  portada no se envía hasta que elijas modelo. Una maquetación que se corte a medias dice por qué.

### Añadido (alcance y munición)

- El **alcance** y la **munición** se eligen con cantidad y unidad (áreas, millas, años luz, nivel de poder,
  disparos, ráfagas, flechas…, «por cargador», o texto libre) y se leen en cada idioma. Lo ya escrito se reconoce.

### Añadido (Wikipedia)

- **«¿No es este personaje? Buscar otro»** en las fichas de Wikipedia (y «Buscar otro» en la lista de dudosos): buscas
  con las palabras que quieras, eliges el artículo y se recuerda para ese personaje. Entra en la copia de seguridad.

### Corregido

- Al añadir el volumen 3 del Gamer's Handbook, se deshace la errata de su índice impreso, que cambia entre sí
  **Moondragon** y **Moon Knight**. Si ya lo tenías añadido y renombrado, no cambia nada.

### Añadido (mejoras)

- Un **objeto puede otorgar poderes y mejoras**: dentro de un bloque marcado como equipamiento, lo que tiene nombre
  propio y nivel sale también entre los poderes («por: Ankh»), y bajo el objeto se lee qué otorga. Una casilla al
  editarlo lo corrige si no acierta.
- Casilla **«Activada de serie»** en cada mejora, para lo que el personaje siempre lleva encima.
- Los interruptores de las mejoras están también juntos al principio de «Características», además de en cada poder.
- Con una mejora activada (sin «Comparar con»), debajo de cada cifra cambiada se lee lo que ha hecho la mejora
  (**+1 CS** en verde si sube) y **«antes:»** con el valor de partida; ya no parece que reste.

### Cambiado

- El botón que cambia el rótulo de un libro en la fila «Versión» lleva ahora el icono de una etiqueta, para no
  confundirlo con el lápiz de editar la ficha. «Maquetar con el asistente» y «Quitar la maquetación» son iconos junto
  a ese lápiz.

### Añadido (ficha de rol)

- Los textos largos se maquetan también en las fichas del **Handbook** y de **ComicVine**, con las mismas reglas y el
  mismo botón. Las historias muy largas se piden en varias partes.
- **«Maquetar con el asistente»**: para la prosa larga sin marcas, solo al pulsarlo. Tu modelo recibe las frases
  numeradas y contesta únicamente con los números donde empieza cada párrafo, lista o título, así que las palabras no
  pueden cambiar. Ves el resultado y decides si guardarlo; se puede quitar después, y si el texto cambia deja de
  aplicarse. Cada idioma tiene el suyo y entra en la copia de seguridad.
- Los **textos largos se maquetan solos** cuando ellos mismos lo marcan: listas con guiones (con el nombre de cada
  elemento en negrita), relaciones separadas por «;» y apartados «Nombre (P):». No cambia ninguna palabra ni envía
  nada, y lo que ya tiene tus saltos de línea se queda como está.

### Añadido (Handbook)

- Al editar una ficha del Handbook, cada escala, y cada variante, tiene la casilla «Solo posible»: el nivel se pinta en gris como
  «Posiblemente», sin tener que escribirlo en el texto inglés.

## [1.3.0] - 2026-12-04

### Añadido (ficha de rol)

- Al usar **«Comparar con»**, el resumen de poderes también compara: debajo sale la cifra de la otra forma solo donde
  cambia (poderes, defensas, equipamiento y vehículos), y se dice lo que solo tiene una de las dos.
- En la comparación, también en las características, antes de la cifra de la otra forma van los **niveles (CS) que
  gana (en verde) o pierde (en rojo)**; en salud, karma y otras cifras sueltas, los puntos.
- En las descripciones en cursiva, cada **nivel de poder** va en negrita, en su color y con mayúscula inicial; en
  español, los Shift se leen «Divino» y los Class, «Cósmico». En español, las palabras
  corrientes («bueno», «normal») solo se marcan si el inglés del libro nombra ese nivel o van junto a «rango»,
  «intensidad» o «nivel».
- Al editar la ficha, **«Sustituir en todo»** cambia una palabra por otra en todos los textos y, al guardar, en lo que
  has añadido; viene preparado con el nombre inglés del personaje y el español.

### Añadido (ficha del Manual)

- **«Sustituir en todo»** al editar, en los datos y en las variantes.
- Las **variantes** que pones pueden llevar su nombre en inglés, que es el que sale con la bandera 🇺🇸.

- En lo que añades, **«Cuándo se aplica»** y los **nombres de tus datos** («Nivel (Mortales)») pueden llevar su
  versión en inglés, que sale con la bandera 🇺🇸.

### Cambiado (ficha de rol)

- Las **imágenes de objetos y poderes** ocupan todas el mismo hueco cuadrado, verticales o apaisadas, sin deformarse.
- La **imagen del personaje** ocupa siempre el mismo hueco, en todas las fichas, versiones y formas: se amplía o se
  reduce sin deformarse. En grande se sigue viendo al pulsarla.
- La tabla de vehículos del resumen se llama **«Vehículos»**.

## [1.2.0] - 2026-12-03

### Añadido (ficha de rol)

- Los **tipos de daño** se leen sin el inglés entre paréntesis («Disparo»), que sale al pasar el ratón, y se guardan
  con una clave fija en inglés («Shooting»); lo guardado de antes se sigue entendiendo.
- Con la bandera 🇺🇸 la ficha de rol sale **entera en inglés**: rótulos, rangos, tipos de daño y contra qué protegen
  o resisten; el nombre propio tiene su versión inglesa (si falta una de las dos, vale la otra). Los formularios
  siguen en el idioma de la aplicación.
- En el resumen, los **vehículos** tienen su tabla (Equipamiento · Vehículos) con Cuerpo, Control, Velocidad y
  Protección.
- **Nombre propio** para lo que añades a un poder del libro (una nave bajo «Starship», p. ej.): encabeza sus datos y es
  el que sale en el resumen, sin tener que crear un elemento aparte; al pasar el ratón se ve el del libro.

### Cambiado (ficha del Manual)

- En ancho, cada apartado va **siempre a la misma columna**: Datos biográficos y Descripción física a la izquierda;
  **Poderes y habilidades arriba a la derecha**, con Parafernalia y Bibliografía debajo.
- La **Bibliografía** sale plegada; se recuerda si la dejas abierta.

### Cambiado (ficha de rol e importar asistente)

- La ficha se reordena: Características, **resumen de poderes** a la vista, los Poderes en detalle (plegados), Datos
  personales, Talentos y Contactos; el resumen despliega y lleva a cada uno. Se recuerda lo que dejas abierto.
- **Importar un asistente** admite elegir su personalidad, su avatar o los dos, y dice qué ha encontrado.

### Corregido (índice de rol)

- Marcar un poder como Equipamiento o de una forma, o cambiar los datos personales de una forma, hacía que al volver
  a abrir la aplicación no apareciera ningún libro de rol. No había salido en ninguna versión publicada.

### Cambiado (editar ficha)

- Los **Recursos** se eligen en la lista de rangos, como las características; lo que no es un rango se puede escribir. Las listas de rango y de nivel
  (también las de poderes y objetos) nombran el nivel sin la cifra, que va en su casilla.

### Añadido (asistente e imágenes)

- **Plantillas de asistente** en Ajustes: nombre, personalidad, saludo, fondo, opacidad e icono; se guardan, se usan,
  se borran y se importan desde un «…_personalidad.txt» con su «…_avatar.txt». Van en las copias de seguridad.
- El asistente **saluda siempre** antes de empezar: primero un saludo en su personaje y después, sola, la búsqueda.
- **Google Imágenes** donde se ponen imágenes de las fichas de rol: navegas en una ventana, eliges con el botón derecho
  y la usas o la recortas. En ese menú, «abrir en una ventana nueva» abre en la misma y no salen las descargas.

### Añadido (personajes)

- Al abrir **Personajes**, lo que tengas escrito en «Identificar» aparece como sugerencia; solo se busca si la
  pulsas.

### Cambiado (rangos)

- En español, los rangos Shift se llaman **Divino X, Y y Z** y los Class, **Cósmico 1000, 3000 y 5000**; las siglas
  no cambian, y en los Cósmicos la cifra ya no se repite. Al pasar el ratón por cualquier rango sale también su nombre
  del libro, que además figura en la escala. Los Recursos se escriben como las características.

### Corregido (ficha y taller)
- **Resumen de poderes** arriba de la sección, en un marco compacto, en las fichas de rol: tablas de poderes, defensa (por tipo) y equipamiento, con sus
  niveles en color; pulsar un nombre lleva a él. Nivel y material pasan a tener su casilla. Un poder sin
  nivel propio muestra el mayor de su protección o resistencia (al pasar el ratón, cada valor).
- Los poderes de ComicVine traducidos se guardan cada uno con mayúscula inicial.
- En los resultados, **Mi colección** va siempre primero, también al usar otra ficha.
- **Datos personales por forma**: cada una tiene su tabla, que viene rellena con la del libro; solo se guarda lo que cambias.
- La forma se elige con un botón redondo («Todas» o las que marques) y cada poder se puede marcar como **Equipamiento**.
- **Protección** y **Resistencia** con su nivel y **contra qué** (varios tipos a la vez, o el que escribas).
- Lo que corriges o vacías en la ficha ya llega al taller, en los dos idiomas, y al guardar allí queda en una sola
  versión: deja de reaparecer o de tapar lo que cambies después. Un bloque que dejes sin texto desaparece.

### Cambiado (fichas y buscador)
- «No es este personaje: buscar otro» pasa a ser un botón discreto al pie de la ficha, con su explicación.
- El botón de cada situación (p. ej. «Bajo luna llena») está bajo su escalera, no arriba de la ficha.
- El buscador de personajes encuentra también por los nombres en español que hayas puesto, y los enseña.

### Añadido (buscador de personajes)
- Al pulsar **Intro**, además de lo tuyo, se consultan Wikipedia y ComicVine y sus resultados salen debajo. Escribir sin
  pulsarlo sigue sin salir a internet.

### Añadido (mejoras en Rol)
- En el taller, cada bloque de Poderes y Talentos tiene **Datos e imagen**; si le cambias el título, lo suyo le sigue.
- Campo **Tipo** (de daño) en cada poder u objeto, escrito o elegido entre los del juego.
- En Poderes y Talentos, cada bloque va a todo el ancho: título, imagen, su texto como **descripción en cursiva** y
  los datos.
- En personajes con formas de características distintas puedes marcar **de qué forma** es cada poder, talento, contacto o
  elemento tuyo: lo de otras formas queda plegado y atenuado, y sus mejoras no se aplican.
- **+ Añadir contacto** en la ficha, con nombre, descripción, imagen y forma.
- El formulario de un poder u objeto va plegado en tres casillas: **Imagen**, **Datos** y **Mejora al personaje**.
- **Rellenar desde el texto**: propone nivel, daño y su tipo, alcance, munición, protección, resistencia y ±CS leyendo
  el inglés del libro, sin red; lo revisas antes de guardar. Y botones **+ Nivel**, **+ Protección** y **+ Resistencia**.
- Cada poder u objeto puede llevar su **imagen** (un archivo tuyo o un recorte del PDF), que se ve en grande al
  pulsarla.
- Cada poder u objeto puede tener además **sus propios datos** (daño, ataques, o los de un vehículo), con su nivel y
  su color si lo eliges (una cifra suelta se queda como cantidad), en una tabla aparte de la de la mejora.
- **Mejoras en cada poder y talento**: cuándo se aplican, los niveles que suben o bajan, daño, alcance y munición. Un
  interruptor en el propio poder enseña las características mejoradas, con la salud y el karma recalculados, sin tocar
  las cifras del libro. Al final de Poderes y de Talentos puedes añadir los tuyos, con su
  descripción. Todo va en el ZIP exportado.
- Al guardar una ficha como revisada, las cifras deducidas dejan de llevar «*».

### Corregido (traducción)
- Google ya no deja en minúscula la primera palabra de un texto que en inglés empieza en mayúscula.
- Las fichas de ComicVine tienen el botón **Restablecer**, que borra su traducción guardada tras confirmarlo.

### Cambiado (Ajustes)
- En «Traducción», el modelo solo aparece al elegir «Asistente» (antes «Tu asistente»).

### Cambiado (restablecer)
- «Quitar mis correcciones» y «Volver a lo leído» son ahora un botón con icono, **Restablecer**, que deja la ficha como
  se leyó, en los dos idiomas, y pide confirmación diciendo lo que se va a borrar.

### Añadido (escaleras del Manual)
- **El nivel se elige pulsando su escalón** al editar la ficha, también cuando el texto del libro no es un nivel claro.
  No cambia el texto ni obliga a traducir de nuevo.
- Cada escalera tiene su **leyenda** con colores, que se abre en un cuadro flotante con su ⓘ o pulsándola.
- **Variantes según la situación** («con luna llena»): lo que añaden va rayado, un botón arriba las activa y se pueden
  poner a mano; las escritas claramente en el libro se leen solas.
- **Los niveles no revelados** se dibujan rayados en gris con «?», y las suposiciones del libro llegan hasta su escalón.

### Añadido (taller)
- **Cambiar el nombre de una ficha en la lista del taller**: con el lápiz de su línea o F2; Intro guarda y Esc cancela.
  Sobrevive a volver a añadir el PDF, va en el ZIP exportado y se puede volver al nombre del libro.

### Corregido (lectura de fichas)
- Manual: una ilustración que cruza dos columnas ya no hace que se lean como una sola, mezclando sus renglones.
- Rol: ya no se pierden las características cuando el escaneo deja una mancha delante de «STATISTICS», ni los rangos de
  clase escritos sin cifra («CL5000»); una frase partida que acaba en «identity.» ya no abre otro dato «Identity».
- Las fichas guardadas del Manual y del Rol se vuelven a leer al abrirlas.

### Añadido

- **El taller nombra cada libro como la fila «Versión»** (año y volumen, o tu rótulo): en el título de la ficha y como encabezado de sus fichas en la lista, en vez del nombre del archivo.
- **Fila «Versión» en las fichas del Manual y del Rol**: se ve una cada vez, de la más antigua a la más reciente, con un rótulo «año · volumen» que puedes cambiar; ya no salen unas debajo de otras.

### Corregido

- **Las pestañas de personajes y formas del taller se veían como «…»**: ahora enseñan su nombre.
- **El panel derecho crecía un poco cada vez que cambiabas de fuente** en una ficha de personaje, si lo habías ensanchado.
- **Los divisores de los paneles laterales ahora se ven**, y se resaltan al pasar el ratón.

### Cambiado

- **En las fichas del Manual y del Rol, la imagen y los selectores van en dos columnas** cuando el panel es ancho, para ver los datos sin bajar; los botones de versión son más pequeños y el nombre ya no sale resaltado.
- **Las páginas del Manual se ven en pequeño**, también con el panel a todo el ancho, para que queden a la vista los datos; se abren en grande al pulsarlas.
- **Los niveles del Manual se ven como escaleras:** inteligencia, fuerza, velocidad, vuelo, aguante, resistencia, agilidad y reflejos enseñan su escala con los escalones hasta el suyo en color, y cada escalón dice su nombre al pasar el ratón. Los valores dudosos o con varias formas siguen como texto.
- **Las fichas del Manual y de Rol se adaptan al ancho del panel:** en estrecho, una columna; en medio, los selectores pegados a la imagen (y en Rol el gráfico junto a las características si caben); en ancho, una columna fija a la izquierda con lo que identifica la ficha y los datos en dos columnas.
- **Al estrechar el centro no se pierden botones:** la línea de búsqueda pasa a dos líneas.
- **Fuera la frase de ayuda sobre la búsqueda:** la línea de estado solo aparece cuando hay algo que contar.
- **Todas las imágenes de las fichas se abren en grande con un clic, con el puntero en forma de lupa**: también las de «Más imágenes» de Universo Marvel y la portada de la ficha de un número, que antes no se podían ampliar.
- **Las relaciones de apariciones del Manual salen una por párrafo**, con el título y el número en negrita.
- **Se puede volver a traducir**: en las fichas el botón «文A» sigue ahí cuando ya hay traducción, y en el taller se rehace un bloque o, previa confirmación, la ficha entera.
- **«Personajes» es siempre solo su icono**, con el nombre al pasar el ratón.
- **Todas las fichas se traducen de serie con Google, sin clave ni asistente** (ComicVine, Manual, Rol y taller); en Ajustes → Traducción puedes volver a tu asistente.
- **Los poderes de las fichas de ComicVine salen en casillas**, ordenados y contados, en vez de en un párrafo de comas.
- **La imagen de personaje ya no crece al ensanchar el panel.**
- **«Traducir», en las fichas de ComicVine, es el botón redondo** de las demás fichas.
- **Las imágenes de personaje de las fuentes web se ven más nítidas** (de ComicVine se pide una de más tamaño) y **al pulsarlas se abren en grande**.
- **Cada forma de un personaje tiene también nombre en español** (en el taller, bajo el nombre de la forma), que se ve en la ficha en español; «Traducir lo que falta» lo propone. Una primera forma sin nombre se llama «Base».
- **El taller se abre desde un botón azul grande con una llave**, bajo la miniatura del PDF, y ya no con un lápiz bajo la imagen.
- El título del taller y el apartado de Ajustes ya no nombran TSR.
- **«Traducir lo que falta», en el taller, es el botón redondo de traducir** de las fichas.
- **«Buscar en ComicVine» y «Buscar fuera» quedan en su icono**, con el nombre al pasar el ratón: más sitio para el título.
- **Los Handbooks pasan a llamarse «Manual»** en la aplicación, y la sección del juego de rol, «Rol».
- **Las fuentes de una ficha de personaje, en dos grupos bien distintos:** «En la web», con el marco a trazos, y «En tu equipo», resaltado.
- El icono del juego de rol, un dado de diez caras, con las caras macizas para que se distinga mejor en pequeño.

### Corregido (resultados)

- Los resultados de búsqueda ya no dejan en la terminal avisos críticos de GTK sobre el alto de sus filas (la etiqueta de color de la fuente descuadraba un píxel).

## [1.1.0] - 2026-12-02

### Cambiado

- La nota de cómo se calculan la salud y el karma, en una sola frase.
- El campo «Nombre de la forma» del taller explica para qué es.
- **Las imágenes de las fichas se guardan en WebP** (calidad 90, con su transparencia), que pesa mucho menos; en Ajustes puedes pasar también las anteriores.
- **El taller de fichas se puede maximizar.**
- **Se conservan 5 copias automáticas** de serie, en vez de 10 (se cambia en Ajustes).
- **Las fichas del juego de rol ya conocidas salen al momento:** primero el texto que está en tu equipo (corregido o ya leído) y después las miniaturas, que ahora se guardan en la caché (unos 6 KB cada una; se rehacen solas) en vez de dibujarse del PDF cada vez (más de un segundo). «Leyendo el PDF por primera vez» solo sale cuando de verdad se lee.
- **Editar y traducir, dos botones redondos junto a las banderas** en las fichas del Handbook y del juego de rol, el de traducir con su icono «文A»; en la del juego de rol la fila va encima de «Características», para que los apartados se vean seguidos.

### Corregido

- **Las páginas del Handbook se veían borrosas al ensanchar el panel:** se cargaban a 440 píxeles y se estiraban. Ahora se cargan con detalle y se dibujan a lo ancho que haya.
- **Las copias de seguridad se llevaban imágenes que ya no usaba ninguna ficha** (los intentos anteriores al extraer o retocar): ahora solo van las que se usan.
- **El cierre tardaba varios segundos con la ventana congelada, y hacía una copia de seguridad cada vez:** los paneles móviles reescribían los ajustes al arrancar, así que siempre parecía haber cambios (y las copias automáticas antiguas se iban sustituyendo por otras casi iguales). Ahora los ajustes solo se guardan si algo cambia; cuando toca copiar, la ventana desaparece al momento y la copia termina por detrás; y la copia es más rápida (las imágenes no se recomprimen).
- **Cierre al ensanchar el panel derecho hasta el tope:** la columna central podía quedar aplastada a unos píxeles y, en algunos equipos, la aplicación se atascaba y se cerraba dentro del controlador gráfico. El centro conserva ahora un ancho mínimo.

### Añadido

- **Nombre en español en el taller y búsqueda en los dos idiomas:** el taller tiene su campo (el mismo que «Editar» en la ficha), la lista lo muestra y las búsquedas del juego de rol y del Handbook encuentran por el nombre inglés o el español, sin importar acentos.
- **Recortar y retocar tus propias imágenes:** la herramienta de extraer abre también una imagen tuya («Abrir una imagen…»), y la de una ficha se puede recortar o retocar; si ya es transparente, se respeta.
- **El panel derecho puede ocupar también el centro**, dejando la portada: un botón en su cabecera, en las fichas y con el asistente.
- **Limpiar imágenes sin usar:** en Ajustes → Copias de seguridad, dice cuántas hay y cuánto ocupan y, tras confirmar, las manda a la papelera.
- **La ayuda de las características es una ventana:** el botón ⓘ del gráfico abre una ventana (en la ficha y en el taller) que se puede tener al lado. Explica cómo se calculan la salud y el karma, con las cuentas de la ficha que estás viendo, y enseña la escala con la palabra inglesa de cada nivel junto a su sigla (Feeble · FE). Ya no sale ningún texto seleccionado al abrirla, como pasaba con el desplegable. Los sumandos van en negrita y la palabra inglesa, entre paréntesis y en cursiva.
- **Retoque, «Solo blanco»:** con la casilla marcada, el pincel solo borra lo que es del color del papel de ese recorte (con su propia tolerancia), así que se puede pasar por encima del contorno y de los colores sin comérselos; útil en los huecos entre un brazo y el cuerpo.
- **Retocar a mano el recorte:** tras elegir la zona, «Retocar a mano» abre el recorte en un lienzo grande, con zoom (rueda para mover, Mayús + rueda para ampliar, botón derecho para arrastrar) y un pincel de tamaño ajustable para borrar lo que sobre (los huecos entre un brazo y el cuerpo, que el borrado del fondo conserva) o recuperar lo que falte, con «Deshacer» (Ctrl+Z). Lo que se guarda es lo que ves.
- **Extraer una imagen del PDF:** un icono nuevo bajo la imagen del personaje (y un botón «Extraer del PDF…» en el taller) abre las páginas de la ficha; arrastras un rectángulo sobre la figura y se guarda ese recorte, dibujado otra vez del PDF a 300 ppp. Con «Quitar el fondo» se borra el papel que toca el borde del recorte y se conserva el interior de la figura aunque sea del color del papel (no es un «Color a alfa», que dejaría solo el contorno); una tolerancia ajustable y una vista previa sobre cuadros de transparencia permiten comprobarlo antes de guardar, y se cierran los huecos pequeños del contorno para que el borrado no se cuele dentro.

## [1.0.0] - 2026-12-02

### Corregido

- **Aire entre la lupa y el texto en los buscadores:** el texto empezaba pegado al icono (en el buscador de personajes, por ejemplo).
- **Las etiquetas de los niveles altos tapaban el gráfico:** «CL5000 5000» y «SHY 200» son anchas y, al empujarlas hacia dentro para que cupieran, cubrían parte de la figura. Ahora el gráfico se ajusta a lo que miden las etiquetas, que quedan siempre fuera y separadas de su punta, y en los Class la etiqueta es solo «CL5000».
- **La leyenda de la escala cuenta los 16 niveles:** decía que solo había 10 y no llegaba más allá de «Sobrenatural». Ahora muestra siempre, en tres grupos (corriente, más allá y cósmica), desde Endeble hasta Class 5000, con su descripción, y cada nivel tiene su color: los Shift en tonos de rosa y los Class, más fuertes, en tonos de morado, de claro a oscuro.
- **La escala de valores ya no empuja la tabla de características:** pasa a un cuadro que se despliega con el botón ⓘ de la esquina del gráfico (en la ficha y en el taller), de modo que gráfico y tabla se ven a la vez.
- **El taller se quedaba bloqueado al arrastrar un deslizador de características:** con el ratón el valor es fraccionario y GTK lo redondea sobre la marcha, y el deslizador y su texto se corregían el uno al otro sin parar (la memoria no dejaba de crecer). Ahora la sincronización está protegida en los dos sentidos.
- **Imágenes con fondo transparente:** se guardaban bien (PNG) pero se enseñaban sobre un recuadro blanco, que en el tema oscuro desentonaba; ahora conservan la transparencia en la ficha, el taller y la vista grande.
- **«No es este personaje: buscar otro»** ya salta de línea: con la letra grande ensanchaba el panel.
- **«Traducir» ya no te sube arriba:** al pulsarlo en una ficha de personaje (y con las banderas o «Editar»), la lista saltaba al principio de la ficha; ahora se queda donde estaba.
- **Fichas del juego de rol compartidas o partidas:** el primer personaje toma el nombre de la franja si la página no lo escribe, y la historia que encabeza una página vuelve a ser suya (Thor, que comparte páginas con Beta Ray Thor). Ya no se pierden los poderes por una marca del escaneo delante de su título, y los avisos remiten a las páginas, que están arriba.
- **Manuales de TSR en orden:** primero los iniciales y después las actualizaciones por año; antes se ordenaban por la primera ficha de cada libro y se mezclaban. Vale también para los que ya habías añadido.
- **Una sugerencia larga ya no ensancha la ventana:** las listas para elegir (artículos de Wikipedia, fichas de Universo Marvel y nombres de tus libros) parten el texto en varias líneas, igual que el pie con la fuente si usas la letra grande.
- **«Traducir» descartaba una buena respuesta** cuando el modelo la repetía en el mismo mensaje (diciendo que corregía el formato): ahora se usa la primera de sus listas que valga.
- **Nombres del Handbook con números romanos:** salía «Captain Marvel Ii» o «Thor Ii»; ahora, «Captain Marvel II» y «Thor II».
- **La ficha de un personaje ya no ensancha la ventana:** con las tres fuentes (Universo Marvel, Wikipedia y Handbook), la fila no cabía en el panel. «Volver al cómic» y las fuentes se muestran con su icono, y el nombre al pasar el ratón.
- **Volver a usar una ficha ya consultada:** al pulsar de nuevo la fila marcada vuelve a verse su ficha, y consultarla otra vez (desde su serie o con «Usar esta ficha») ya no la repite en los resultados.
- **En el panel del asistente no se llegaba a los botones de una petición de permiso larga:** la conversación daba por hecho que cabía y no dejaba bajar más.
- **Descargar el índice de Tebeosfera fallaba si la web repetía una colección** («UNIQUE constraint failed»), y la barra se quedaba girando con el botón apagado. Las direcciones repetidas cuentan una vez (también en Universo Marvel), y cualquier fallo al descargar un índice se muestra; el índice anterior se conserva.
- **El título a buscar se sigue leyendo junto al asistente:** con su panel abierto, «Buscar en ComicVine» y «Buscar fuera» se quedan en su icono y el campo tiene un ancho mínimo.
- **Las copias de seguridad incluyen lo de tu Handbook:** el índice con las fichas que elegiste a mano, y las traducciones con tus correcciones (los libros no se copian). Tras restaurar, la aplicación vuelve a leerlos.
- **Personajes en Wikipedia que no son de Marvel, como Kull:** se descartaban porque su artículo no menciona Marvel. Si es el primer resultado, su título empieza por ese nombre y se presenta como personaje de ficción, se enseña. Y entre las sugerencias, si alguna nombra al personaje, ya no salen las que ni eso.
- **«Mi colección» no parte ni recorta las series al etiquetarlas:** dentro de una carpeta, la misma serie sin volumen y con volumen 1 es una sola (antes salían dos, cada una dando por perdidos los números de la otra); y la serie única de una carpeta con nombre normalizado se llama como la carpeta, con o sin metadatos. No se modifica ningún archivo.
- **La indexación se quedaba parada con archivos protegidos con contraseña:** `unrar` y `7z` la pedían por teclado y esperaban (al abrir la aplicación desde un terminal, cuatro bastaban para detenerlo todo, y «Cancelar» no servía). Ahora ningún programa externo puede preguntar; esos archivos se saltan, se indica que están protegidos y se cuenta cuántos son. No se intenta ninguna contraseña.

### Añadido

- **El nombre del personaje, también en español, y el inglés se corrige desde la ficha:** en las fichas del Handbook y del juego de rol, «Editar» sale también con el original a la vista (🇺🇸), sin pasar por el taller: se corrige lo leído del libro y se guarda solo lo que cambia. En la vista en español, «Editar» añade el campo «Nombre en español», que sale arriba con el del libro debajo. La traducción automática parte del inglés ya corregido, y tus correcciones en español no se pierden.
- **Paneles móviles:** la columna de la portada y el panel de la derecha tienen un divisor que se arrastra para ensancharlos a costa del centro; el ancho que dejas se recuerda por tipo de panel y vuelve a su sitio al arrastrarlo al de serie. La fila de búsqueda ya no impone su ancho (se desplaza si no cabe).
- **«Características» y «Datos personales» se pliegan** como el resto de apartados de la ficha del juego de rol, y lo que abres o cierras se recuerda cuando la ficha se redibuja (al traducir o editar).
- **La frase de las sumas, en color:** «✓ Las sumas de salud y karma cuadran» en verde y el aviso de «Revisar» en el color de aviso, igual que en el taller.
- **Imagen del personaje: tres iconos pequeños debajo** (cambiar, quitar y editar en el taller), con su explicación al pasar el ratón, en vez de tres botones con texto que ocupaban más y ensanchaban el panel.
- **Taller: la popularidad es un campo numérico** que sube y baja con + y −, y admite negativos (los villanos). Si no la tocas, queda como estaba (también sin dato).
- **Taller: «Recursos» con deslizador**, como las características, porque es un valor más de la escala. Se guarda como en el libro («GD (10)»); un texto que no es de la escala (como «Varies») se respeta.
- **Taller: salud y karma se calculan solos** al editar las características (salud: F, A, S y E; karma: R, I y P). La comprobación de las sumas sigue ahí: si escribes otra cifra, se respeta como excepción y se avisa; si vacías el campo, vuelve a lo automático.
- **Taller de fichas del juego de rol:** se abre desde «Editar en el taller», en cada ficha de TSR, y desde Ajustes. Lista todas las fichas con sus páginas al lado (zoom con Mayús + rueda, arrastrar para moverse) y un panel por personaje: formas, características con deslizadores y gráfico en vivo, datos y textos en inglés y en español, imágenes por forma y tu traducción a mano. Guarda en cada ficha de `rpg.json`; Comic Identify la enseña en lugar de lo leído, y se conserva al añadir o quitar libros. Marca qué fichas tienen problemas según lo que ya se ha leído, y «Revisar todas» lee el resto en segundo plano (varias a la vez según los núcleos del equipo, sin internet ni modelo; se puede detener). «Traducir lo que falta» envía a tu asistente solo el texto en inglés que no tiene versión en español, nunca las páginas ni las imágenes, y solo cuando lo pulsas. Exportar crea un ZIP con el índice sin rutas y las imágenes; importar lo comprueba antes de usarlo.
- **Fuentes de un personaje, centradas y por tipo:** primero las webs (Universo Marvel, Wikipedia, ComicVine) y, tras una línea, tus libros (Handbook y juego de rol; solo si los has añadido).
- **Tu imagen y el PDF encabezan las fichas del juego de rol:** puedes poner una imagen tuya a cada personaje y a cada forma (sin la suya, una forma enseña la principal), desde la ficha o arrastrando el archivo. Las páginas ya no alargan la ficha: su miniatura, con cuántas son, las abre todas en la ventana grande. Las imágenes se copian a `rpg-images/` en tu carpeta de datos y van en las copias de seguridad.
- **Fichas del juego de rol corregidas:** el índice de tus libros (`rpg.json`) puede llevar en cada ficha su versión corregida, que se enseña en lugar de lo leído. Si trae también la versión en español, se ve directamente en español, con el original a un clic y sin necesidad de traducir. Se conserva al añadir o quitar libros, se reconoce por el nombre del PDF, su tamaño y las páginas (no se aplica a otro archivo) y va en las copias de seguridad.
- **Varias formas de un personaje en las fichas del juego de rol:** las tablas de varias columnas (Thor: «Original», «Hela-Cursed»…) y los bloques que las acompañan se leen por separado y se eligen en «Forma», cada una con su gráfico, sus datos y la comprobación de sus sumas. «Comparar con» superpone otra en línea discontinua y pone en la tabla los datos en que difieren. Tus correcciones son de cada forma.
- **Ventana grande de las páginas de tus libros:** las páginas salen juntas, una debajo de otra y abiertas por la que pulsas (en el Handbook, la lámina por un lado y las páginas de datos por otro). Se recorren con la rueda, arrastrando o con las teclas, y Mayús + rueda amplía o reduce hacia donde apunta el ratón. La ventana toma la forma de lo que enseña: la página que abres se ve entera, sin huecos (una lámina apaisada, en una ventana ancha).
- **El nivel de cada punta del gráfico**, sobre el color que le toca en la leyenda.
- **GCstar junto a «Ficha en uso»:** debajo, una franja azul dice si el cómic está ya en tu colección y tiene «Transferir a GCstar», apagado y desactivado si ya lo está, si no hay ningún cómic abierto o si no has indicado tu colección en Ajustes.
- **Textos del juego de rol mejor presentados:** los poderes salen en una tabla, con el nombre de cada uno junto a su descripción, y los demás apartados en recuadros, cada uno bajo su rótulo plegable.
- **Cada ficha de tus libros se lee una sola vez:** lo leído de una ficha del Handbook o del juego de rol se guarda en tu equipo la primera vez que la abres y se reutiliza también al volver a abrir la aplicación. Solo se vuelve a leer si cambia el archivo del libro o si una versión nueva cambia cómo se lee. Una lectura que falla o queda a medias no se guarda.
- **Pestaña «ComicVine» en las fichas de personaje**, y «Buscar en ComicVine» en el buscador de personajes, para los que no salen en tus libros. Se consulta solo al pulsarla, con tu clave. Si más de un personaje de Marvel se llama así (o lo tiene de alias), eliges en una lista con imagen, nombre real y apariciones, y tu elección se recuerda; puedes ver las demás editoriales y buscar con otro nombre (en inglés). La ficha trae imagen, datos, resumen, poderes y la historia, en apartados plegados, con el enlace a la original. Con la aplicación en español, un solo botón traduce toda la ficha con tu asistente cuando lo pides, por partes y en orden de lectura, con las partes que lleva, el tiempo transcurrido y «Detener»; cada parte se guarda en tu equipo según llega (al volver a pulsar sigue por donde iba) y el original queda a un clic. Las copias de seguridad incluyen tus elecciones y traducciones.
- **Gráfico de estrella, traducción y correcciones en las fichas del juego de rol:** las siete características se dibujan en un gráfico con un anillo por rango, coloreado por franjas con los mismos colores que la leyenda y las tablas (y, como leyenda, una tabla con el color y el alcance de cada nivel); lo que no se pudo leer se marca con «?», no como cero. Con la aplicación en español, «Traducir con Uatu» (o el nombre que le pongas) traduce los datos y textos de ese personaje, solo cuando lo pulsas, y las banderas vuelven al original. «Editar» corrige características, salud, karma y textos; tus correcciones se guardan aparte, mandan sobre lo leído y traducido, entran en las copias de seguridad y se pueden quitar.
- **Las fichas del juego de rol, en tablas:** las características con su nivel en el idioma de la aplicación (Endeble, Pobre, Típico, Bueno, Excelente, Notable, Increíble, Asombroso, Monstruoso, Sobrenatural), salud, karma, recursos y popularidad, los datos personales y, por apartados, poderes, talentos, contactos, interpretación e historia (en inglés). Las sumas de salud y karma se comprueban y se avisa para revisar si no cuadran; si una sola cifra se leyó mal y la suma pide la de su rango, se corrige y se marca. En las fichas de grupo se elige el personaje; si no se pueden separar con seguridad, se enseñan solo las páginas.
- **Buscador de personajes:** el botón «Personajes», junto a «Buscar fuera», abre en el panel un campo que busca mientras escribes en tu Handbook, en tus libros del juego de rol y en el índice de personajes de Universo Marvel guardado, y marca con su icono en cuáles está cada uno. Al elegirlo se abre su ficha con las pestañas de siempre, haya o no un cómic abierto, y «Volver» regresa al buscador. Si no has añadido el Handbook o los libros del juego de rol, lo avisa y lleva a Ajustes. Buscar no usa internet: el índice de Universo Marvel y Wikipedia solo se consultan si los pulsas.
- **Tus Gamer's Handbook del juego de rol de Marvel (TSR) en las fichas de personaje:** añade tus PDF en Ajustes → Fuentes de datos y la aplicación crea en tu equipo un índice a partir de la hoja «Contents» de cada libro (unos segundos por libro; necesita `poppler-utils`, ahora recomendado por el paquete, y `tesseract-ocr`). Los personajes ganan la pestaña «Juego de rol», con sus páginas tal cual (arriba), de qué libro salen y ampliables. Solo se abre sola si el nombre coincide; si no (o si se leyó con alguna errata), eliges la ficha y se recuerda. La aplicación no trae nada de los libros ni modifica tus archivos.
- **Panel de tus archivos:** al pulsar un resultado de «Mi colección», a la derecha sale tu serie (qué números tienes, cuáles faltan y cuáles se repiten, según la última indexación) y ese archivo: formato, páginas, tamaño, qué le falta a su ComicInfo.xml y si está en GCstar. Cada número que tienes enseña sus datos sin abrirlo; «Abrir este cómic» lo abre. No consulta internet ni modifica nada.
- **«✓ Ficha en uso» y «Completar metadatos» en el panel:** se ve qué ficha usará «Catalogar» y desde ella se abre la ventana de metadatos las veces que haga falta, para completar alternando entre fuentes. No se escribe nada hasta confirmarlo.
- **Icono propio para el Handbook** (un libro abierto con una figura y sus datos, dibujo de la aplicación, no arte de Marvel): en su recuadro de Ajustes, al pie de sus fichas y en los créditos, donde ahora figura.
- **Tu Official Handbook of the Marvel Universe en las fichas de personaje:** añade tus volúmenes en Ajustes → Fuentes de datos y la aplicación crea en tu equipo un índice leyendo el nombre de cada página (con `tesseract-ocr`, ahora recomendado por el paquete). Los personajes tienen una pestaña «Handbook» con su lámina (derecha) y sus páginas de datos, que se amplían al pulsarlas. Bajo la lámina, la ficha con nuestro diseño: una tabla por apartado del libro (en inglés), leída de la página, que queda debajo para comprobarla. Con la aplicación en español, los apartados, las etiquetas y los valores comunes salen ya traducidos, y la altura y el peso en el sistema métrico (calculados por la aplicación), sin consultar nada; con OpenCode, «Traducir con Uatu» (o el nombre que le pongas) pide el resto solo cuando lo pulsas, en una sesión aparte y sin personalidad. La traducción se guarda en tu equipo y puedes volver al original. En Ajustes → Asistente puedes elegir un «Modelo para traducir» distinto del del panel. Con «Editar» corriges a mano cualquier dato de la ficha en español; tus correcciones se guardan aparte, mandan sobre lo automático y no se pierden al volver a traducir. Solo se abre sola si el nombre coincide; si no, eliges la ficha y se recuerda. La aplicación no trae nada del libro ni modifica tus archivos.
- **Nombre y personalidad del asistente:** en Ajustes puedes llamarlo como quieras (el nombre sale en los botones, el panel y su estado), elegir una imagen propia como icono y describir una personalidad para que responda haciéndole guiños, para acompañar al fondo que elijas. Se envía con el primer mensaje; los datos del cómic deben seguir siendo rigurosos. Sin nada puesto, sigue siendo Uatu. El título del panel es solo el nombre, sin «(asistente de IA)». Desde el asistente, «Volver a la ficha» regresa a lo que enseñaba el panel sin cerrar la conversación.
- **Preguntar en Claude o ChatGPT:** una flecha junto a «Preguntar a Uatu» usa el chat de tu suscripción con sus aplicaciones de escritorio, si están instaladas. Se abre un chat con el mensaje ya escrito y la portada queda copiada para pegarla; una barra permite volver a copiar el mensaje o la portada. El mensaje lleva los campos rellenos y los primeros candidatos. La aplicación no pega, envía ni lee nada.
- **Panel de Uatu para OpenCode:** la conversación va en la propia ventana (por Agent Client Protocol), sin terminal: respuesta con formato según llega (tablas incluidas), herramientas que usa, permisos con las opciones que ofrezca el agente (la aplicación no aprueba, rechaza ni filtra nada: manda su configuración), «Detener», preguntas de seguimiento y selector de modelo, que se recuerda. La portada no se envía hasta que el modelo previsto está puesto. Fondo opcional elegible en Ajustes (arte ASCII o imagen) con su opacidad. El buscador del selector de modelo encuentra el texto en cualquier parte del identificador (con GTK 4.12 o posterior).
- **Marca «✓ En GCstar»** debajo de la portada, nada más abrir el cómic, y en los resultados de «Mi colección» que ya están en tu colección de GCstar, y «Transferir a GCstar…» pasa a «Ya está en GCstar», desactivado, para ese archivo: se sabe sin intentarlo. La transferencia comprueba además de forma explícita que no se repita (antes solo fallaba de rebote cuando la imagen de la portada ya existía).
- **Panel propio para GCD:** las series muestran sus números desde el índice local (por tramos si son largas) y cada número, su ficha con los datos y, cuando GCD los tiene anotados, la portada, las historias y sus créditos. No pide nada a la red; la portada y las galerías se ven en comics.org con un botón. Al pie, la fuente y su licencia (CC BY-SA 4.0).
- **Personajes en Wikipedia:** todos los nombres de personajes son pulsables. Se respetan los enlaces que pone la propia web, que dicen de qué versión del personaje se trata. Si tienen ficha en Universo Marvel, se abre con dos pestañas, «Universo Marvel» y «Wikipedia»; si no, se busca directamente en la Wikipedia en español. La ficha va ordenada: barra fija para volver y cambiar de fuente, nombre, imagen junto a los datos, el aviso de la web y las secciones. De Wikipedia se muestran, con el mismo orden, los datos y la imagen de su ficha lateral, la introducción y las secciones plegadas, sin referencias ni tablas, con el enlace al artículo y su licencia (CC BY-SA 4.0). Solo se abre directamente si el artículo trata claramente de ese nombre; si no, se ofrece elegir. Nada se consulta hasta pulsar.
- **Errores del panel más claros:** si la web enlaza una página que no existe (404), se dice así; si no responde a tiempo, también. El detalle técnico sale al pasar el ratón.
- **Panel propio para Universo Marvel y Tebeosfera:** al elegir una colección se ven sus números (por tablas o por tramos si es larga) y, al pulsar uno, su ficha con la portada y sus datos, sin navegar por la web. Permite volver a la colección, pasar al número anterior o siguiente y usar la ficha. En Tebeosfera los números salen del índice local, sin pedir nada a la web; cada ficha se pide una sola vez. En las fichas de Universo Marvel, cada original USA tiene su pestaña, en una fila aparte de la edición española y las dos rotuladas con su bandera; cada una se descarga solo al abrirla, con los personajes de cada historia y las ediciones españolas que la publican. Los personajes que tienen ficha en la web se abren en el panel (si hay varias, se elige), con el aviso de la propia web sobre su autoría. La fuente se reconoce con el icono de su web y su etiqueta de color, fijos al pie del panel y enlazados a ella (también en la ficha de ComicVine). «Abrir en el navegador» sigue enseñando la web, y si el lector falla se puede reintentar o ver la web en el panel.

### Cambiado

- **La aplicación pasa a llamarse Gnometeca** (antes, Comic Identify): ya no es solo un identificador de cómics, sino un vademécum de personajes. Cambian el paquete y la orden (`gnometeca`), el módulo, el identificador de la aplicación, el icono y las carpetas del usuario. La primera vez que arranca, mueve `~/.config`, `~/.local/share` y `~/.cache` de `comic-identify` a `gnometeca` (sin copiar nada: tus índices, fichas, imágenes y clave siguen siendo los mismos archivos; si la carpeta nueva ya existe, no mezcla nada). Las copias de seguridad hechas con el nombre antiguo se siguen listando y restaurando. El paquete nuevo sustituye al antiguo (`Replaces`/`Conflicts: comic-identify`). La orden `comic-identify` desaparece.
- **Enlaces sin flechas:** se reconocen por su color, sin «↗» ni «→» detrás.
- **GCstar, con su icono:** la marca «✓ En GCstar» (bajo la portada y en los resultados de «Mi colección») es ahora el icono de GCstar en un solo color, con la explicación al pasar el ratón, y «Transferir a GCstar…» lo lleva también. En los créditos se cita a su autor.
- **Ficha del Handbook:** el cambio entre la traducción y el original son dos banderas (🇪🇸 y 🇺🇸), con «Editar» a su lado, con su icono.
- **El asistente usa solo OpenCode, siempre en el panel de la aplicación:** desaparecen el comando configurable (Claude Code, Codex…) y el terminal embebido, y el paquete ya no recomienda `gir1.2-vte-3.91`. En Ajustes → Asistente se explica qué se necesita, el botón «Probar» comprueba que OpenCode responde y cuántos modelos ofrece (sin enviar ningún mensaje) y, si no se encuentra, se dice también en el panel. El mensaje que se envía sigue siendo editable. «Preguntar en Claude» y «en ChatGPT» no cambian.
- **Ajustes → Asistente, más limpio:** el fondo del panel tiene su propio recuadro y enseña solo el nombre del archivo (la ruta, al pasar el ratón), y las explicaciones del fondo y del mensaje pasan a su botón de información.
- **Ajustes del asistente:** vista previa del fondo, tal como se verá en el panel y al momento al cambiar el archivo o la opacidad.
- **Originales agrupados por serie:** en las fichas de Universo Marvel, cada serie aparece una vez con un botón por número, para verlos todos de un vistazo sin que las pestañas se salgan del panel. Los que no llevan número van al final con su nombre, los ya abiertos quedan marcados y, si hay muchos, la lista se desplaza.
- **Ajustes, por secciones:** un menú lateral con General (tema e idioma), Fuentes de datos, Asistente (aspecto y personalidad, y conexión), Colección (GCstar y deshacer), Copias de seguridad y Créditos. Cada apartado va en su recuadro, con una línea que dice para qué es y la explicación completa tras el botón ⓘ. Wikipedia figura ya en Fuentes de datos y en Créditos.
- **Fichas del panel derecho en tablas:** en las de cómics (Universo Marvel, Tebeosfera y GCD), los datos junto a la portada, cada uno con su etiqueta, y una tabla por historia o apartado con sus créditos, enlaces y personajes. En Tebeosfera, que da muchos más datos, junto a la portada van solo los principales y el resto en «Datos de la edición». En las de personajes (Universo Marvel y Wikipedia) y en la de ComicVine, sus datos en la misma tabla; en las de personajes, la imagen va arriba y la tabla a todo el ancho. «Abrir en el navegador» pasa a ser un icono en la cabecera del panel.
- **Columna de la portada:** el ComicInfo.xml se muestra como una ficha en forma de tabla, con más altura, y el resumen y las notas en su propia pestaña. Las páginas y «Extraer portada» quedan en una sola línea discreta bajo la portada (anterior y siguiente, y un icono para extraerla); para ir a la primera o a la última se usa la ventana grande (doble clic).
- **«Preguntar a la IA» pasa a llamarse «Preguntar a Uatu»**, con un icono propio. Abre tu asistente de IA.
- **Ventana de metadatos reorganizada** en pestañas «General», «Créditos» y «Contenido» (y «Archivos» al etiquetar una carpeta). Con un solo archivo, número, título y resumen van en el formulario, con el resumen a varias líneas. Los campos que se van a escribir se marcan como nuevos o como cambios, con el valor anterior al pasar el ratón, y se avisa de los que cambian sin tener campo a la vista. La categoría es una lista y las explicaciones quedan tras un botón. Lo que se escribe no cambia.
- **Cabecera de los metadatos:** «ComicInfo.xml» pasa a ser un rótulo discreto con una línea encima, y «Eliminar datos» es un icono de papelera a la derecha, que solo aparece si el archivo tiene `ComicInfo.xml` y **ahora pide confirmación**.
- **Universo Marvel sin publicidad en el panel:** se bloquean Google AdSense y su aviso de consentimiento, que tapaban la ficha, y la web se consulta sin cookies, como Tebeosfera. «Abrir en el navegador» la enseña tal cual.
- **Logotipos de editorial con fondo claro**, para que los oscuros se lean en el tema oscuro.
- **Línea de estado más corta:** tras una búsqueda muestra, atenuado, cuántos resultados da cada fuente; las indicaciones sobre ComicVine y la ficha salen al pasar el ratón. Los avisos y errores se ven como antes.
- **Panel del `ComicInfo.xml` más legible:** las direcciones se muestran como enlaces cortos sobre el texto que las precede (o sobre el dominio), con la dirección completa al pasar el ratón; los valores largos o de varias líneas van debajo de su etiqueta, a todo el ancho. El archivo no cambia.
- **Cabecera compacta en ese panel:** la serie, el número (con el total) y el volumen van en una línea, y el sello (con la editorial entre paréntesis) y la fecha en otra.
- **Pestaña «Identificar» menos recargada:** las dos opciones de normalizar, las dos de metadatos y «Transferir a GCstar…» pasan a un menú «Catalogar»; editorial y año se despliegan con el botón «Filtros», que cuenta los que están en uso; «Limpiar» sube a la barra superior y pierde el color verde; «Eliminar datos» pierde el rojo; «Buscar en otras webs» y «Comprar» se unen en un solo menú, «Buscar fuera», con las pestañas «Información» y «Comprar» y la casilla de editorial y año común, junto al botón de ComicVine.
- **Resultados en dos líneas:** el parecido (o la marca «Serie», «Número suelto» o «Código de barras») va junto al título, con la explicación al pasar el ratón; la segunda línea se recorta si no cabe; en «Mi colección» muestra solo la carpeta (la ruta entera, al pasar el ratón) y «Abrir carpeta» queda como botón de icono.

## [0.45.0] - 2026-11-25

### Corregido

- **Transferir a GCstar:** si la portada ya existía en la carpeta de imágenes (u otro error de archivo interrumpía la transferencia), el diálogo se quedaba con los botones desactivados y sin ningún mensaje. Ahora muestra el error en rojo y permite reintentar.
- **Universo Marvel:** un precio con dos monedas, como «395 ptas. - 2,37 €», se guardaba como Formato en lugar de como precio. Ahora se reconoce como precio y se toma el importe en euros. Las fichas ya guardadas se releen con el lector nuevo; los archivos que ya tengan ese valor en el campo Formato hay que corregirlos a mano (borrándolo en el diálogo de metadatos).

### Cambiado

- **`gui.py` se reparte en módulos** (#20): el archivo de 3.495 líneas, con toda la interfaz dentro de `run_gui()`, pasa a un módulo por pantalla en `src/comic_identify/ui/` (`identify`, `viewer`, `normalizers`, `gcstar`, `metadata`, `assistant`, `preview`, `results`, `library`, `settings` y `backup`, como mixins de `Window`), más `constants.py`, `widgets.py` y `window.py`. `gui.py` conserva solo `run_gui()`. `_settings_page` e `_identify_page` se trocean en métodos por sección. Es una reorganización interna, sin cambios de comportamiento; un test nuevo comprueba que cada método que usa la ventana existe.

## [0.44.3] - 2026-11-24

### Corregido

- **Tildes flotantes** (#24): con IBus 1.5.29 y GTK4 la tilde quedaba como pre-edición en los campos de texto. Si la sesión usa `GTK_IM_MODULE=ibus`, la aplicación usa el método de entrada integrado de GTK (`simple`); dentro de la aplicación se pierden los motores de IBus que componen caracteres (japonés, chino, coreano…)

### Cambiado

- **Documentos en doble idioma:** `CONTRIBUTING`, `PRIVACY`, `README`, `SECURITY` y `SUPPORT` pasan a ser un único fichero con español e inglés (como `CODE_OF_CONDUCT.md`) y desaparecen sus versiones `.en.md`. En el README, el logotipo y los badges van una sola vez.
- El logotipo (`comic-identify.svg`) pasa de la raíz del repositorio a `src/comic_identify/assets/`, como en Bloguero y GnoMilestone: cambian las rutas del README, de `build-deb.sh` y de `pyproject.toml` (`package-data`). El «Acerca de» lo encuentra también al ejecutar desde el código fuente sin depender de la raíz.

## [0.44.2] - 2026-10-05

### Cambiado
- El CD ya no construye el `.deb` por segunda vez: la release publica el mismo `.deb` que el CI construyó y pasó por lintian (artefacto `comic-identify-deb`)
- El identificador de la aplicación (`Gtk.Application`) pasa de `com.example.ComicIdentify`, un valor de ejemplo, a `io.github.seguidodoblado.ComicIdentify`, un identificador real con la forma que exige Flathub; no cambia ningún dato guardado

## [0.44.1] - 2026-10-04

### Changed
- Las pestañas «Identificar», «Mi colección» y «Ajustes» llevan un icono del tema del sistema, junto al texto
- La ventana «Acerca de» sigue el estándar de los demás proyectos: licencia GPL-3.0 o posterior (la declara también `debian/copyright`, como GPL-3+) predefinida de GTK (`GPL_3_0`) en lugar de un texto propio, correo del autor como enlace y créditos de traducción (`translator-credits`, en `po/en.po`)

## [0.44.0] - 2026-10-04

### Added
- **Interfaz en español e inglés** (#9): toda la interfaz, los avisos y los mensajes de error pasan por `gettext`. El idioma fuente es el español y el catálogo inglés está en `po/en.po` (590 mensajes); se elige en **Ajustes** (Sistema, Español o English; reinicia la aplicación conservando el cómic abierto) o, con «Sistema», por el idioma del escritorio o `$LANGUAGE`. Los catálogos se compilan al empaquetar y en el CI, y no se versionan; ver `po/README.md`. No se traduce lo que es dato o clave (campos de `ComicInfo.xml`, variables del patrón de nombres, nombres de fuentes y tiendas, valores que se escriben en los archivos)

### Changed
- **El despliegue (CD) solo corre si el CI está en verde**: `cd.yml` llama a `ci.yml` como workflow reutilizable (`workflow_call`) y la release depende de él (`needs: ci`), de modo que una etiqueta con tests, ruff o lintian en rojo no genera borrador
- El estado de cada serie y el filtro de la lista de series ya no dependen del texto traducido: usan claves estables (`SeriesReport.status_key`), y el aviso de metadatos se pinta como advertencia por una marca, no buscando palabras en el texto

## [0.43.1] - 2026-10-04

### Changed
- La interfaz gráfica pasa a vivir en el paquete `comic_identify.ui`: `gui.py`, `theming.py`, `icons.py`, `logos.py` y `webfilter.py` se mueven a `src/comic_identify/ui/`, como en Bloguero. Es una reorganización interna, sin cambios de comportamiento

## [0.43.0] - 2026-10-03

### Added
- **API pública de GCD como último recurso en «Usar esta ficha»** (#12): si el número de la ficha abierta no está en
  el índice local importado, se consulta la API pública de comics.org (ficha, serie y editorial; con pausa entre
  peticiones) para rellenar los mismos metadatos que ya daba el índice local. No sustituye la búsqueda por texto
  (la API no la permite) ni trae la portada (sigue bloqueada por Cloudflare).

## [0.42.0] - 2026-10-02

### Added
- **Tema del sistema**: en Ajustes, junto a Claro y Oscuro, un tercer botón «Sistema» que sigue el tema claro/oscuro
  del escritorio en vez de fijar uno elegido.

### Fixed
- **Aclaración sobre la 0.40.0**: el aviso de consentimiento de cookies de Universo Marvel no quedó resuelto con aquella
  versión (dejar de bloquearle las cookies no bastó). Sigue siendo un problema conocido.

## [0.41.3] - 2026-10-02

### Added
- **Despliegue automático de la release (CD)**: nuevo workflow `cd.yml` de GitHub Actions que, al subir una etiqueta
  `vX.Y.Z`, comprueba que coincide con `debian/changelog`, construye el `.deb`, le pasa lintian y deja la release en
  **borrador** con el `.deb` adjunto, las notas de `debian/changelog`, las notas autogeneradas de GitHub y el SHA-256.
  La release se revisa y se publica a mano desde GitHub.
- Insignias de la métrica de tiempo de programación (CodeTime y WakaTime) en los README.

## [0.41.2] - 2026-10-02

Incluye también los cambios de empaquetado de la revisión 0.41.1-1ubuntu1 (más abajo).

### Fixed
- **La primera petición a Universo Marvel y a Tebeosfera ya no espera de más en un equipo recién arrancado.** El marcador de
  «aún no hubo petición» valía `0.0` y se comparaba con `time.monotonic()`, que cuenta desde el arranque: con menos
  segundos de uptime que el intervalo entre peticiones (1,5 s), la primera esperaba sin necesidad. Ahora vale `-inf`. En uso
  normal apenas se notaba; hacía intermitente un test del CI en máquinas recién arrancadas.

### Added
- Un test por módulo para ese caso (primera petición sin espera con el reloj «joven», segunda con la espera debida).

## [0.41.1-1ubuntu1] - 2026-10-02

Revisión solo de empaquetado: el código de la aplicación no cambia.

### Changed
- **El `.deb` pasa lintian sin errores, avisos ni notas.** Incluye `copyright` y `changelog.Debian.gz`, páginas de manual en
  inglés y en español (`man comic-identify`), `Keywords` en la entrada de escritorio y una única categoría (`Graphics`).
- **La aplicación se instala en `/usr/share/comic-identify`** en lugar de `/opt/comic-identify`.
- **Los permisos del paquete son fijos** (755 en directorios, 644 en ficheros) y ya no dependen de la `umask` de quien lo construye.

### Added
- **Workflow de CI** (`.github/workflows/ci.yml`): `ruff` y `pytest`, y construcción del `.deb` con lintian, que falla ante errores.
- Insignias de estado en los README, en español e inglés.

## [0.41.1] - 2026-10-01

### Changed
- **El README se ha simplificado y ahora tiene versión en inglés** (`README.en.md`), con una captura de pantalla y enlaces
  a Universo Marvel y Tebeosfera en «Datos de terceros»; se añade el crédito a Comic Vine y se quitan las comprobaciones
  que estaban duplicadas.
- **El `.deb` toma su versión de `debian/changelog`** (ahora versionado en el repositorio) en lugar de `pyproject.toml`;
  `build-deb.sh` se niega a construir si la versión del changelog, la de `pyproject.toml` y la de `__init__.py` no coinciden.

## [0.41.0] - 2026-09-29

### Fixed
- **GCD dejaba de pasar la comprobación «no soy un robot» de Cloudflare** desde la 0.39.0: el panel se identificaba como
  un Chrome normal para evitar avisos de consentimiento en Universo Marvel, pero un WebKit de verdad que dice ser Chrome
  resulta más sospechoso para Cloudflare que uno sincero. Se deshace: el panel vuelve al User-Agent de fábrica de WebKit.
- **El logotipo de una editorial sin el suyo propio podía colarse en una con logotipo automático** si compartían una
  palabra: «Planeta Comic» (`planeta-comic.png`) se ponía por error en las filas de «Planeta DeAgostini», que no tiene
  archivo propio, porque «planeta» es una palabra de las dos. La búsqueda por palabras (pensada para Tebeosfera, que
  antes de consultar una ficha solo trae un trozo del nombre) ya no se usa para las 8 editoriales con logotipo
  automático, que tienen su nombre corto exacto y no lo necesitan.

## [0.40.0] - 2026-09-29

### Fixed
- **El aviso de consentimiento de Universo Marvel seguía saliendo en cada ficha pese al arreglo de la 0.39.0**: la causa
  real era que, desde la 0.34.0, se le bloqueaban todas las cookies por error; a quien la Unión Europea le exige ese
  aviso, la web necesita una cookie para recordar que ya lo aceptó, y al bloquearla nunca podía recordarlo. Ahora ya no
  se le bloquean las cookies a Universo Marvel (solo a Tebeosfera, donde además se bloquea su publicidad); siguen sin
  guardarse en disco, solo mientras la aplicación está abierta.

## [0.39.0] - 2026-09-29

### Fixed
- **Avisos de consentimiento de cookies innecesarios en el panel de Universo Marvel**: el panel se identificaba con el
  User-Agent por defecto de WebKit, que dice «Safari Version/60.5» (una versión que no existe: fallo antiguo y conocido
  de esa librería). Algunas webs con publicidad no lo reconocen como un navegador real y muestran su aviso de
  consentimiento completo cada vez, cosa que un Chrome o Firefox normal no ve. El panel ahora se identifica como un
  Chrome de escritorio normal; las peticiones automáticas siguen identificándose como `comic-identify`.

## [0.38.0] - 2026-09-28

### Fixed
- **El botón «Eliminar datos» ensanchaba la ventana**: quedaba pegado al borde derecho de la columna de la portada en vez
  de junto al texto «ComicInfo.xml», y con datos largos podía desplazarlo todo. Ahora va justo al lado del texto y los
  datos largos se ajustan con el propio scroll de esa columna.

## [0.37.0] - 2026-09-28

### Added
- **Botón «Eliminar datos» en ComicInfo.xml**: quita el ComicInfo.xml entero del archivo abierto (no campo a campo, para
  empezar de cero), junto a la etiqueta de esa sección; solo se activa si el archivo ya tiene uno. Es una escritura de
  metadatos más: se anota en el mismo registro y se deshace igual con «Deshacer» en Ajustes.
- **Editorial Ivrea** entre las webs de compra (grupo Editorial, junto a Panini): busca en La Comiquería, su tienda
  oficial (su propia web no tiene precio ni ficha por tomo, así que no sirve como fuente de metadatos: ver más abajo).

### Removed
- **Zona Negativa** de «Buscar en otras webs»: nunca daba buenos resultados.

## [0.36.0] - 2026-09-28

### Added
- **«Usar esta ficha» también en GCD**: al navegar por comics.org dentro del panel hasta la ficha de otro ejemplar, aparece
  el botón y lo convierte en el resultado elegido, con sus datos; al ser un índice local no hace falta ninguna consulta,
  se resuelve al momento (a diferencia de Universo Marvel y Tebeosfera, que sí piden su ficha).

## [0.35.0] - 2026-09-28

### Fixed
- **El logotipo del usuario no salía en las series de Tebeosfera sin resolver** (antes de escribir el número y consultar su
  ficha): Tebeosfera solo trae el trozo de editorial de la dirección de la serie («Surco»), no el nombre completo que dan
  GCD o Universo Marvel («Ediciones Surco»), y no encontraba el archivo guardado con ese nombre. Ahora, si no hay un archivo
  con el nombre exacto, se busca uno cuyas palabras coincidan con las del nombre (en cualquier sentido), así que sirve el
  mismo archivo venga el nombre de donde venga.

## [0.34.0] - 2026-09-28

### Changed
- **Sin cookies en el panel web**: Universo Marvel no deja ninguna, a Tebeosfera se le bloquean todas y GCD deja solo
  `cf_clearance`, la de la comprobación anti-robots de Cloudflare (sin ella la página se queda en «Un momento…», lo he
  comprobado), que ya solo vive en memoria y se pierde al cerrar la aplicación. Se revierte el guardado de cookies en disco de
  la 0.33.0 (`cookies.sqlite`, que además se borra al arrancar) y se quita de GCD la medición de visitas de Cloudflare.

## [0.33.0] - 2026-09-28

### Changed
- **Fichas de Tebeosfera más ligeras y sin avisos de cookies**: el panel bloquea los servicios de medición y publicidad de
  terceros que cargaba cada ficha (Google Tag Manager, Analytics y publicidad de Google, Ahrefs, Tailwind por CDN) y las
  imágenes de anuncios propios de la web. Una ficha pasa de ~6 MB y 109 peticiones a ~1,3 MB, ya no deja cookies de
  seguimiento y no muestra su aviso de cookies. Solo afecta a las páginas de Tebeosfera.

### Fixed
- **Las cookies del panel web no se guardaban en disco** (en contra de lo que decía el código): había que volver a aceptar
  avisos de cookies y a pasar la comprobación de Cloudflare de GCD en cada arranque. Ahora se guardan (`cookies.sqlite`).

## [0.32.0] - 2026-09-28

### Changed
- **Créditos**: Ajustes y «Acerca de…» reconocen ahora a Universo Marvel y a Tebeosfera, con su icono, qué aportan y su enlace, igual
  que a Comic Vine y GCD (la presentación pasa de «dos» a «cuatro comunidades de colaboradores»).

## [0.31.0] - 2026-09-28

### Added
- **Universo Marvel con todas sus editoriales**: además de Forum/Planeta, Panini y Vértice, el índice recoge Bruguera y otras
  27 (Manhattan, Ferma, Laida, Novaro, Montena, Distrinovel, Surco, Rasgos, Zinco, Norma, Vid, Sword Studio, Dolmen, Kraken, ECC,
  Diábolo, Ediciones Recreativas, Dronte, Toutain, Nueva Frontera, Ediprint, Hitpress, Editorial Valenciana, Ediciones B, Yermo,
  Cartem y Producciones Editoriales), cada una con su editorial tal como la nombra la web. **Hay que volver a descargar el
  índice** (Ajustes: 31 peticiones, casi un minuto); las fichas ya consultadas no se pierden.

## [0.30.0] - 2026-09-28

### Changed
- **Orden de los resultados**: tu colección siempre primero y, después, Tebeosfera, Universo Marvel y GCD (antes GCD iba
  delante). Con una portada abierta, tu colección y el código de barras exacto van primero y luego el parecido de portada.

### Added
- **Tebeosfera** como nueva fuente, con todas las editoriales y épocas y el mismo funcionamiento que Universo Marvel:
  índice local (Ajustes → «Descargar el índice de Tebeosfera»: ~13 peticiones a sus sitemaps públicos, unas 44.000 colecciones
  y ~490.000 números), sugerencias al escribir con chip naranja e icono, ficha del ejemplar al elegir una colección con su
  número (o «Usar esta ficha» al navegar por la web en el panel), portada con su **parecido con la tuya**, barra de progreso,
  logotipo de la editorial, copia de seguridad del índice y ficha en el panel derecho.
- Sus metadatos: año, mes y día, total, editorial y sello, idioma, formato, web, **todos los créditos** (guion, lápiz, tinta,
  color, rotulación, portada, traducción, edición), género, sagas como personajes, título, ISBN/EAN, Blanco y negro y, en las
  Notas, los datos de la edición, las ediciones relacionadas y el texto de la ficha. El coste (pesetas convertidas) y el ISBN
  llegan a «Transferir a GCstar…».
- Si el número escrito no existe en una colección, se ofrecen los más cercanos para elegir.

## [0.29.0] - 2026-09-28

### Added
- **Transferir a GCstar**: la traducción y la edición del ComicInfo.xml (GCstar no tiene campos para ellas) van al final del
  comentario, como «Traducción: …» y «Edición: …», solo si hay dato.
- **Transferir a GCstar**: el `BlackAndWhite` del ComicInfo.xml pasa a las **etiquetas** de GCstar: «Color» (No) o «B&N» (Yes),
  escritas con el mismo formato que usa el propio GCstar (`<tags><line><col>…</col></line></tags>`, comprobado con un item
  creado por él). Sin dato, sin etiqueta.

## [0.28.0] - 2026-09-28

### Added
- **Comprar → Todas**: abre la búsqueda del ejemplar en las ocho tiendas a la vez, cada una en su pestaña, como el «Todas»
  de «Buscar en otras webs».
- **Usar esta ficha**: al navegar por Universo Marvel en el panel derecho hasta la ficha de un ejemplar, aparece ese botón
  y la ficha pasa a ser el resultado elegido, con sus créditos, mes, traducción, portada, etc. (antes, si llegabas a una
  ficha haciendo clic en el panel, el resultado elegido seguía siendo la serie y «Metadatos archivo» no traía sus datos).
- Si una serie lista sus fichas por título y no por número (Amalgam…), al no encontrar el número escrito se ofrecen sus
  fichas (hasta 30) en la lista para elegir una.
- **Blanco y negro** (`BlackAndWhite` de ComicInfo.xml) desde la ficha de Universo Marvel: «Yes» si dice blanco y negro,
  «No» si dice color; se escribe al aplicar los metadatos de un solo archivo.

## [0.27.0] - 2026-09-28

### Added
- **Créditos, género, personajes y más de GCD en los metadatos**: el índice de GCD importa ahora las historias de cada número y
  sus créditos (del modelo nuevo de «creadores» del volcado, el que muestra comics.org: el 75 % de las historias tiene
  alguno frente al ~30 % del texto antiguo), y con un resultado de GCD **con número** elegido y un solo archivo,
  «Metadatos archivo…» precarga guion, lápiz, tinta, color, rotulación, edición, traducción y autor de la portada, además del
  género (traducido si se conoce), los personajes, la fecha, la web del número, el código de barras y la sinopsis. Los
  traductores (anotados en GCD como «guion» con la nota «traducción») van a Traducción; una historia sin créditos propios
  hereda los de la original reimpresa; con varias historias, las Notas llevan «Créditos por historia (GCD)». El
  «Coste» de «Transferir a GCstar…» sale de GCD si da el precio en euros o pesetas (convertidas).
- Nuevos campos en el diálogo de Metadatos: **Género**, **Personajes** y **Edición** (`Genre`, `Characters` y `Editor`).
- **Hay que volver a importar el volcado de GCD** (Ajustes; unos 12 segundos) para tener esos datos: el índice pasa de
  ~15 MB a ~40 MB. Un índice de la versión anterior sigue sirviendo para buscar, y Ajustes avisa de que no trae créditos.

## [0.26.3] - 2026-09-28

### Fixed
- **Los logotipos que pones a mano salían enormes y descentrados** (p. ej. uno cuadrado de 900 px salía de unos 80 px de alto
  y desplazado del borde derecho): GTK no reescala bien una imagen grande dentro de un hueco pequeño. Ahora se reducen al
  hueco de las filas (116×24 px, conservando la proporción) y quedan alineados a la derecha como los descargados; vale
  PNG, JPG y SVG de cualquier tamaño, y uno ilegible se ignora (sale la etiqueta con el nombre).

## [0.26.2] - 2026-09-28

### Fixed
- **El panel de WebKit (fichas de GCD y de Universo Marvel) seguía rompiendo el ancho de la pantalla** después de haber usado
  el terminal del asistente: el panel derecho reservaba el ancho de su página más ancha aunque estuviera oculta, y la
  cabecera («Ficha…», «Abrir en el navegador», «Volver al asistente», cerrar) no podía encogerse, así que el mínimo
  de la ventana pasaba de la pantalla (con letra grande, hasta 2081 px en una de 1920) y dejaba de poder maximizarse.
  Ahora solo cuenta la página visible y el título de la cabecera se recorta en vez de ensanchar el panel; probado con un
  gestor de ventanas real, la ventana maximizada y tres tamaños de letra. La corrección de 0.26.1 solo cubría la primera
  apertura del terminal.

### Changed
- **Abrir, arrastrar o pegar un cómic nuevo cierra el panel derecho** si estaba abierto con la ficha (o la sesión de IA) del
  anterior. Solo se cierra cuando el nuevo se ha cargado de verdad: si falla la lectura, el panel se queda como estaba.

## [0.26.1] - 2026-09-28

### Fixed
- **Abrir el asistente de IA (o cualquier panel derecho) sacaba la ventana de la pantalla y le quitaba el maximizar**: el
  panel pedía 760 px fijos y la ventana crecía otros tantos aunque ya estuviera maximizada; con una letra algo mayor,
  la parte izquierda más el panel superaban el ancho de la pantalla y el gestor de ventanas dejaba de permitir
  maximizar. Ahora el panel se adapta al espacio que da la pantalla (con un mínimo de 420 px), la ventana nunca crece más
  que la pantalla y, si está maximizada o a pantalla completa, no se toca su tamaño.

### Changed
- README: descripción del tema claro/oscuro y del ajuste del panel derecho al ancho de la pantalla.

## [0.26.0] - 2026-09-28

### Added
- **Tema claro y oscuro**, con el mismo criterio que Telegraph Writer y Joseflix: en **Ajustes** los botones «Claro» y
  «Oscuro» cambian al tema hermano del que tenga el sistema (conservando el acento: `Mint-Y-Aqua` <-> `Mint-Y-Dark-Aqua`); en
  oscuro se usan los iconos simbólicos y en claro los de color de tu tema de iconos. Se guarda en `config.json`
  (`dark_mode`) y se aplica al arrancar; mientras no elijas, sigue al sistema. Cambiarlo reinicia la aplicación (en
  Cinnamon/Mint no se repinta una ventana ya presentada), conservando el cómic abierto, los campos y la pestaña.
- **Marca de la editorial en todas las filas de GCD**: las que no tienen logotipo propio muestran una etiqueta con su nombre
  (sin «S.A.» ni similares), así que ninguna queda sin marca. Para poner el logotipo de una editorial basta guardar un
  archivo `<editorial>.png` (`.jpg` o `.svg`) en `~/.local/share/comic-identify/logos`; el nombre exacto se ve en la ayuda
  de la etiqueta (p. ej. `ediciones-b.png`). También sirve para cambiar los que se descargan (`forum.png`, `ecc.png`…).

### Changed
- **Etiquetas de fuente en color y con su icono** en cada resultado: GCD en morado, Universo Marvel en rojo y ComicVine
  en verde, con el icono de su web a la izquierda de la etiqueta (las de «Mi colección» siguen como texto discreto).
- **Margen** entre la zona central (campos, botón «Limpiar», lista de resultados y sus logotipos) y el panel de la
  derecha: antes tocaban el borde del panel.

### Added
- **Logotipo de Planeta DeAgostini** en los resultados (GCD y Universo Marvel) cuya editorial es Planeta DeAgostini sin
  sello Forum: sus números de DC, Vértigo o sin sello no llevaban logotipo. Si el sello es Forum sigue saliendo el de Forum.
- **Logotipos de ECC Ediciones, Zinco, Norma Editorial y Bruguera** (las editoriales con más series de España en el índice de
  GCD que aún no tenían logotipo), descargados de la misma web de fichas.

## [0.25.0] - 2026-09-28

### Changed
- El README (y la descripción del paquete `.deb`) se han puesto al día: Universo Marvel, copias de seguridad, Comprar,
  transferencia a GCstar y metadatos ampliados estaban sin documentar o documentados a medias; la sección de Universo Marvel
  se ha reordenado, y se añaden sus limitaciones y el aviso de datos de terceros.

### Added
- **Comprar**: un menú junto a «Buscar en otras webs» que abre en tu navegador la búsqueda del ejemplar (serie, número y
  editorial o sello del resultado elegido o, si no hay, lo escrito en los campos) en Panini, en webs de segunda mano
  (Todocolección, eBay.es, Wallapop, Milanuncios e Iberlibro) y en tiendas (Amazon.es y Casa del Libro). Forum/Planeta y
  Vértice ya no publican, así que sus números solo se encuentran de segunda mano. Sin enlaces de afiliado; usa la misma
  casilla de «Incluir también la editorial y el año».
- **Logotipos de las editoriales** (Forum, Panini y Vértice) en pequeño, a la derecha de cada resultado de Universo
  Marvel y de GCD cuya editorial o sello se reconoce, en un hueco de tamaño fijo. No se incluyen en el paquete (son
  marcas de sus editoriales): se descargan una sola vez de la web de fichas a la caché del usuario
  (`~/.cache/comic-identify/logos`), ya reducidos, y si no se pueden descargar la fila queda sin logotipo y no se
  vuelve a intentar hasta pasada una semana.

## [0.24.0] - 2026-09-28

### Added
- **Sinopsis en el Resumen**: con una ficha de Universo Marvel elegida y un solo archivo, el campo Resumen del archivo
  se precarga con la sinopsis de las historias USA que recoge (la de la ficha del original; muchas no la tienen y
  entonces no se rellena nada). Con varias historias, cada una con su título en un solo párrafo. Si el archivo ya
  tenía un Resumen, no se pisa; de ahí pasa a la sinopsis de GCstar al transferir.
- **Barra de progreso pulsante** en las consultas a Universo Marvel, como la de ComicVine: al elegir una serie con su
  número (ficha y portada), al abrir Metadatos con una ficha elegida (fichas USA) y al descargar el índice en Ajustes.
  Las barras de ComicVine y de Universo Marvel no se pisan si coinciden.

## [0.23.0] - 2026-09-28

### Added
- **Formato**: con una ficha de Universo Marvel elegida, el formato que la ficha indica («Tomo tapa blanda»…, solo lo
  traen algunas) se precarga en un campo nuevo «Formato» del diálogo de Metadatos (`Format` de ComicInfo.xml, con un
  solo archivo) y de ahí en el «Formato» de «Transferir a GCstar…», que sigue ofreciendo los valores que ya usas.
- **Autor de la portada en GCstar**: `CoverArtist` de ComicInfo.xml (que con una ficha de Universo Marvel sale de los
  autores de su portada) se transfiere ahora al campo «Cover Artist» de GCstar (`artist`).
- **Guion, lápiz, tinta y color desde las fichas USA**: con una ficha de Universo Marvel elegida y un solo archivo,
  «Metadatos archivo» consulta la ficha del original USA de cada historia (el enlace «Contenido USA») y precarga esos
  cuatro créditos, sin repetir nombres (el argumento cuenta como guion). De cada ficha USA solo se usan las historias
  que enlazan a la ficha española de tu ejemplar (un número USA trae varias y el español puede recoger solo alguna);
  si no se puede saber cuáles, se usan todas y se avisa. La rotulación y la traducción siguen viniendo de la ficha
  española. Cada ficha USA se descarga una vez (con pausa entre peticiones) y queda en la base local; un enlace roto
  (hay alguno en la web) no impide los demás y se avisa en el diálogo. Si los créditos ya estaban en el archivo, no se
  pisan.
- **Créditos por historia en las Notas**: como un ejemplar puede reunir historias de autores distintos y los campos
  solo admiten una lista por rol, las Notas llevan además, bajo «Contenido USA», un «Créditos por historia (USA)» con
  una línea por historia («Título» (Serie #N): Argumento · Guión · Lápiz · Tinta · Color). Si las Notas ya llevaban un
  bloque de la ficha se refresca en vez de repetirlo; si hay algo escrito a mano debajo, no se toca.
- **Parecido de la portada con la ficha**: al elegir una ficha de Universo Marvel con un cómic abierto, se descarga
  su portada (una petición más, una sola vez), se calcula su huella y se compara con la del archivo, con el mismo
  porcentaje y la misma «Coincidencia probable» que en las sugerencias de ComicVine, más su miniatura en la lista.
  Las portadas se guardan reducidas (500 px) en la base local para no engordarla ni las copias de seguridad.

## [0.22.1] - 2026-09-28

### Fixed
- Con una ficha de Universo Marvel elegida, el campo «Web» de los metadatos (y el «Web» de GCstar al transferir) llevaba
  la página de la **serie**; ahora lleva la de la **ficha del ejemplar**, que es de lo que traen los datos.

## [0.22.0] - 2026-09-28

### Added
- **Universo Marvel** (fichas.universomarvel.com) como fuente local, como GCD: el catálogo de las ediciones españolas
  de Marvel (Forum/Planeta, Panini y Vértice: unas 3.350 series). «Descargar el índice de Universo Marvel», en
  Ajustes, lo baja en tres peticiones espaciadas (unos 4 segundos) y lo guarda en una base local; después las series
  salen en las sugerencias al escribir y al buscar, junto a las de GCD.
- **Fichas de Universo Marvel bajo demanda**: al elegir una serie con el número escrito se consulta solo la ficha de
  ese ejemplar (fecha, precio, páginas, formato, código de barras, rotulación, traducción, autores de la portada,
  historias y enlace al ejemplar USA original) y sale como un candidato con esos datos. Cada página se descarga una
  vez y queda en la base local, con su HTML original para poder releerla sin volver a pedirla si mejora el lector. Las
  series largas que reparten sus números por rangos («1-100», «101-200»…) solo descargan el rango que hace falta.
  Con un candidato de Universo Marvel elegido, **Normalizar nombre** rellena nombre, volumen, bandera 🇪🇸, año,
  sello y editorial, y **Metadatos archivo** añade año, mes, editorial, sello, serie, web y los créditos de la edición
  (rotulación, traducción y portada); con un solo archivo, además, el título del cómic y el código de barras
  (`GTIN`). Esos datos de un solo ejemplar no se ofrecen al etiquetar una carpeta entera.
- **Ejemplares USA y comentarios de la edición en las Notas**: con una ficha de Universo Marvel elegida y un solo
  archivo, las Notas del diálogo de Metadatos llevan, debajo de «Contenido original», el «Contenido USA» (cada
  ejemplar original con el enlace a su ficha) y los «Comentarios de la edición»; de ahí pasan al comentario de GCstar
  al transferir. Si las notas ya tenían algo, se añade debajo sin tocarlo y sin repetirlo. Por eso las Notas pasan a
  ser un campo de varias líneas (con desplazamiento) y la ventana de Metadatos es algo más alta.
- **`PageCount`** en ComicInfo.xml: al escribir metadatos se cuentan las imágenes del propio archivo (no las páginas
  que diga ninguna ficha) y se deja siempre al día; antes no se escribía nunca. Un archivo sin páginas legibles no
  lo recibe.
- **Coste e ISBN en «Transferir a GCstar…»**: dos campos nuevos en el diálogo. Con una ficha de Universo Marvel
  elegida vienen rellenos: el coste en euros (las pesetas se convierten al cambio oficial, 166,386, para no mezclar
  monedas en una misma columna) y el ISBN si la ficha lo trae. El precio no existe en ComicInfo.xml, así que solo se
  conoce por la ficha elegida al transferir (y se puede corregir a mano). El ISBN del `.gcs` ya no se rellena con un
  código de barras que no lo sea (p. ej. el 977… de una revista); en ComicInfo.xml, `GTIN` es el ISBN si la ficha lo
  tiene y, si no, el código de barras.
- **Traducción** en los créditos del diálogo de Metadatos (campo `Translator` de ComicInfo.xml); los créditos pasan a
  tres columnas para ocupar el mismo alto.
- Volver a descargar el índice de Universo Marvel no borra las fichas ya consultadas. Entra en las copias de seguridad.

## [0.21.0] - 2026-09-28

### Added
- **Copias de seguridad y restauración** de los datos de la aplicación (índice de la colección, índice de GCD,
  ajustes y registros de deshacer), en Ajustes: un `.zip` verificado (SHA-256 y comprobación de las bases) por copia.
  Automática al cerrar la aplicación si algo ha cambiado (se conservan las N últimas), manual con «Copiar ahora»
  (nunca se borra sola) y «Restaurar una copia…», que comprueba todo antes de tocar nada y guarda el estado actual
  como copia «antes de restaurar».

### Changed
- El menú «Buscar en otras webs» agrupa las webs en Generalistas, Marvel y DC; «Todas» sigue arriba y abre las nueve.

## [0.20.4] - 2026-09-28

### Changed
- **Transferir a GCStar**: el campo «Publicado por» lleva ahora «Editorial - Sello» en vez de solo la editorial, ya
  que GCstar no tiene campo para el sello y así no se pierde. Si falta uno de los dos, se queda solo el otro.

## [0.20.3] - 2026-09-27

### Added
- **«Todas»** en el menú «Buscar en otras webs»: abre la búsqueda en las 9 webs configuradas de una vez, cada una
  en su propia pestaña del navegador.

## [0.20.2] - 2026-09-27

### Fixed
- **Transferir a GCStar** no llevaba el campo **Web** de ComicInfo.xml (la ficha de GCD, cuando se elige una serie):
  faltaba en el mapeo de campos, ahora se traslada al campo `webPage` de GCstar.

## [0.20.1] - 2026-09-27

### Added
- **Mes y Día** (opcionales) junto a Año en el diálogo de Metadatos: para el caso poco frecuente en que se conozca
  la fecha exacta de la edición y no solo el año. Al transferir a GCStar, la fecha de publicación llevará el día y
  mes si se han rellenado.

## [0.20.0] - 2026-09-27

### Added
- **Barra de progreso al consultar ComicVine**: buscar con número de ejemplar hace varias peticiones seguidas
  (la serie, sus números, la portada de cada candidato) y puede tardar varios segundos; antes había un único
  mensaje fijo todo ese rato. Ahora una barra (bajo los botones de arriba) pulsa mientras dura, y el mensaje de
  estado dice qué serie se está comparando y cuántas quedan («Comparando con ComicVine (2/3): «Batman»…»). Buscar
  solo en tu colección o en GCD (locales, casi instantáneos) no la muestra.
- **`{editorial}`**, nueva variable para el patrón de nombres (Normalizar nombre y Normalizar carpeta), junto a
  `{sello}`: quién publica el ejemplar (Planeta DeAgostini, Panini…), no el sello impreso en él. Se sugiere desde
  GCD igual que el sello. **Ahora en el patrón por defecto**, como `- {sello} - {editorial}` al final del nombre.
- **Resumen** por archivo en el diálogo de Metadatos (junto a Título): escribe el campo `Summary` de ComicInfo.xml,
  sin límite de longitud propio (el único límite es el de 2 MiB del `ComicInfo.xml` entero).
- **Transferir a GCstar** rellena solo «Categoría» con la que ya tenga el archivo (si la tiene), en vez de dejarla
  en blanco, y **«Tipo»** con «Europeo», «Americano» o «Manga» según bajo cuál de tus carpetas de «Mi colección»
  (`EUROPA`, `USA`, `JAPÓN`) esté el cómic; «Formato» y «Colección» siguen sin sugerencia propia, solo con el
  autocompletado de lo que ya uses en tu `.gcs`. Ninguna de las dos sugerencias depende de en qué disco estén
  montadas esas carpetas, solo de sus nombres, así que sobreviven a mover la colección a otro disco.
- La portada y la contraportada se guardan bajo una carpeta **`comics`** propia, dentro de la carpeta de tu `.gcs`
  (antes, directamente en ella), para poder compartir esa carpeta con otras colecciones de GCstar sin mezclar
  las imágenes de cada una.

### Fixed
- `render()` solo quitaba el separador « - » sobrante al **final** del nombre si el último dato faltaba; con dos
  datos opcionales encadenados (sello y editorial), si faltaba solo uno de los dos —el que no fuera el último—
  quedaba un guion suelto («… - - Forum»). Ahora cada tramo del patrón separado por « - » se evalúa por separado y
  se omite entero si queda vacío, sin más rastro, esté donde esté.

## [0.19.0] - 2026-09-27

### Fixed
- La portada ya no empujaba la ventana más allá de su alto normal cuando un cómic tiene muchos campos de
  metadatos, con los dos botones nuevos (Extraer portada, Transferir a GCstar) debajo: se ha reducido el alto
  mínimo de la portada para que todo quepa sin recortarse. Con pocos metadatos, la portada sigue creciendo con
  normalidad.
- El diálogo de **Metadatos** (con los créditos nuevos, y con lotes de muchos archivos) podía crecer más que la
  pantalla y dejar los botones «Cancelar»/«Escribir metadatos» fuera de la vista, tapados por la barra de tareas.
  Ahora la ventana tiene un tamaño fijo y solo se desplaza el contenido (campos, créditos, categoría, la lista de
  archivos); los botones y el resumen quedan siempre a la vista, fuera de esa zona.

### Added
- **Transferir a GCstar…**: añade el cómic abierto a una colección de GCstar (gcstar.gitlab.io) sin tocar el resto
  de su archivo `.gcs`: solo inserta el `<item>` nuevo justo antes de `</collection>`, con los créditos, la
  editorial, el año, el número de páginas y la ruta del archivo que ya tenemos, más los campos propios de GCstar
  (tipo, categoría, formato, colección) con un desplegable que sugiere lo que ya usas en tu colección. Copia también
  la portada y la contraportada junto al `.gcs`, con la misma estructura de carpetas y el mismo nombre que ya usas
  (`<nombre> - Portada.jpg` / `- Trasera.jpg`); solo si el cómic está bajo una carpeta configurada en «Mi
  colección» (si no, se transfiere sin portada, sin adivinar dónde ponerla). Se niega a escribir si detecta GCstar
  abierto (por su `autosave`, podría sobrescribir esto al cerrarlo) y se puede deshacer por lotes desde Ajustes
  (`~/.local/share/comic-identify/gcstar.log`); el deshacer no toca una portada que haya cambiado desde entonces.
  La ruta al `.gcs` se configura una vez en Ajustes; todo lo demás (dónde van las imágenes, qué valores sugerir,
  el siguiente número de elemento) se lee del propio archivo.
- **Créditos** en el formulario de metadatos (archivo y carpeta): guion, lápiz, tinta, color, rotulación y portada,
  como los demás campos de serie (se aplican a todos los archivos del lote; un campo vacío no se toca).
- **Extraer portada…**: bajo la portada, guarda la primera página como imagen junto al archivo, con su mismo nombre
  y la extensión que ya traía (sin recodificarla, para no perder calidad). Útil para catalogadores externos como
  GCstar, que piden la portada como un archivo aparte. No sobrescribe una imagen que ya exista con ese nombre.
- Un icono ocupa el hueco de la portada mientras no hay ningún cómic abierto.

## [0.18.4] - 2026-09-27

### Changed
- El botón «Abrir cómic…» se llama ahora **«Abrir…»** (el tooltip y el diálogo explican qué abre).
- Se deja claro que **Normalizar nombre** y **Metadatos** actúan sobre el archivo original, no sobre una copia (también
  al abrirlo por pegado o arrastre): una línea discreta en cada diálogo y en los tooltips de los botones, sin avisos
  emergentes; todo sigue siendo reversible desde Ajustes.

### Fixed
- **Pegar un cómic copiado no funcionaba**: el botón «Pegar» (Ctrl+V) decía que admitía un cómic, pero solo leía
  imágenes del portapapeles. Ahora también abre un archivo CBR, CBZ, CB7 o imagen copiado en el gestor de archivos.
  Un archivo de otro tipo, ya sea pegado o arrastrado, se rechaza con un aviso en vez de intentar abrirlo.

## [0.18.3] - 2026-09-27

### Changed
- Las webs de búsqueda: se **quita «ECC (DC)»** (no era la web que se buscaba) y se añaden **«DC Comics»** (`dc.com`,
  la web oficial de DC) y **«Norma Comics»** (`normacomics.com`, la tienda de cómics de Norma, distinta de «Norma»,
  que es `normaeditorial.com`). Como las demás, abren la búsqueda en tu navegador con `site:` en Google. El mensaje
  del asistente las menciona.

## [0.18.2] - 2026-09-27

### Changed
- El terminal del asistente de IA usa la tipografía **Ubuntu Sans Mono** (Regular, 11 pt), con «Monospace» de
  respaldo si no está instalada; sigue cabiendo en 80 columnas.

## [0.18.1] - 2026-09-27

### Changed
- **Botones superiores en una sola línea**: el contenedor limitaba a 6 por línea y son 7, así que el último saltaba
  siempre a la segunda. Ahora admite 7, los textos son más cortos («Pegar», «Metadatos archivo…», «Metadatos
  carpeta…») y la ventana arranca con 1500 px de ancho, que es lo que necesitan; en una ventana más estrecha, siguen
  pasando a otra línea. El orden agrupa por función: normalizar nombre y carpeta, metadatos de archivo y carpeta.
- El botón «Abrir portada…» se llama ahora **«Abrir cómic…»**, porque abre CBR, CBZ y CB7 además de imágenes; el
  diálogo de archivos y el mensaje inicial lo reflejan.

## [0.18.0] - 2026-09-27

### Added
- **Mensaje del asistente configurable**: en Ajustes hay una caja con el texto que sustituye a `{prompt}` en el comando
  (`{image}` es la portada), con botón para restablecer el de la aplicación. El mensaje de serie ahora también
  menciona ECC y DC Database.
- **Webs para DC**: «ECC (DC)» (la editorial de DC en España) y «DC Database» (wiki de DC en inglés, con número original y
  fechas). Como las demás, abren la búsqueda en tu navegador con `site:` en Google; la app no lee esas webs.
- **Iconos de respaldo**: si una web no entrega su icono (DC Database solo sirve a navegadores), se pide al servicio
  público de favicons de Google, al que solo se le envía el nombre del dominio; no se finge ser un navegador. Los
  fallos de iconos anteriores a este cambio se reintentan solos.

### Changed
- Las webs de búsqueda van en un desplegable «Buscar en otras webs» con sus iconos, que se repliega al elegir una,
  en vez de una fila de botones.

### Fixed
- El asistente de IA no encontraba CLIs que solo están en el `PATH` de tu shell (`opencode` en `~/.opencode/bin`,
  `codex` bajo nvm), porque una aplicación lanzada desde el menú no lo ve. Ahora se lanza a través de tu shell
  interactiva, con el mensaje intacto (comillas, `$` y saltos de línea).

## [0.17.0] - 2026-09-27

### Added
- **Doble clic en la página** a la vista: se abre en una ventana grande (casi toda la altura de la pantalla) con las
  mismas flechas, el teclado (←, →, Re Pág, Av Pág, Inicio, Fin, Esc) y un botón «Tamaño real» que la muestra sin
  reducir. Las páginas se leen hasta 3200 px de lado, para poder leer la letra pequeña de una contraportada. Funciona
  también con imágenes sueltas.
- **Panel del ComicInfo.xml** bajo la portada y sus flechas: muestra el `ComicInfo.xml` del archivo abierto (serie,
  número, total, fecha, autores, editorial, sello, categoría, etiquetas, web, notas…) o avisa de que no lo tiene. Se
  actualiza solo al escribir o deshacer metadatos. Ocupa lo que necesita (hasta 260 px, y se desplaza si hay más
  campos) y la portada se queda con el resto del alto; la columna de la portada mide 440 px.
- **Acerca de…**: botón arriba en Ajustes que abre un diálogo con el logo, la versión, el autor, la licencia (GPL v3),
  el enlace al repositorio y la atribución de los datos de terceros (GCD, bajo CC BY-SA 4.0, y Comic Vine).
- `comic-identify --version` muestra la versión sin abrir la aplicación.

### Changed
- La ventana principal arranca con 1100×820 px; la portada se ajusta al alto disponible (antes tenía un tamaño casi fijo).
- El paquete DEB indica el mantenedor y la página del proyecto (antes `Comic Identify <localhost>`).

## [0.16.0] - 2026-09-27

### Added
- **Navegar por las páginas** del CBR/CBZ/CB7 abierto: bajo la portada, botones de primera, anterior, siguiente y
  última página con «Página 3 de 24». Sirve para mirar la contraportada o la primera página, donde a veces salen los
  datos que la portada no tiene. Solo cambia lo que ves: la búsqueda sigue usando la portada. Las páginas se leen en
  segundo plano y se reducen a 1600 px para mostrarlas; al cambiar de cómic no se mezclan.
- **Series de la colección** (pestaña «Mi colección»): lista de las series con lo que tienes y lo que falta
  («12 de 36 · faltan 3, 7, 13-36 · metadatos 10/12 · Series»), con filtro (incompletas, todas, sin todos sus metadatos,
  sin total indicado), búsqueda y botón para abrir la carpeta. Una serie es el conjunto de archivos de una carpeta con la
  misma serie de ComicInfo; los archivos sin metadatos solo forman serie si su carpeta tiene el nombre normalizado
  (bandera o años), no en carpetas sueltas como «Por colocar». El total esperado es el «Total de números» de los
  metadatos; sin él solo se señalan los huecos entre los números que hay y desde cuál empieza. Un número muy alejado del
  resto o mayor que el total se marca como «fuera de la serie» en vez de inventar decenas de huecos, los números
  sueltos no cuentan como serie incompleta, y una carpeta sin metadatos con números repetidos se marca como mezcla de
  varias series.
- El índice de la colección guarda ahora el resumen del `ComicInfo.xml` de cada archivo (serie, volumen, número,
  total, categoría). Un índice anterior se amplía solo y en la primera indexación se leen los metadatos de los archivos
  ya indexados sin volver a calcular sus portadas; escribir o deshacer metadatos también lo mantiene al día.
- **Metadatos…** (botones «Metadatos de la carpeta…» y «Metadatos del archivo…»): escribe el `ComicInfo.xml` (el
  formato que entienden Kavita, Komga y ComicTagger) en CBZ, CBR y CB7, decidiendo el formato por el contenido y no
  por la extensión (ZIP, RAR4, RAR5, 7-Zip). El diálogo tiene los campos de serie (serie, volumen, editorial, sello,
  año, total de números, idioma, web, notas), la **categoría** que eliges tú (se guarda en las etiquetas como
  `Categoría: …`) y una tabla por archivo con su número (el del nombre; los nombres normalizados ` #05` se leen sin
  dudas) y su título. Se rellena, por orden, con lo que ya tienen los archivos, la serie de GCD elegida, el nombre
  de la carpeta o archivo (leído al revés) y lo tecleado en la pantalla principal; un campo vacío no se toca y solo
  se borra un valor si tú lo quitas y todos lo tenían. Se conservan los campos que no se tocan (autores, `Pages`…);
  los números y fechas se validan antes de escribir.
- Escritura segura: se trabaja en una copia junto al original, se verifica (integridad, mismas páginas, XML esperado)
  y solo entonces se sustituye de forma atómica; se comprueba antes el espacio libre y un archivo que falla no
  impide los demás. Los archivos que ya tienen esos valores no se reescriben, y el índice de la colección anota el
  nuevo tamaño para no volver a leer las portadas. Para escribir en RAR hace falta el programa `rar` (sugerido en el
  paquete); para leer, `unrar` o `7z`.
- **Deshacer metadatos** (Ajustes): cada escritura queda registrada (`metadata.log`) con el ComicInfo.xml anterior
  byte a byte; deshacer revierte el último lote entero (restaura el XML anterior o quita el `ComicInfo.xml` si no
  tenía) sin pisar archivos que se hayan modificado o movido después.
- Las carpetas se recorren también en busca de `.cb7` y `.7z`.

- **Normalizar carpeta…**: la carpeta es la serie. Se elige una serie de GCD en los resultados (sin número) y,
  al pulsar el botón y elegir la carpeta, el formulario propone del nivel de serie de GCD: nombre, bandera (por
  país), años de la edición (`2000-2002`, `2006` o `2011-` si sigue publicándose) y el sello más frecuente de
  sus números. Los años del contenido original se ponen a mano o con el botón de ComicVine (que ya recibe el
  primer y el último número de la carpeta). Los archivos de dentro se llaman **como la carpeta
  resultante más ` #01`, ` #02`…** (`Serie 🇪🇸 [1999-2001] (2000-2002) - Forum #01.cbz`), usando **el número que ya
  trae cada nombre**, así que los huecos se respetan; los números llevan **como mínimo dos cifras** (`01`, `02`…)
  y las del número más alto si tiene más (`001` a partir del 100). Avisa si el nombre supera el límite del sistema. Tabla de vista previa
  «antiguo → nuevo» con el número editable y casilla para excluir cada archivo; avisa de archivos sin número,
  números dudosos, repetidos o nombres que ya existen, y no deja aplicar mientras haya un problema.
- El renombrado en lote se hace en **dos fases** (un nombre puede ser el destino de otro archivo del lote) y
  todo o nada: se valida antes de tocar nada y, si la carpeta no se puede renombrar, los archivos vuelven a
  su nombre. Actualiza el índice de la colección (rutas de archivos y de la carpeta) y se deshace **de una
  vez como un lote** desde Ajustes.
- Todos los botones llevan un icono simbólico del tema GTK del usuario junto a su texto (Abrir portada,
  Pegar, Preguntar a la IA, Normalizar, Limpiar, Añadir carpeta, Indexar/Cancelar, Guardar, Deshacer…). Si
  el tema no tiene un icono, el botón queda solo con el texto.
- Botón verde **Limpiar**, junto a los campos: vuelve al estado inicial (quita título, número, editorial y
  año, los resultados, la portada, el panel de la ficha y la sesión de IA). Una búsqueda que aún estaba en
  marcha no vuelve a rellenar los resultados después.
- Casilla «Incluir también la editorial y el año» (marcada por defecto) sobre los botones de búsqueda en
  otras webs: si se marca, esas búsquedas usan también la editorial y el año; si una web se queda sin
  resultados, se desmarca.
- Botón **«Buscar en ComicVine…»** junto a «Contenido [años]» en el formulario de normalizar: con el título
  original (en inglés) y el número inicial (y final, si la edición recoge varios), busca la serie en
  ComicVine, dejas elegir la que corresponde y rellena los años con las fechas de portada de esos números
  (`1999` o `1999-2001`). Necesita la clave de ComicVine y hace tres peticiones por consulta.
- **Normalizar nombre…**: renombra el CBR/CBZ abierto (o el de una coincidencia de «Mi colección») según
  `Estructura.md`: `Título Volumen X 🇺🇸/🇪🇸 [años del contenido] (años de la edición) - Sello`. Un formulario
  modal con los valores propuestos desde la sugerencia elegida, todos editables, y la vista previa del nombre.
  Variables del patrón, configurable en el propio formulario: `{nombre}`, `{volumen}`, `{bandera}`,
  `{contenido}`, `{edicion}`, `{sello}` y `{numero}`. Un número suelto en volumen se escribe «Volumen N»;
  si contenido y edición coinciden se omite el paréntesis; los grupos vacíos y el « - » sin sello se omiten.
  Los años del contenido son opcionales (a veces coinciden o no se conocen): si faltan, el nombre lleva solo
  (años de la edición) y un aviso lo indica. No renombra si el nombre ya existe (nunca sobrescribe) o si el
  patrón no es válido. Actualiza el índice de la colección y registra cada cambio; Ajustes tiene «Deshacer
  el último renombrado». Solo archivos, no directorios.
- Campos **Editorial / distribuidor** y **Año** junto al título y el número, para acotar las búsquedas. En
  GCD la editorial casa también con el sello (por ejemplo, «Forum» encuentra las ediciones de Forum
  aunque figuren bajo Planeta DeAgostini), sin distinguir tildes; con número, el año es el del ejemplar y,
  sin número, basta con que la serie se publicara ese año. En ComicVine se aplican a las series y, con
  número, a la fecha de portada. Con filtros activos, si nada cumple no se muestra ruido.
- Botón **«Buscar en ComicVine»**, con su icono, en lugar de tener que pulsar Enter (Enter sigue
  funcionando en el título y la editorial).
- La ficha de ComicVine del panel muestra **Nombre:**, **Año:** e **Issue:** en negrita y en grande, con
  la portada debajo.
- Ajustes muestra los créditos de Comic Vine y Grand Comics Database, con su icono, una breve explicación
  de qué aportan y un enlace. La página de Ajustes ahora se puede desplazar.
- Los botones de búsqueda en otras webs llevan el icono de cada web. Se descargan la primera vez (el
  favicon de cada sitio, como haría un navegador) y se guardan en `~/.cache/comic-identify/icons`; no se
  distribuyen con la aplicación. Si una web no lo da, se usa un icono genérico. Whakoom y comics.org
  bloquean la descarga directa; el icono de GCD se recoge cuando el panel muestra una de sus fichas.
- Fila «Buscar el título en otras webs» con accesos directos a Tebeosfera, Whakoom, Norma, Panini, Universo
  Marvel (fichas de ediciones españolas de Marvel) y Zona Negativa: abren en tu navegador la búsqueda del
  título y el número tecleados. No se rastrean esas webs desde la aplicación (varias lo prohíben en su
  robots.txt o no tienen API). Panini y Zona Negativa usan su propio buscador; el resto, una búsqueda
  `site:` en Google.
- El mensaje del asistente de IA menciona esas fuentes, para que las consulte sin tener que descubrirlas.
- Botón «Preguntar a la IA»: abre en el panel derecho un terminal embebido (VTE) donde se ejecuta la CLI
  oficial del usuario (por defecto Claude Code) con su propia sesión y un mensaje que pide identificar la
  portada. La aplicación no toca credenciales ni llama a ninguna API. El comando es configurable en
  Ajustes (`claude {prompt}`, `codex {prompt}`, `opencode --prompt {prompt}`…).
- Orden `comic-identify buscar "título" [número]`, que el asistente usa para consultar el índice local
  de GCD.
- Las sugerencias de ComicVine también abren su ficha en el panel derecho, en una vista nativa (portada
  grande, título, editorial y fecha) en lugar de incrustar su web, que carga mucha publicidad. No
  requiere WebKit.
- Búsqueda mientras escribes el título en el índice local de GCD (con una pausa de 300 ms), sin
  necesidad de subir antes una portada.
- Panel de ficha a la derecha: al hacer clic en una sugerencia de GCD se carga su ficha de comics.org
  (con su portada) en un WebView de WebKitGTK, una página por clic y solo si está instalado
  `gir1.2-webkit-6.0`. Usa una sesión propia y persistente; sin WebKit, «Ver ficha» sigue abriendo
  el navegador.
- Las coincidencias de «Mi colección» muestran ahora la miniatura de su portada.
- Fuente Grand Comics Database (GCD) para ediciones en español (España y Latinoamérica): se importa
  una vez el volcado SQLite oficial desde Ajustes y se busca sin red ni límites. Funciona sin clave
  de ComicVine.
- Identificación de portadas: código de barras, GCD, ComicVine y comparación visual.
- Índice local de la colección (CBZ/CBR) para reconocer portadas de cómics que ya tienes.
- Interfaz GTK 4 con abrir, pegar y arrastrar imagen.
- Paquete `.deb` mediante `build-deb.sh`.

### Changed

- La ventana se abre a 1100 px de ancho (antes 1000) y la fila superior de botones pasa a otra línea si no
  cabe: el ancho mínimo baja de 1062 a 845 px.
- «Deshacer el último renombrado» deshace un lote entero cuando el último cambio fue una carpeta.
- Abrir o arrastrar un CBR/CBZ lee su portada en un hilo, con el aviso «Leyendo la portada de…»: la
  ventana ya no se congela (la lectura tarda una mediana de 119 ms y hasta ~1 s, más con escaneos enormes).
  Si llega otra carga o se pulsa Limpiar mientras tanto, la lectura anterior se descarta.
- Los botones de búsqueda en otras webs tenían en cuenta solo el título y el número; ahora también la
  editorial y el año (ver la casilla anterior).
- La descripción del paquete `.deb` y de `pyproject.toml` ya no dice «sin IA» (existe el asistente de IA
  opcional), y el README lo explica.
- El botón «Buscar de nuevo» pasa a ser «Buscar en ComicVine» (hace la misma búsqueda completa).
- En la cabecera del panel, «Abrir en el navegador» queda a la izquierda de «Volver al asistente».
- Abrir un archivo con la aplicación ya abierta (por ejemplo, «Abrir con» desde el gestor de archivos)
  lo carga en la ventana existente; antes se ignoraba.
- El asistente de IA vive en el panel derecho, no en una ventana aparte: el panel se ensancha para el
  terminal y, si abres una ficha mientras la sesión sigue activa, aparece «Volver al asistente». La ×
  cierra el panel y la sesión.
- Se elimina el enlace «Ver ficha» de cada sugerencia: duplicaba «Abrir en el navegador» del panel.
  Sin WebKit instalado, un clic en una sugerencia de GCD abre su ficha en el navegador.
- Sin número, las sugerencias de GCD abren en el panel la galería de portadas de la serie (paginada
  por GCD) en lugar de su ficha.
- El título deja de detectarse automáticamente: el OCR no leía los logotipos de los cómics y rellenaba
  el campo con texto sin sentido. Se elimina Tesseract de las dependencias.
- Las fechas parciales de GCD se muestran sin ceros sobrantes (`1969` en lugar de `1969-00-00`).
- Las sugerencias de GCD muestran el sello editorial («Forum; Marvel Comics», «Panini Comics»…),
  que ayuda a distinguir ediciones. El índice de GCD cambia de esquema: hay que volver a importar el
  volcado desde Ajustes (la app lo avisa y tarda unos segundos).
- La ventana admite también archivos CBR/CBZ (arrastrar o abrir): se usa su primera imagen como portada.

### Fixed

- Un «.cbr» que en realidad es un 7-Zip no se podía leer (solo se probaba con `unrar`) y quedaba como
  ilegible en la indexación. Ahora, si `unrar` no lo lee, se prueba con `7z`.
- Cualquier orden distinta de `buscar` (`--help`, una errata, `search`…) abría la interfaz, y con la
  aplicación ya abierta creaba una ventana nueva. Ahora `--help` muestra el uso y las órdenes
  desconocidas terminan con un error, sin abrir nada; la interfaz solo se abre sin argumentos o con un
  archivo que exista. El asistente de IA prueba esas órdenes, y por eso se duplicaba la ventana.
- Con la aplicación abierta, lanzarla de nuevo reutiliza la ventana en lugar de crear otra.
- La línea de estado no se ajustaba a varias líneas y, con textos largos, obligaba a ensanchar la ventana
  (hasta 1287 px de ancho mínimo); ahora el mínimo es de unos 650 px.
- Un único archivo problemático (por ejemplo, un escaneo enorme que Pillow rechaza como «bomba de
  descompresión») abortaba toda la indexación. Ahora se cuenta como ilegible y el lote continúa;
  Ajustes muestra los nombres de los primeros ilegibles con su motivo («imagen enorme», «sin imágenes
  o archivo dañado», «imagen no válida»).
- Colecciones grandes: la limpieza de portadas de archivos que ya no existen era cuadrática (5 s con
  8.000 cómics; horas con cientos de miles). Ahora es lineal.
- Indexar con un disco desmontado (o una carpeta vacía o inexistente) borraba todo su índice. Ahora se
  conserva y se avisa en Ajustes de qué carpetas no se ha podido acceder.
- Quitar una carpeta de la lista olvida sus portadas al momento, en lugar de esperar a la siguiente
  indexación. Las portadas de carpetas ya quitadas se limpian en la siguiente indexación.
- Las sugerencias de GCD sin número (búsqueda solo por título) no tenían enlace y el panel de la ficha
  no se abría al hacer clic; ahora enlazan a la ficha de la serie.
- El número de ejemplar del código de barras se interpretaba igual para EAN-13 (europeo) y UPC-A
  (americano); ahora se distingue según los datos reales de GCD.
- El icono no aparecía en el panel: el `WM_CLASS` era `__main__.py` en lugar de `comic-identify`.
