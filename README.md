<p align="center">
  <img src="src/gnometeca/assets/gnometeca.svg" alt="Logotipo de Gnometeca" width="128">
</p>

<h1 align="center">Gnometeca</h1>

<p align="center">
  <a href="https://github.com/seguidodoblado/gnometeca/releases"><img src="https://img.shields.io/github/v/release/seguidodoblado/gnometeca" alt="release"></a>
  <a href="https://github.com/seguidodoblado/gnometeca/actions/workflows/ci.yml"><img src="https://github.com/seguidodoblado/gnometeca/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/seguidodoblado/gnometeca/actions/workflows/cd.yml"><img src="https://github.com/seguidodoblado/gnometeca/actions/workflows/cd.yml/badge.svg" alt="CD"></a>
  <a href="https://github.com/seguidodoblado/gnometeca/blob/main/COPYING"><img src="https://img.shields.io/github/license/seguidodoblado/gnometeca" alt="license"></a>
  <a href="https://github.com/seguidodoblado/gnometeca/commits/main/"><img src="https://img.shields.io/github/last-commit/seguidodoblado/gnometeca" alt="last commit"></a>
  <a href="https://github.com/seguidodoblado/gnometeca/commits/main/"><img src="https://img.shields.io/github/commit-activity/t/seguidodoblado/gnometeca" alt="total commits"></a>
  <a href="https://github.com/seguidodoblado/gnometeca/releases"><img src="https://img.shields.io/github/downloads/seguidodoblado/gnometeca/total" alt="downloads"></a>
  <a href="https://github.com/seguidodoblado/gnometeca/stargazers"><img src="https://img.shields.io/github/stars/seguidodoblado/gnometeca?style=flat" alt="stars"></a>
  <a href="https://github.com/seguidodoblado/gnometeca/issues"><img src="https://img.shields.io/github/issues/seguidodoblado/gnometeca" alt="issues"></a>
  <a href="https://github.com/seguidodoblado/gnometeca"><img src="https://img.shields.io/github/languages/top/seguidodoblado/gnometeca" alt="language"></a>
  <a href="https://codetime.dev"><img alt="CodeTime Badge" src="https://shields.jannchie.com/endpoint?style=flat&color=0284c7&url=https%3A%2F%2Fcodetime.dev%2Fv3%2Fusers%2Fshield%3Fuid%3D36830"></a>
  <a href="https://wakatime.com/badge/github/seguidodoblado/gnometeca"><img src="https://wakatime.com/badge/github/seguidodoblado/gnometeca.svg" alt="wakatime"></a>
</p>

## 🇪🇸 Español

<p align="center">
  Identifica y cataloga tu colección de cómics digitales (CBR, CBZ, CB7) por portada o por título, con
  Grand Comics Database, Universo Marvel, Tebeosfera y ComicVine, y consulta fichas de personajes.
</p>

<p align="center">
  <img src="docs/screenshot.png" alt="Captura de Gnometeca">
</p>

Aplicación de escritorio (GTK 4 + PyGObject, interfaz en español e inglés), de uso personal: sin servidor ni cuenta,
todo vive en tu equipo.

