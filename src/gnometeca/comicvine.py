"""Cliente mínimo de la API de ComicVine (clave gratuita: https://comicvine.gamespot.com/api/)."""
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable

from .i18n import _

API = "https://comicvine.gamespot.com/api"
USER_AGENT = "gnometeca/0.1 (+https://github.com/)"


class ComicVineError(RuntimeError):
    pass


def _issue_number_key(number: str) -> tuple:
    """Orden natural de un número de cómic: «2» antes que «10», letras al final si no hay dígitos."""
    digits = re.match(r"\s*(\d+)", number)
    return (0, int(digits.group(1)), number) if digits else (1, 0, number)


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        raise ComicVineError(_("HTTP {code} al consultar ComicVine.").format(code=error.code)) from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise ComicVineError(_("No se pudo conectar con ComicVine: {error}").format(error=error)) from error


class ComicVineClient:
    def __init__(self, api_key: str, fetch: Callable[[str], bytes] = _fetch):
        self.api_key, self._fetch = api_key, fetch

    def _get_page(self, path: str, **params) -> tuple[list[dict], int]:
        query = urllib.parse.urlencode({"api_key": self.api_key, "format": "json", **params})
        try:
            data = json.loads(self._fetch(f"{API}/{path}/?{query}"))
        except ValueError as error:
            raise ComicVineError(_("Respuesta de ComicVine no válida.")) from error
        if data.get("status_code") != 1:
            raise ComicVineError(_("ComicVine: {error}").format(error=data.get('error', _('error desconocido'))))
        return data.get("results", []), int(data.get("number_of_total_results") or 0)

    def _get(self, path: str, **params) -> list[dict]:
        return self._get_page(path, **params)[0]

    def search_volumes(self, text: str, limit: int = 5) -> list[dict]:
        return self._get("search", resources="volume", query=text, limit=limit,
                         field_list="id,name,start_year,publisher,image,site_detail_url,count_of_issues")

    def issues(self, volume_id: int, number: str) -> list[dict]:
        # la lista de números (a diferencia de la ficha de uno por su identificador, `issue()`) no da créditos
        # ni personajes ni equipos ni lugares, los pida o no: no están en sus campos documentados.
        return self._get("issues", filter=f"volume:{volume_id},issue_number:{number}",
                         field_list="id,name,issue_number,cover_date,volume,image,site_detail_url,description,deck")

    def issue(self, ident: int) -> dict:
        """La ficha completa de un número por su identificador: con créditos, personajes, equipos, lugares y saga,
        que `issues()` (la lista) no trae."""
        # 4000 es el tipo «número» en las direcciones de ComicVine
        return self._get(f"issue/4000-{ident}",
                         field_list="id,name,issue_number,cover_date,volume,image,site_detail_url,description,deck,"
                                    "person_credits,character_credits,team_credits,story_arc_credits,"
                                    "location_credits")

    def _issue_list(self, limit: int, offset: int, sort: str, **filters) -> tuple[list[dict], int]:
        filter_text = ",".join(f"{key}:{value}" for key, value in filters.items())
        return self._get_page("issues", filter=filter_text, limit=limit, offset=offset, sort=sort,
                              field_list="id,name,issue_number,cover_date,volume,site_detail_url")

    def character_issue_ids(self, character_id: int) -> list[int]:
        """Todos los identificadores de números en los que sale, en el orden que ya los da ComicVine (los más
        recientes primero; comprobado con Sif, 996 apariciones en una sola respuesta, sin paginar). `/issues/` no
        admite filtrar por personaje: ni «character», ni «character_credits» ni «characters» hacen nada, el
        filtro se ignora sin avisar y da el listado entero sin filtrar (más de un millón de números, issue #—,
        visto con Sif). Lo que sí trae el personaje, de una sola vez, es su propia lista de números."""
        data = self._get(f"character/4005-{character_id}", field_list="issue_credits")
        return [int(item["id"]) for item in (data.get("issue_credits") or [])]

    def issues_by_ids(self, ids: list[int]) -> dict[int, dict]:
        """Ficha resumida (serie, número, fecha, portada y enlace) de unos números por su identificador. El
        filtro `id` admite varios valores separados por «|» (a diferencia de la coma, que exige todos los campos a
        la vez), pero el orden de la respuesta no es el de la petición: se reordena en `character_issues`."""
        if not ids:
            return {}
        filter_text = "id:" + "|".join(str(ident) for ident in ids)
        results, _total = self._get_page("issues", filter=filter_text, limit=len(ids),
                                         field_list="id,name,issue_number,cover_date,volume,image,site_detail_url")
        return {int(item["id"]): item for item in results}

    def character_issues(self, character_id: int, limit: int = 100, offset: int = 0) -> tuple[list[dict], int]:
        ids = self.character_issue_ids(character_id)
        page_ids = ids[offset:offset + limit]
        by_id = self.issues_by_ids(page_ids)
        return [by_id[ident] for ident in page_ids if ident in by_id], len(ids)

    def volume_issues(self, volume_id: int, limit: int = 100, offset: int = 0) -> tuple[list[dict], int]:
        # ComicVine ordena issue_number como texto («10» antes que «2»): se reordena aquí.
        results, total = self._issue_list(limit, offset, "issue_number:asc", volume=volume_id)
        results.sort(key=lambda item: _issue_number_key(str(item.get("issue_number") or "")))
        return results, total

    def search_characters(self, text: str, limit: int = 10) -> list[dict]:
        return self._get("search", resources="character", query=text, limit=limit,
                         field_list="id,name,real_name,aliases,deck,publisher,image,count_of_issue_appearances,"
                                    "site_detail_url")

    def character(self, ident: int) -> dict:
        # 4005 es el tipo «personaje» en las direcciones de ComicVine
        return self._get(f"character/4005-{ident}",
                         field_list="id,name,real_name,aliases,deck,description,publisher,image,"
                                    "count_of_issue_appearances,first_appeared_in_issue,powers,site_detail_url")

    def download(self, url: str) -> bytes:
        return self._fetch(url)