- **Identifica** un cómic a partir de su portada o de su título, con Grand Comics Database (GCD), el catálogo de
  ediciones españolas de Marvel de [Universo Marvel](https://fichas.universomarvel.com/), el de toda la historieta
  editada en España de [Tebeosfera](https://www.tebeosfera.com/), ComicVine y tu propia colección.
- **Lee** tus cómics con su propio lector (carrusel, ajustes de imagen, lupa, modo manga) y navega la colección por
  portadas en una estantería visual, por tipo, franquicia o país y serie.
- **Normaliza** los nombres de archivos y carpetas según un patrón configurable, con deshacer, y ayuda para averiguar
  los años del material original (Universo Marvel o ComicVine).
- **Escribe metadatos** `ComicInfo.xml` (el formato que entienden Kavita, Komga y ComicTagger), con deshacer y con
  datos de las fichas de Universo Marvel y de Tebeosfera.
- **Copias de seguridad** verificadas de sus índices y ajustes, con restauración.
- **Busca dónde comprar** el ejemplar y abre otras webs de cómic.
- **Consulta personajes**: sus fichas de Universo Marvel y Wikipedia y, si los añades, las de tus *Official Handbook*
  y tus libros del juego de rol de Marvel de TSR (con un taller para corregir sus fichas a mano y ordenar sus poderes, poner su nombre también en español y una imagen a cada
  personaje, sacada de tus páginas y retocada), y los de ComicVine (las fichas en inglés se traducen con Google, sin clave, o con tu asistente), con un buscador propio.
- **Fichas de rol que se completan**: cada poder u objeto, con sus aspectos (ataque, defensa y alteración, a la vez si
  hace falta), sus datos, defensas, imagen (de un archivo o del PDF), mejoras, manifestaciones plegables y efecto sobre
  otro personaje; vehículos con sus propios datos; las tres escalas de cada nivel; resumen de poderes, defensas, equipamiento y vehículos; formas del personaje,
  comparadas con los niveles que ganan o pierden; los niveles destacados en las descripciones; sustitución de palabras
  en todos los textos, y la ficha entera en español o en inglés.
- **Textos largos maquetados** en las fichas (listas, apartados y párrafos), solos cuando el texto lo marca y, si lo
  pides, con tu asistente, sin cambiar ninguna palabra.
- **Asistente de IA opcional** (con tu [OpenCode](https://opencode.ai)) para los cómics que ninguna fuente reconoce, con
  plantillas de personalidad y avatar, que saluda antes de ponerse a buscar.

## Documentación

Toda la documentación —instalación, guía de uso, especificaciones técnicas, solución de problemas y más— está en
la **[wiki del proyecto](https://github.com/seguidodoblado/gnometeca/wiki)** (español e inglés).

## Datos de terceros

Los datos de GCD son © Grand Comics Database (<https://www.comics.org/>) y se distribuyen bajo
licencia [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). El índice local que genera
la aplicación es una obra derivada y debe conservar esa atribución y licencia si se comparte.

Los datos de las fichas de [Universo Marvel](https://fichas.universomarvel.com/) pertenecen a sus autores, y los
personajes y publicaciones a sus titulares. La base local es para tu uso personal: no la redistribuyas.

Los datos de [Tebeosfera](https://www.tebeosfera.com/) son de la Asociación Cultural Tebeosfera y de sus
colaboradores (sus textos se distribuyen con licencia CC BY-SA 4.0 y las imágenes son de sus titulares). La base
local es para tu uso personal.

Los datos de [Comic Vine](https://comicvine.gamespot.com/) se obtienen a través de su API pública; sus términos de
uso exigen enlazar de vuelta a su web en cualquier página que use sus datos.

Los artículos de [Wikipedia](https://es.wikipedia.org/) se distribuyen bajo licencia CC BY-SA 4.0; el panel enlaza
cada uno.

La aplicación no incluye nada del *Official Handbook of the Marvel Universe* ni de los libros del juego de rol de
TSR: solo lee los ejemplares que añadas tú, en tu equipo. Sus derechos son de sus titulares.

Gnometeca es un proyecto independiente: no está afiliado ni respaldado por el Proyecto GNOME ni por la Fundación
GNOME. Está hecho para el escritorio GNOME.

## Privacidad

Gnometeca no tiene servidor ni cuenta propios y no recoge datos. Qué se guarda, dónde y con quién se comunica está en la **[política de privacidad](PRIVACY.md)**.

## Licencia

Este proyecto se distribuye bajo la GNU General Public License, versión 3 o posterior (ver `COPYING`).

---

## 🇺🇸 English

<p align="center">
  Identify and catalog your digital comic collection (CBR, CBZ, CB7) by cover or by title, with
  Grand Comics Database, Universo Marvel, Tebeosfera and ComicVine, and look up character records.
</p>

<p align="center">
  <img src="docs/screenshot.png" alt="Gnometeca screenshot">
</p>

Desktop application (GTK 4 + PyGObject, interface in Spanish and English), for personal use: no server, no account,
everything lives on your own machine.

- **Identifies** a comic from its cover or its title, with Grand Comics Database (GCD), the catalog of
  Spanish-language Marvel editions from [Universo Marvel](https://fichas.universomarvel.com/), the catalog of every
  comic published in Spain from [Tebeosfera](https://www.tebeosfera.com/), ComicVine and your own collection.
- **Reads** your comics with its own reader (carousel, image fit, magnifier, manga mode) and browses the collection
  by covers in a visual shelf, by type, franchise or country, and series.
- **Normalizes** file and folder names following a configurable pattern, with undo, and helps find the years of the
  original material (Universo Marvel or ComicVine).
- **Writes** `ComicInfo.xml` metadata (the format read by Kavita, Komga and ComicTagger), with undo and data from
  Universo Marvel and Tebeosfera records.
- **Verified backups** of its indexes and settings, with restore.
- **Finds where to buy** the issue and opens other comic websites.
- **Looks up characters**: their Universo Marvel and Wikipedia pages and, if you add them, those in your *Official
  Handbook* volumes and your TSR Marvel role-playing books (with a workshop to correct their entries by hand, reorder their powers and set their name in Spanish too, plus a picture for each character, cut from your pages and retouched), and
  those from ComicVine (records in English are translated with Google, with no key, or with your assistant), with its own search.
- **Role-playing records you can complete**: each power or item has its aspects (attack, defense and alteration, several at once if
  needed), its figures, defenses, picture (from a file or from the PDF), boosts, foldable manifestations and an effect on
  another character; vehicles with their own figures; the three scales of every rank; a summary of powers, defenses, equipment and vehicles; the
  character's forms, compared with the column shifts they gain or lose; ranks highlighted in the descriptions; word
  replacement across all texts, and the whole record in Spanish or in English.
- **Long texts laid out** in the records (lists, headings and paragraphs), by themselves when the text marks it and,
  if you ask, with your assistant, without changing a single word.
- **Optional AI assistant** (using your [OpenCode](https://opencode.ai)) for comics no source recognizes, with
  personality-and-avatar templates, which greets you before it starts searching.

## Documentation

Full documentation —installation, usage guide, technical specifications, troubleshooting and more— is on the
**[project wiki](https://github.com/seguidodoblado/gnometeca/wiki)** (Spanish and English).

## Third-party data

GCD data is © Grand Comics Database (<https://www.comics.org/>) and is distributed under the
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) license. The local index the application generates
is a derivative work and must keep that attribution and license if shared.

Data from [Universo Marvel](https://fichas.universomarvel.com/) records belongs to its authors, and the characters
and publications to their rights holders. The local database is for your personal use: do not redistribute it.

Data from [Tebeosfera](https://www.tebeosfera.com/) belongs to the Tebeosfera cultural association and its
contributors (its texts are distributed under the CC BY-SA 4.0 license and images belong to their rights holders).
The local database is for your personal use.

Data from [Comic Vine](https://comicvine.gamespot.com/) is obtained through its public API; its terms of use
require linking back to its website on any page that uses its data.

[Wikipedia](https://es.wikipedia.org/) articles are distributed under the CC BY-SA 4.0 license; the panel links to
each one.

The application includes nothing from the *Official Handbook of the Marvel Universe* or the TSR role-playing books:
it only reads the copies you add, on your own computer. Their rights belong to their holders.

Gnometeca is an independent project: it is not affiliated with or endorsed by the GNOME Project or the GNOME
Foundation. It is made for the GNOME desktop.

## Privacy

Gnometeca has no server or account of its own and does not collect data. What is stored, where, and who it talks to is in the **[privacy policy](PRIVACY.md#-english)**.

## License

This project is distributed under the GNU General Public License, version 3 or later (see `COPYING`).
